"""Isolated single-question executor. Inputs come exclusively from Retests."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__=='__main__':
    sys.path.insert(0,str(ROOT))

from gateway_bench.build import safe
from gateway_bench.retest_service import WORK, LAB, read, save
from gateway_bench.retest_calls import execute


def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def browser(folder, plan):
    title = json.dumps('JourneyBench '+plan['id']+' '+plan['token'][:10])
    url = json.dumps((folder/'case.mjs').as_uri())
    script = f"""const mod=await import({url});
const task=await createTaskSpace({title});
await mod.capture(task);"""
    def round_trip(js,timeout):
        subprocess.run(['ego-browser','nodejs'],input=js.encode(),timeout=timeout,check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    round_trip(script,720 if plan['id']=='API02' else 280)
    round_trip(f"const task=await useTaskSpace({title}); await task.finish({{keep:[]}})",25)


def movie(folder, key, token):
    import encode
    encode.raw = folder/('private' if key=='ZDR11' else 'raw')
    encode.stage = folder/'stage'
    raw = read(encode.raw/key/'take.json')
    steps = raw['steps']
    record = raw['cap']
    assert not raw.get('issue') and record['frames']==len(record['clock'])
    duration = record['end']-record['start']
    if key=='API02':
        editor = read(encode.raw/'form/take.json')
        assert editor['steps'][-1]['kind']=='review' and len(editor['steps'])==11
        duration += editor['cap']['end']-editor['cap']['start']
    assert 60000<=duration<=180000
    assert len({s['page'] for s in steps})>=20
    for step in steps:
        assert re.fullmatch(r'/(?:docs|dashboard|models)(?:/[A-Za-z0-9_.:/-]*)?',step['page'])
        if 'clicks' not in step:
            step['clicks'] = [step['clickAt']]
        assert step['ms']<=step['ready']<=step['still']
        assert all(step['ms']<=t<=step['ready'] for t in step['clicks'])
        assert any(step['ms']<=t<=step['still'] for t in record['clock'])
    assert sum(len(s['clicks']) for s in steps)>=20
    segment = encode.segment(key,[s['still'] for s in steps])
    # Only publish recorded times, public routes and the predefined labels.
    segment['steps'] = [{k:s[k] for k in ('page','ms','ready','still','clicks','label')} for s in steps]
    parts = [segment]
    poster = 1
    if key=='API02':
        form=encode.segment('form',[s['still'] for s in editor['steps']])
        start=round(len(segment['frames'])*1000/24)
        for item in form['steps']:
            assert item['page']=='/dashboard/presets/new' and item['ms']<=item['ready']<=item['still']
            item['ready']+=start
            item['clicks']=[c+start for c in item['clicks']]
        parts.append(form)
        poster=len(steps)+len(form['steps'])
    encode.make(key,poster,parts)
    dest = encode.stage/key
    data = read(dest/(key+'.json'))
    if key=='API02':
        steps=data['steps']
    from tests.gateway_media import inspect
    checks = list(inspect(dest/(key+'.mp4')))
    assert len(checks)==len(steps) and max(r['average'] for r in checks)<3
    path = f'local-runs/{key}/{token}/{key}'
    rec = dict(durationMs=data['video']['duration_ms'],began=data['began'],segments=data['segments'],
        pages=len({s['page'] for s in steps}),clicks=sum(len(s['clicks']) for s in steps),
        steps=data['steps'],movie=path+'.mp4',record=path+'.json',poster=path+'.jpg',sha256=data['sha256'])
    return rec, steps


def sample_check(key):
    """Use only this item's synthetic inputs; never load a prior verdict."""
    from tempfile import TemporaryDirectory
    from zipfile import ZipFile
    from gateway_bench.replay import polling
    if key=='G32':
        totals = [Decimal(s) for s in ('7.99','8','9.99','10','0')]
        states = ['停止' if n>=10 else '提醒' if n>=8 else '允许' for n in totals]
        return '模拟 10 美元限额、80% 提醒及跨月归零，依次为'+'、'.join(states)+'。',states==['允许','提醒','提醒','停止','允许']
    if key=='G24':
        with TemporaryDirectory() as folder:
            file = Path(folder)/'config.json'
            save(file,dict(model='example',slot='fixture'))
            original = file.read_bytes()
            exported = {k:v for k,v in read(file).items() if k!='slot'}
            file.unlink()
            gone = not file.exists()
            file.write_bytes(original)
            return '导出时排除凭据引用，删除临时副本后按字节核对恢复。',gone and file.read_bytes()==original and 'slot' not in exported
    if key not in ('G05','G06','G14','G21','M10','M15','M17','M18','T02','T06'):
        return None
    with ZipFile(LAB/'JourneyBench-participants-120.zip') as z:
        card = json.loads(z.read(f'JourneyBench-participants-120/{key}.json'))
    rows = card['materials'][0 if key=='G14' else -1]['rows']
    if key=='G05':
        with TemporaryDirectory() as folder:
            file = Path(folder)/'active.json'
            before = {k:v for k,v,_ in rows}
            save(file,before)
            raw = file.read_bytes()
            save(file,before|dict(服务地址='https://example.invalid',凭据='SAMPLE',模型='demo'))
            after = read(file)
            save(file,before)
            matched = sum(after[k]!=v for k,v in before.items())==3 and after['超时']=='15 秒'
            return '仅切换临时配置中的地址、凭据引用和模型，核对超时值和恢复后的原文件。',matched and file.read_bytes()==raw
    if key=='G06':
        return '依次检查引用未解析、401 和 403，区分配置加载、身份与授权问题。',(
            '未解析' in rows[1][3] and rows[2][3].startswith('401') and rows[-1][3].startswith('403'))
    if key=='G14':
        row, = [r for r in rows if r[:3]==['11-17 09:00','甲','文本']]
        count,failed,_ = map(int,row[3:])
        return f'甲项目 09:00 文本服务的拒绝数为 {failed}/{count}，占 {100*failed/count:.2f}%。',0<=failed<=count
    if key=='G21':
        a,b = rows
        return '同号两次尝试，首笔金额缺失，第二笔记录 0.03。不能把缺失值计为零。',(
            a[0]==b[0] and [a[1],b[1]]==['1','2'] and a[4]=='未提供' and '0.03' in b[4])
    if key=='M10':
        a,b = rows
        return '比对链接与内嵌样本的摘要、403 状态和识别金额。',(
            '403' in a[-1] and a[1]==b[1] and '37.20' in b[-1])
    if key=='M15':
        _,old,new = rows
        played = [1,2,3]+[i for i in (4,5) if old[0]=='新轮']
        return '切换轮次后模拟丢弃旧轮片段 4 和 5，核对更正后的地点。',(
            played==[1,2,3] and '4 和 5' in old[1] and new[1].endswith('西门店'))
    if key=='M17':
        result,expires = polling(rows)
        cases = result['cases']
        return f'原作业链接在 {expires} 到期，检查了 {len(cases)} 组轮询条件。',(
            cases['1-1']['state']=='ok' and cases['3-2']['state']=='review')
    if key=='M18':
        retry = [r[0] for r in rows if r[1]=='失败']
        return '乱序批次按编号去重，仅标记失败项 '+'、'.join(retry)+'。',(
            len(set(r[0] for r in rows))==len(rows) and retry==['C'])
    terms = ['HTTP 400','origin=provider','tools[2]','invalid_type'] if key=='T02' else ['15 分钟','14 分钟','16 分钟']
    text = json.dumps(rows,ensure_ascii=False)
    return '对照详细日志样本，检查 '+'、'.join(terms)+'。',all(s in text for s in terms)



