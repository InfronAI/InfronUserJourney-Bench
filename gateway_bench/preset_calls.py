"""Single-preset text probes. The one-hour credential is supplied through stdin only."""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from gateway_bench.connection_tests import ProviderHTTPS, provider_request
from gateway_bench.preset_timing import check_budget, sample, window, STREAK, MAX_SAMPLES

MODEL = 'openai/gpt-4.1-mini'
HOST = 'llm.onerouter.pro'
ROUTE = 'chat/completions'
PROMPT = 'Write the digits only. 21 times 33 ='
RESERVE = Decimal('0.0005')
CASES = {
    2:('密钥继承','azure'), 3:('显式引用预设','azure'), 4:('请求覆盖供应商','openai'),
    5:('无可用端点，禁止回退',None), 6:('撤去请求覆盖','azure'),
    7:('改为 OpenAI，密钥继承','openai'), 8:('改为 OpenAI，指定预设','openai'),
    9:('恢复 Azure，立即复查','azure'), 10:('恢复 Azure，延时复查','azure'),
    11:('延时复查，指定预设','azure'),
}


def payload(index, slug):
    if index not in CASES or not re.fullmatch('custom-jb-preset-[a-f0-9]{10}',slug):
        raise ValueError('preset')
    body = dict(model=MODEL,messages=[dict(role='user',content=PROMPT)],max_tokens=32,stream=False)
    if index in (3,4,5,6,8,11):
        body['preset'] = slug
    if index==4:
        body['provider'] = dict(only=['openai'])
    if index==5:
        body['provider'] = dict(only=['google-vertex'],allow_fallbacks=False)
    return body


def judge(index, http, obj, detail):
    """Reject unrelated 404s, including a missing preset."""
    _,expected = CASES[index]
    output = None
    provider = str(obj.get('provider','')).lower()
    if provider not in ('openai','azure'):
        provider = None
    if expected is None:
        msg = str(obj.get('error','')).lower()
        checks = {'无匹配端点时拒绝':http==404 and ('provider_options_filtered_all' in msg or
            ('google-vertex' in msg and 'does not currently serve model' in msg)),
            '零消耗':not Decimal(str(detail['real_cost_usd'])) and
                detail.get('prompt_tokens')==detail.get('completion_tokens')==0}
    else:
        message = (obj.get('choices') or [{}])[0].get('message') or {}
        answer = str(message.get('content','')).strip()
        output = answer if re.fullmatch(r'\d{1,8}',answer) else None
        checks = {'模型':http==200 and obj.get('model')==MODEL,'输出':output=='693',
                  '选路':provider==expected,'服务等级':obj.get('service_tier')=='standard'}
    return provider,output,checks


def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def preflight(key, root):
    profiles = root/'work/private-mail'
    role = json.loads((profiles/'defaults.json').read_text())['roles']['primary']
    address = json.loads((profiles/(role+'.json')).read_text())['address']
    st,account = provider_request('https://api.onerouter.pro/v1/balance',key,ROUTE)
    assert st==200 and account['account_name'].lower()==address.lower()
    assert Decimal(str(account['credit_balance']))>=RESERVE*len(CASES)
    code,data = provider_request(f'https://{HOST}/v1/models',key,ROUTE)
    assert code==200
    match, = [m for m in data['data'] if m['id']==MODEL]
    assert not match.get('deprecated') and not match.get('is_display_only')
    assert {p['provider_slug'] for p in match['providers']}=={'azure','openai'}
    # Reserve for 1024 input tokens and 32 output tokens including rounding.
    caps = {'input':Decimal('.4'),'cached_input':Decimal('.4'),'output':Decimal('1.6')}
    assert (1024*caps['input']+32*caps['output'])/10**6 < RESERVE
    for provider in match['providers']:
        prices = provider['effective_pricing']
        assert prices['currency']=='USD' and prices['rates'].keys()==caps.keys()
        for name,rate in prices['rates'].items():
            assert rate['unit']=='M/Tokens' and 0<=Decimal(rate['amount'])<=caps[name]