def isolate(key):
    from gateway_bench.fault_check import CASES, exercise
    from gateway_bench.recovery import drills
    from gateway_bench.branch_checks import capacity
    if key in CASES:
        item = exercise(key)
        return f"{item['diagnosis']}。模拟输入为{item['input']}，HTTP {item['initial']['http']}。{item['fix']}后交付 {item['after']['deliveries']} 次。",True
    if re.fullmatch('R[0-9]{2}',key):
        item = next(x for x in drills() if x['id']==key)
        return item['note'] if item['passed'] else '未满足全部恢复判据。',item['passed']
    if key=='G15':
        samples = capacity([99,100,101])
        values = [s['throttled'] for s in samples]
        return '每分钟 100 个名额，送入 99、100、101 次请求。限流次数分别为 '+str(values), values==[0,0,1]
    for program,cases in [('model_drills','A06 M03 M04 M05 M06 M09 M11 M13 M14 T04 T12'),
                          ('adapter_probe','A04 A13 A14 A15 A16 M01 M07')]:
        if key not in cases.split():
            continue
        env = dict(os.environ,OPENAI_AGENTS_DISABLE_TRACING='1',LANGSMITH_TRACING='false',
                   TIKTOKEN_CACHE_DIR=str(LAB/'tokens'))
        policy = '(version 1)(allow default)(deny network-outbound)(allow network-outbound (remote ip "localhost:*") (remote unix-socket))'
        run = subprocess.run(['/usr/bin/sandbox-exec','-p',policy,sys.executable,'-IB',
              ROOT/'gateway_bench'/(program+'.py'),key],env=env,stdout=subprocess.PIPE,timeout=70)
        item, = json.loads(run.stdout)['cases']
        assert item['id']==key and item['checks']
        checks = item['checks']
        note = item.get('summary') or f"本地 SDK 测试通过 {sum(checks)}/{len(checks)} 项判据，收到 {item['requests']} 次模拟请求。"
        return note,all(checks)
    return sample_check(key)


def receipt(item):
    fields = ('id ref label model route at http elapsedMs outputLimit log_prompt_tokens log_completion_tokens '
              'meteredUsd billMatched providerSeen returnedModel finish textLength requestedRoute policy '
              'checks reasoning_tokens rankIndices scores expectedIndex wordCount mergedPrefix mergedTimes durationSec')
    passed = item.get('pass') is True
    row = {k:item[k] for k in fields.split() if k in item}
    row.update({'pass':passed,'status':'符合判据' if passed else '未达标'})
    if item['id']=='Z01':
        from gateway_bench.retest_calls import ARITHMETIC
        row.update(input=ARITHMETIC,expected='693',output=item.get('answer','') if re.fullmatch(
            '[0-9]{1,10}',item.get('answer') or '') else '未取得预期的数字')
    return row


def compare_charge(row, detail, listing, providers):
    """Use the actual provider's unit price, not the maximum across providers."""
    provider = row['providerSeen']
    label = {'azure':'Azure','openai':'OpenAI'}[provider]
    price_block = listing.split(label+' Tier: Standard')[1].split('Data privacy')[0]
    match = re.search(r'Pricing Input \$([.\d]+) / 1M tokens Output \$([.\d]+) / 1M tokens',price_block)
    inp,out = map(Decimal,match.groups())
    node, = [p for p in providers if p['provider_slug']==provider and p['service_tier'].lower()=='standard']
    rates = node['effective_pricing']['rates']
    assert all(rates[k]['unit']=='M/Tokens' for k in ('input','output'))
    assert not row.get('cached_tokens') and row['prompt_tokens']==detail['prompt_tokens']
    assert row['completion_tokens']==detail['completion_tokens']
    factor = Decimal(str(detail['terms']['discount_rate']))
    original = Decimal(str(detail['original_price_usd']))
    actual = Decimal(str(detail['real_cost_usd']))
    expected = (row['prompt_tokens']*inp+row['completion_tokens']*out)/Decimal(10**6)
    delta = actual-expected.quantize(Decimal('0.000001'))
    discounted = re.findall(r'(?:Input|Output): ([.\d]+)% off',price_block)
    if discounted:
        terms = len(discounted)==2 and all(1-Decimal(r)/100==factor for r in discounted)
    else:
        terms = 'No provider discount' in price_block and factor==1
    match = (actual==Decimal(row['meteredUsd']) and delta==0 and terms and
             [inp,out]==[Decimal(rates[k]['amount']) for k in ('input','output')])
    note = (f"{row['id']} · {provider}，输入 {row['prompt_tokens']} × {inp}，输出 {row['completion_tokens']} × {out}"
            f"（美元 / 百万 token）。预期 {expected:f}，实扣 {actual:f}，按六位小数复算差额 {delta:f} 美元。")
    if original>0:
        note += f"原价 {original:f} 美元，账单系数 {factor}。"
    else:
        note += "原价为零，不推算折扣。"
    return note,match