def probe(folder, key, index, slug, reserved_code=None):
    body = payload(index,slug)
    data = json.dumps(body).encode()
    assert len(data)<512
    label,expected = CASES[index]
    file = folder/'events'/((reserved_code or f'PS{index}')+'.json')
    if reserved_code is None:
        check_budget(folder, RESERVE)
        with file.open('x') as handle:
            json.dump(dict(reserved=str(RESERVE)),handle)
    else:
        assert json.loads(file.read_text())==dict(reserved=str(RESERVE))
    conn = ProviderHTTPS(HOST,443,timeout=22,context=ssl.create_default_context())
    try:
        conn.connect()
        at = now()
        start = time.monotonic()
        conn.request('POST','/v1/'+ROUTE,body=data,
                     headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
        response = conn.getresponse()
        http = response.status
        req = response.getheader('X-Infron-Request-Id','')
        obj = json.loads(response.read(320000))
    finally:
        conn.close()
    elapsed = round(1000*(time.monotonic()-start))
    assert re.fullmatch('[a-zA-Z0-9_-]{10,100}',req)
    for delay in (1,2,4):
        time.sleep(delay)
        status,result = provider_request(f'https://{HOST}/api/log/detail/'+req,key,ROUTE)
        detail = result.get('data') or {}
        if status==200 and detail.get('request_id')==req and detail.get('real_cost_usd') is not None:
            break
    else:
        raise RuntimeError('billing')
    amount = Decimal(str(detail['real_cost_usd']))
    assert 0<=amount<=RESERVE and http in (200,404)
    provider,answer,checks = judge(index,http,obj,detail)
    passed = all(checks.values())
    row = dict(id=file.stem,at=at,checkedAt=now(),label=label,http=http,model=MODEL,route=ROUTE,
               ref=hashlib.sha256(req.encode()).hexdigest()[:16],elapsedMs=elapsed,providerSeen=provider,
               requestedRoute=[expected or '拒绝'],outputLimit=32,input=json.dumps(body,ensure_ascii=False),
               output=answer or 'HTTP '+str(http),expected='693' if expected else '404，零扣费',
               log_prompt_tokens=detail['prompt_tokens'],log_completion_tokens=detail['completion_tokens'],
               billMatched=True,meteredUsd=str(amount),checks=checks,status='符合判据' if passed else '未达标')
    row['pass'] = passed
    assert key not in json.dumps(row)
    (folder/'private'/(file.stem+'.ref')).write_text(req)
    tmp=file.with_suffix('.tmp')
    tmp.write_text(json.dumps(row,ensure_ascii=False))
    tmp.replace(file)
    return row


def result(folder, plan, recording):
    """Only publish a completed, reconciled trial with an independent second sample."""
    data = json.loads((folder/'checks/preset.json').read_text())
    assert data['resourcesCleared'] and all(data['readback'].values())
    events = []
    for i in CASES:
        item = json.loads((folder/f'events/PS{i}.json').read_text())
        assert item['id']==f'PS{i}' and item['billMatched']
        assert json.loads(item['input'])==payload(i,'custom-jb-preset-'+plan['token'][:10])
        log = data['logs'][item['id']]
        assert Decimal(log['price'])==Decimal(item['meteredUsd'])
        checks = item['checks']
        if i==5:
            checks['无匹配端点时拒绝'] = item['http']==404 and log['rejected']
        else:
            checks['后台决策'] = bool(log.get('provider')) and log['provider']==item['providerSeen']
            checks['ZDR、禁止训练和禁止回退'] = log['policy']
        item['pass'] = all(checks.values())
        item['status'] = '符合判据' if item['pass'] else '未达标'
        events.append(item)
    timing, extra = [], []
    if plan.get('timing'):
        for n, target, stop in [(7,'openai',6),(9,'azure',8)]:
            files = sorted((folder/'events').glob(f'PT{n}-*.json'))
            assert STREAK-1<=len(files)<MAX_SAMPLES
            rows = [events[n-2]]
            for i,file in enumerate(files,1):
                obs=json.loads(file.read_text())
                assert file.stem==obs['id']==f'PT{n}-{i:02d}' and obs['input']==rows[0]['input']
                assert obs['at']<events[stop]['at'] and obs['pass']==(obs['providerSeen']==target)
                rows.append(obs)
            measurement=window(rows,target,data[target])
            timing.append(measurement)
            extra.extend(rows[1:])
        assert len(list((folder/'events').glob('*.json')))==len(events)+len(extra)
    all_rows = events+extra
    assert len({e['ref'] for e in all_rows})==len(all_rows)
    charge = sum(Decimal(e['meteredUsd']) for e in all_rows)
    assert 0<=charge<=RESERVE*len(CASES)
    instant = datetime.fromisoformat
    restored = instant(data['azure'])
    assert instant(events[4]['at'])<instant(data['openai'])<instant(events[5]['at'])<instant(events[6]['at'])<restored
    samples = [(instant(e['at'])-restored).total_seconds() for e in events[7:9]]
    assert 0<=samples[0]<samples[1] and samples[1]>=105
    message = '改回仅 Azure 后，'+'，'.join(f'约 {sec:.1f} 秒时走 {e["providerSeen"] or "未知线路"}'
                                           for sec,e in zip(samples,events[7:9]))+'。'
    issues = [e['id'] for e in all_rows if not e['pass']]
    interaction = data['locked'] and data['conflict']
    checks = [dict(kind='保存回读',note='刷新后模型、等级、供应商、延迟偏好与合规五组值一致。'+
                   ('互斥提示和联动锁定均出现。' if interaction else '未完整观察到互斥提示或联动锁定。'),
                   video=dict(task='API02',seq=len(recording['steps']))),
              dict(kind='选路复查',note=message),
              dict(kind='计费核对',note=f'{len(all_rows)} 笔计费回执合计 {charge:f} 美元。临时密钥及预设已清理。')]
    if issues:
        checks.append(dict(kind='未达标',note='、'.join(issues)+' 的实际结果与判据不符。'))
    return dict(id='API02',token=plan['token'],reviewedAt=now(),scope='预设与选路',checks=checks,
                recording=recording,receipts=all_rows,timing=timing,resourcesCleared=True,
                interaction=bool(interaction), status='有问题' if issues or not interaction else '没问题',
                next='按未达标请求核对预设版本、有效路由和决策日志。' if issues else
                '检查允许和排除名单冲突、ZDR 联动反馈。' if not interaction else
                '结论限于本次模型与服务等级，未测量延迟偏好达成率。')


def main(folder, batch):
    os.umask(0o077)
    root = Path(__file__).resolve().parents[1]
    assert __debug__ and folder.parent==root/'work' and folder.name.startswith('run-') and folder.resolve()==folder
    plan = json.loads((folder/'plan.json').read_text())
    assert plan['id']=='API02' and plan['presetConsent'] and Decimal(plan['left'])>=RESERVE*len(CASES)
    key = sys.stdin.read(512).strip()
    assert len(key)>=30 and not re.search(r'\s',key)
    steps = {'baseline':(2,3,4,5,6),'openai':(7,8),'restore':(9,),'later':(10,11)}
    if batch=='baseline':
        preflight(key,root)
    for n in steps[batch]:
        assert len(list((folder/'events').glob('PS*.json')))==n-2
        slug='custom-jb-preset-'+plan['token'][:10]
        if n in (7,9) and plan.get('timing'):
            sample(folder,n,lambda code:probe(folder,key,n,slug,code),RESERVE)
        else:
            probe(folder,key,n,slug)


if __name__=='__main__':
    main(Path(sys.argv[1]),sys.argv[2])