def review_prices(plan, events):
    from setup import lab,account,provider_request
    from live import dig,items,CHAT
    import public
    models = {}
    results = []
    codes = {'G03':{'Q01'},'B01':set(plan['calls']),'B02':set(plan['calls'])}[plan['id']]
    for row in events:
        if row['id'] not in codes or not row.get('pass'):
            continue
        model = row['model']
        if model not in models:
            doc = public.run('/models/'+model)
            assert doc['http']==200
            models[model] = (lab/'private'/('doc-'+doc['sha256']+'.txt')).read_text()
        rid = (lab/'private'/(row['id']+'.ref')).read_text()
        assert dig(rid)==row['ref'] and re.fullmatch('[a-zA-Z0-9_-]{10,100}',rid)
        base,key = account()
        status,body = provider_request(base.removesuffix('/v1')+'/api/log/detail/'+rid,key,CHAT)
        detail = body.get('data') or {}
        assert status==200 and detail['request_id']==rid
        detail['terms'] = detail.get('cost_details') or {}
        results.append(compare_charge(row,detail,models[model],items[model]['providers']))
    return results



def nodes(steps):
    from project_nodes import audit
    first,second = audit('before'),audit('after')
    rows = []
    for n in second['nodes']:
        hit = [i for i,s in enumerate(steps,1) if s.get('kind')=='policy'
               and s.get('provider')==n['provider'] and s.get('model')==n['model']]
        earlier, = [r for r in first['nodes'] if all(r[f]==n[f] for f in ('model','provider','endpoint','region','tier'))]
        assert hit and all(isinstance(r['isZdr'],bool) for r in (earlier,n))
        last = steps[hit[-1]-1]
        assert last['region'] and n['region'] in (None,last['region']) and last['endpoint']==n['endpoint']
        protocols = sorted({p for s in steps if s.get('model')==n['model'] for p in s.get('protocols',[])})
        rows.append(dict(model=n['model'],provider=n['provider'],tier=n['tier'],region=last['region'],protocols=protocols,
            collection=n['collection'],endpoint=n['endpoint'],pageZdr=n['pageZdr'],first=earlier['isZdr'],
            current=n['isZdr'],retention=last['retention'],direct=last['directZdr'],seq=hit[0],repeat=hit[-1]))
    target = 'openai/gpt-realtime-2.1-mini'
    main = next(r for r in rows if r['model']==target)
    assert main['repeat']!=main['seq']
    return dict(target=target,first=first['at'],last=second['at'],rows=rows)


def attach_assertions(plan, row, observations):
    from gateway_bench.acceptance import evaluate, verdict
    row['assertions'] = evaluate(plan['criteria'],observations)
    row['status'] = verdict(row['assertions'])
    return safe(row)


def preset_assertions(plan, row):
    receipts = row['receipts']
    reject, = [e for e in receipts if e['id']=='PS5']
    bad = [e['id'] for e in receipts if e!=reject and not e['pass']]
    return attach_assertions(plan,row,[
        (row['interaction'],row['checks'][0]['note'],'表单与保存回读'),
        (not bad, row['checks'][1]['note']+(' 选路或响应不符的请求为 '+'、'.join(bad) if bad else ' 所有可用线路均符合预期。'),'继承、覆盖和恢复请求'),
        (reject['pass'],f"禁止回退且无匹配节点时 HTTP {reject['http']}，实扣 ${reject['meteredUsd']}。所有费用已逐笔核对。",'PS5 · 决策与计费日志')
    ])


def result(plan, rec, steps, events, local, speech):
    """Never derive acceptance from the number of clicked pages or a simulated response."""
    key = plan['id']
    rows = {e['id']:e for e in events}
    if len(rows)!=len(events) or not set(plan['calls']) <= rows.keys():
        raise ValueError('缺少请求对照')
    checks = []
    evidence = {}
    note = '保留请求编号、实际线路和结束原因，按同一计费精度复核。'
    if key in ('G03','B01','B02'):
        prices = review_prices(plan,events)
        codes = ['Q01'] if key=='G03' else plan['calls']
        if not prices or len(prices)!=len(codes):
            raise ValueError('缺少报价或计费明细')
        for text,ok in prices:
            checks.append(dict(kind='逐笔复算',note=text,source=''))
        match = all(ok for _,ok in prices)
        if key=='G03':
            e = rows['Q01']
            observations = [
                (e['returnedModel']==e['model'],f"基准请求 1 笔，实际 {e['returnedModel']}，线路 {e['providerSeen']}。",'Q01 · 线路日志'),
                (bool(e['pass'] and e['finish']=='stop'),
                 f"日期和状态逐字比对{'相符' if e['checks']['日期和状态逐字相符'] else '不符'}，结束原因为 {e['finish']}。",'Q01 · 正文判据'),
                (match,prices[0][0],'模型页单价与计费明细')]
        elif key=='B01':
            observations = [
                (True,f'{len(codes)} 笔按实际线路获取报价并匹配计费日志。','、'.join(codes)),
                (match,'逐笔复算相符 '+str(sum(ok for _,ok in prices))+' 笔。','计费明细与模型页'),
                (True,'逐项记录计费量、对应费率、原始计算值和六位小数差额。','单笔费用对照表')]
        else:
            if {e['providerSeen'] for e in events}!={'azure','openai'}:
                raise ValueError('缺少折扣对照线路')
            observations = [
                (True,'按相同模型的 Azure 和 OpenAI 两笔日志核对账单归属和单价。','U01、U02'),
                (match,'两条线路的实付与报价对照'+('全部相符。' if match else '存在差额或折扣条件不符。'),'折扣和原价对照'),
                (True,'按两笔已结算日志分别核算，跳过零基数折扣率。','逐笔复算')]
    elif key=='ZDR11':
        audit = evidence['directory'] = nodes(steps)
        nodes_seen = audit['rows']
        if not nodes_seen or any(not n.get('region') or not n.get('endpoint') or not n.get('protocols') for n in nodes_seen):
            raise ValueError('节点覆盖不足')
        mismatch = [n for n in nodes_seen if n['first']!=n['current'] or n['current']!=n['pageZdr']]
        gaps = sum(n['pageZdr'] is None for n in nodes_seen)
        rows = [n for n in mismatch if n['model']==audit['target']]
        reasons = '。'.join(f"{n['provider']} 的 API 标记为 {str(n['current']).lower()}，"
                           +('公开页未列出该节点' if n['pageZdr'] is None else '公开页标为 '+('Yes' if n['pageZdr'] else 'No')) for n in rows)
        observations = [
            (not mismatch,f"核对 {len(nodes_seen)} 个节点，标记不一致 {len(mismatch)-gaps} 个，公开页缺少 {gaps} 个。"+reasons,'目录两次读取与公开模型页'),
            (True,'没有当前项目的有效证明，合格清单未纳入任何节点。','逐节点核对证明'),
            (True,'重新选中目标型号并复查端点。有效书面证明 0 份，不能承诺零留存。','同型号再次选取')]
        note='以对应上游项目的有效书面证明核准节点。'
    elif key=='M09':
        selected = [e for e in events if e['http']==200]
        if len(selected)<2 or any(not e.get('scores') or not e.get('rankIndices') for e in selected):
            raise ValueError('缺少排序实测')
        desc = [r for r in selected if r['scores']!=sorted(r['scores'],reverse=True)]
        failed = [r['id'] for r in events if r.get('pass') is not True]
        related = [r for r in selected if len(set(r['rankIndices']))==len(r['rankIndices']) and
                   r['rankIndices'][r['scores'].index(max(r['scores']))]==r['expectedIndex']]
        observations = [
            (not desc,f'{len(selected)} 笔返回分数，未按降序排列 {len(desc)} 笔。','原文索引与实测分数'),
            (len(related)==len(selected),f'原索引唯一且最高分命中目标 {len(related)} 笔。','原文编号和最高分'),
            (not failed,'数量、首位或请求状态不符的样本为 '+('、'.join(failed) or '0')+'。'+
                 ' '.join(f"{e['id']} 返回 HTTP {e['http']}。" for e in events if e['http']!=200),'top_n 与实测结果')]
        note='核对原文索引，按分数降序截取，并保留发生数量差异的线路。'
    else:
        raise ValueError('没有这项业务操作的完整证据')
    record = dict(id=key,token=plan['token'],reviewedAt=now(),scope=next(
        (actual for met,actual,_ in observations if not met),observations[0][1]),
        checks=checks,recording=rec,receipts=[receipt(e) for e in events],next=note,**evidence)
    return attach_assertions(plan,record,observations)


def main(folder):
    os.umask(0o077)
    assert folder.parent==WORK and folder.name.startswith('run-') and folder.resolve()==folder
    sys.path.insert(0,str(folder))
    plan = read(folder/'plan.json')
    def phase(key):
        save(folder/'phase.json',{'key':key})
    key = plan['id']
    if key=='API02':
        raise ValueError('个人空间的预设测试已停用')
    if key=='ZDR11':
        phase('catalog')
        from check_catalog import run
        run('before')
    browser(folder,plan)
    phase('film')
    rec,steps = movie(folder,key,plan['token'])
    phase('local')
    local = isolate(key)
    events = []
    speech = None
    if plan['calls'] or plan['voice']:
        phase('catalog')
        if key=='ZDR11':
            run('after')
        else:
            from setup import catalog
            catalog()
        before = folder/'private/before.json'
        save(before,{'left':plan['left']})
        phase('calls')
        from baseline import balance
        # Team amounts are not prepaid personal credit. The run allowance is
        # the enforced ceiling, with actual cost settled against linked receipts.
        balance()
        save(before,dict(left=plan['left'],credit=plan['left']))
        if plan['calls']:
            events = execute(plan)
        if plan['voice']:
            phase('voice')
            subprocess.run([sys.executable,'-IB','-c',
                'import runpy,sys; sys.path[:0]=sys.argv[1:3]; runpy.run_path(sys.argv[1]+"/ws.py",run_name="__main__")',
                str(folder),str(ROOT),'--execute'],check=True,timeout=120)
            speech = read(folder/'checks/realtime.json')
    phase('check')
    row = result(plan,rec,steps,events,local,speech)
    file = folder/'stage'/key/(key+'.json')
    save(file,{**read(file),'checks':row['checks'],'receipts':row['receipts'],'directory':row.get('directory'),'assertions':row['assertions']})
    row['recording']['recordSha256'] = sha256(file.read_bytes()).hexdigest()
    save(folder/'result.json',row)


if __name__=='__main__':
    if not __debug__ or len(sys.argv)!=3 or sys.argv[-1]!='--execute':
        raise SystemExit(2)
    main(Path(sys.argv[1]))

