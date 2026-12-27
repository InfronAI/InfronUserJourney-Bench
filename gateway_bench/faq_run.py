"""Attach the timestamped FAQ checks without replacing the video-based experiment feed."""
from datetime import datetime, timedelta
from decimal import Decimal
import json
import re

from . import ROOT
from .scope import RETIRED, validate_retained
from .protocol import digest, require

NAME = 'Infron-FAQ-136'
FOLDER = ROOT.parent/'studies/gateway-infron/faq'


def qualified_node(node, proof, at):
    """Apply the customer's strict documentary scope to an already checked statement."""
    if node.get('isZdr') is not True or node.get('pageZdr') is not True or not proof:
        return False
    if any(proof.get(field) is not True for field in ('verified', 'sameProject', 'coversZdr')):
        return False
    if any(not node.get(k) or node[k]!=proof.get(k) for k in ('model','endpoint','provider','region','tier')):
        return False
    protocols=proof.get('protocols')
    if not isinstance(protocols,list) or not node.get('protocols') or not set(node['protocols'])<=set(protocols):
        return False
    try:
        return datetime.fromisoformat(proof['start'])<=at<datetime.fromisoformat(proof['expires'])
    except (TypeError, ValueError, KeyError):
        return False


def validate_movie(key, row, start, end):
    movie=row['recording']
    steps=movie['steps']
    duration=movie['durationMs']
    base=f'faq/{key}/{key}'
    require(re.fullmatch(r'[A-Z]+[0-9]+',key) and movie['movie']==base+'.mp4'
            and movie['record']==base+'.json' and movie['poster']==base+'.jpg', '录像路径错误 '+key)
    require(60000<=duration<=180000 and movie['pages']==len({s['page'] for s in steps})>=20
            and movie['clicks']==sum(len(s['clicks']) for s in steps)>=20, '录制范围不足 '+key)
    require(movie['segments'] and movie['began']==movie['segments'][0]['began'] and
            abs(sum(part['source_ms'] for part in movie['segments'])-duration)<=42*len(movie['segments']),
            '录像时长与采集时钟不符')
    for segment in movie['segments']:
        began=datetime.fromisoformat(segment['began'])
        require(start<=began<began+timedelta(milliseconds=segment['source_ms'])<=end and
                segment['updates']>0, '录像超出采集时间')
    for n,s in enumerate(steps):
        until=steps[n+1]['ms'] if n+1<len(steps) else duration
        require(s['seq']==n+1 and s['label'] and re.fullmatch('[a-f0-9]{64}',s['frame'])
                and re.fullmatch(r'/(?:docs|models|dashboard)(?:/[a-zA-Z0-9_./-]+)?',s['page'])
                and 0<=s['ms']<=s['ready']<=s['still']<until
                and all(s['ms']<=click<=s['ready'] for click in s['clicks']), '录像步骤无效 '+key)
    if key!='ZDR11':
        return
    review=row['nodeReview']
    nodes=review['nodes']
    require(bool(review.get('dashboard'))==any(s['page'].startswith('/dashboard') for s in steps),
            '后台核验缺少独立画面')
    require(start<=datetime.fromisoformat(review['before']['at'])<datetime.fromisoformat(movie['began'])
            <datetime.fromisoformat(review['after']['at'])<=end, '缺少前后对照')
    require(len(nodes)==len(review['before']['nodes'])==len(review['after']['nodes'])==5 and
            len({(n['model'],n['provider'],n['endpoint'],n['region']) for n in nodes})==len(nodes),
            '端点范围不一致')
    for node,first,last in zip(nodes,review['before']['nodes'],review['after']['nodes'],strict=True):
        require(all(node[k]==v for k,v in last.items()) and
                all(first[k]==last[k] for k in ('provider','model','endpoint','tier','region','isZdr','pageZdr')),
                '两次目录核验不一致')
        frame=steps[node['seq']-1]
        protocol=steps[node['protocolStep']-1]
        require(frame['kind']=='policy' and all(frame[k]==node[k] for k in
                ('model','provider','region','endpoint','training','retention'))
                and protocol['kind']=='protocol' and protocol['model']==node['model']
                and node['protocols'] and set(node['protocols'])<=set(protocol['protocols'])
                and node['source']=='https://infron.ai/models/'+node['model'], '端点与录像不匹配')
        require(node['eligible'] is qualified_node(node,node.get('proof'),datetime.fromisoformat(review['checkedAt']))
                and node['projectApproved'] is None, '缺少适用的项目证明')
    original=next(n for n in nodes if n['model']==review['target'])
    log=review.get('requestLog') or {}
    catalog=log.get('catalog',{})
    samples=catalog.get('samples',[])
    require(catalog.get('method')=='GET' and catalog.get('url')=='https://llm.onerouter.pro/v1/models'
            and len(samples)==2, '缺少两次模型目录请求')
    for sample,tag in zip(samples,('before','after'),strict=True):
        target=next(n for n in review[tag]['nodes'] if n['model']==review['target'])
        provider=sample.get('provider',{})
        require(sample.get('model')==target['model'] and sample.get('http')==200
                and sample.get('at')==review[tag]['at'] and provider.get('is_zdr') is target['isZdr']
                and provider.get('endpoint_name')==target['endpoint']
                and provider.get('provider_slug')==target['provider'].lower()
                and provider.get('service_tier')==target['tier'].lower()
                and provider.get('data_collection_policy')==target['collection'], '模型目录请求与节点证据不一致')
    require(log.get('text')==dict(id='Z01',url='https://llm.onerouter.pro/v1/chat/completions',
                input='只回答一个数字。计算 21 乘以 33。',expected='693',output='693')
            and log.get('voice')==dict(url='wss://llm.onerouter.pro/v1/realtime',
                input='Say only the word OK.',maxOutputTokens=96),'请求输入与实测样本不一致')
    repeat=steps[original['repeatStep']-1]
    require(review['qualified']==sum(n['eligible'] for n in nodes) and repeat['kind']=='policy' and repeat['again']
            and any(s.get('cleared') for s in steps[original['seq']:original['repeatStep']-1])
            and all(original[k]==repeat[k] for k in ('model','endpoint','region','provider','retention','training')),
            '未复查同一端点')


def recording_assets(key, row):
    movie=row['recording']
    prefix='faq/'+key+'/'
    record=FOLDER/movie['record']
    content=json.loads(record.read_text())
    require(digest(record.read_bytes())==movie['recordSha256'] and content['id']==key
            and content['steps']==movie['steps'] and content['sha256']==movie['sha256']
            and content.get('review')==row.get('nodeReview')
            and content.get('presetReview')==row.get('presetReview')
            and content['video']['duration_ms']==movie['durationMs']
            and content['segments']==movie['segments']
            and digest((FOLDER/movie['movie']).read_bytes())==movie['sha256'], '录像文件或索引不一致')
    files={movie['movie'],movie['poster'],movie['record'],prefix+'steps.json'}
    index=json.loads((FOLDER/(prefix+'steps.json')).read_text())
    for entry,step in zip(index,movie['steps'],strict=True):
        path=prefix+step['frame']+'.jpg'
        require(entry==dict(id=step['seq'],frame_ms=step['still'],sha256=step['frame'])
                and digest((FOLDER/path).read_bytes())==step['frame'], '录像定位帧不符')
        files.add(path)
    return {name:FOLDER/name for name in sorted(files)}


def recorded_questions(run, questions):
    """Return only plans whose definitions match the hash recorded at test time."""
    catalog = json.loads(questions)
    qs = catalog['items']
    if 'industries' in catalog:
        from .industry import remove_new_plans
        require(questions==json.dumps(catalog,ensure_ascii=False,indent=2)+'\n','题库序列不匹配')
        if 'market' in catalog:
            from .model_plans import strip_for_archive
            strip_for_archive(catalog)
        remove_new_plans(catalog)
        questions=json.dumps(catalog,ensure_ascii=False,indent=2)+'\n'
    if any(g['id']=='compliance' for g in catalog['groups']):
        # Keep the original, signed-off question hash intact. Remove only the
        # exact, independently compiled plans that postdate this recording.
        from .question_bank import compliance_plans
        topic, plans = compliance_plans()
        require(questions==json.dumps(catalog,ensure_ascii=False,indent=2)+'\n'
                and topic in catalog['groups']
                and list(qs)==[k for g in catalog['groups'] for k in g['tasks']]
                and all(qs.get(k)==plan for k,plan in plans.items()),
                '合规计划与当前用例不一致')
        catalog['groups'].remove(topic)
        for k in plans:
            del qs[k]
        questions = json.dumps(catalog,ensure_ascii=False,indent=2)+'\n'
    validate_retained(run, qs, questions)
    return qs


def validate(run, questions):
    rows, calls = run['rows'], run['events']
    qs = recorded_questions(run, questions)
    start, end = (datetime.fromisoformat(run[k]) for k in ('started', 'ended'))
    require(run['product']=='Infron' and start<end, '核验对象或时段不符')
    linked, seen = set(), set()
    for k, r in rows.items():
        require(k == r['id'] and (k in RETIRED or (r['question'] == qs[k]['question'] and r['group'] == qs[k]['group']))
                and r['link'] == '#task/'+k+'/check' and r['checks'] and r['next'], '缺少问题依据 '+k)
        require(r['status'] in ('已核验','发现问题','客户端差异','部分核验','仅隔离','受限')
                and len(set(r['calls'])) == len(r['calls']), '问题结果重复或缺失 '+k)
        require(set(r['calls']) <= calls.keys(), '关联了未知请求 '+k)
        first, last = start, end
        if k == 'API02':
            first, last = (datetime.fromisoformat(run['followup'][t]) for t in ('started','ended'))
        if 'recording' in r:
            validate_movie(k, r, first, last)
        elif 'nodeReview' in r:
            raise ValueError('端点核验缺少录像')
        if r['status']=='已核验':
            require(any(calls[c].get('pass') for c in r['calls']) and
                    all(all(x.get('parts', [])) for x in r['checks']), '缺少通过依据 '+k)
        if r['status']=='仅隔离':
            require(not r['calls'], '隔离测试混入平台调用 '+k)
        for x in r['checks']:
            require(x['note'] and first <= datetime.fromisoformat(x['at']) <= last, '核验时间或内容无效 '+k)
        require(r['reviewedAt']==max([x['at'] for x in r['checks']]+[calls[c]['at'] for c in r['calls']]),
                '问题核验时间与证据不一致 '+k)
        linked.update(r['calls'])
    require(linked == calls.keys(), '存在未关联的回执')
    for row in rows.values():
        review=row.get('nodeReview')
        if not review:
            continue
        check=review['logReadback']
        code=check['control']
        require(code in row['calls'] and check['ref']==calls[code]['ref'] and
                check['model']==calls[code]['model'] and check['provider']==calls[code]['providerSeen'] and
                check['amount']==calls[code]['meteredUsd'] and check['matchedUsage'] and check['matchedCharge'] and
                check['http']==200 and datetime.fromisoformat(calls[code]['checkedAt'])<=datetime.fromisoformat(check['at'])<=end,
                '后台对照记录不匹配')
    for k, e in calls.items():
        require(e['id']==k and re.fullmatch('[a-f0-9]{16}',e['ref']) and e['ref'] not in seen
                and e['billMatched'] and 0<=Decimal(e['meteredUsd'])<=Decimal(e['reserved'])
                and start<=datetime.fromisoformat(e['at'])<=datetime.fromisoformat(e['checkedAt'])<=end,
                '回执计费或归属不符 '+k)
        seen.add(e['ref'])
        passed=e['http']==200 and bool(e.get('checks')) and all(e['checks'].values())
        status = ('符合判据' if passed else 'HTTP 错误' if e['http']!=200 else
                  '输出截断' if e.get('finish')=='length' else '业务未达标')
        require(e.get('pass') is passed and e['status']==status, '回执业务判定不一致 '+k)
        if e.get('parent'):
            require(e['parent'] in calls and calls[e['parent']]['at']<e['at'], '请求关联不完整 '+k)
    require(run['prices'].keys()<=run['ledger'].keys()<=calls.keys(), '计费复查关联不完整')
    for code, ledger in run['ledger'].items():
        e=calls[code]
        require(e['ref']==ledger['ref'] and Decimal(str(ledger['real_cost_usd']))==Decimal(e['meteredUsd'])
                and all(e['log_'+field]==ledger[field] for field in ('prompt_tokens','completion_tokens'))
                and datetime.fromisoformat(e['checkedAt'])<=datetime.fromisoformat(ledger['checked'])<=end,
                '复查的日志与请求不符')
    for code, rate in run['prices'].items():
        e=calls[code]
        net=(Decimal(rate['inputPrice'])*rate['input']+Decimal(rate['outputPrice'])*rate['output'])/10**6
        require((rate['input'],rate['output'],rate['model'],rate['provider'])==
                (e['log_prompt_tokens'],e['log_completion_tokens'],e['model'],e['providerSeen'])
                and rate['source']=='https://infron.ai/models/'+e['model']
                and rate['sourceHash']==run['public']['/models/'+e['model']]['sha256']
                and net==Decimal(rate['estimate']) and Decimal(rate['charged'])==Decimal(e['meteredUsd'])
                and Decimal(rate['charged'])-net==Decimal(rate['unroundedDelta'])
                and Decimal(rate['multiplier'])==Decimal(str(run['ledger'][code]['terms']['discount_rate']))
                and Decimal(rate['listPrice'])==Decimal(str(run['ledger'][code]['original_price_usd']))
                and net.quantize(Decimal('0.000001'))==Decimal(rate['estimatedAtLedgerPrecision'])
                and Decimal(rate['charged'])-Decimal(rate['estimatedAtLedgerPrecision'])==Decimal(rate['delta']),
                '费率复算不符 '+code)
    matrix=run['policy']
    require(len(matrix)==len({p['group'] for p in matrix})==len({p['textReceipt'] for p in matrix})==12
            and len({json.dumps(p['inputs'],sort_keys=True) for p in matrix})==12, '参数对照缺失')
    for p in matrix:
        e=calls.get(p['textReceipt'],{})
        require(p['inputs']==e.get('policy') and p['textHTTP']==e['http'] and p['textProvider']==e['providerSeen']
                and e['model']!=run['realtime']['model'], '文本与语音证据混用')
    ws=run['realtime']
    require(ws['mode']=='baseline' and ws['http']==101 and ws['created'] and ws['complete']
            and ws['frames']>0 and ws['audioBytes']>0 and ws['done'] and ws['close']==1000
            and start<=datetime.fromisoformat(ws['at'])<=datetime.fromisoformat(ws['balanceChecked'])<=end,
            '实时语音基线不完整')
    b={k:Decimal(v) for k,v in run['budget'].items()}
    require(sum(Decimal(e['meteredUsd']) for e in calls.values())==b['http']
            and b['realtimeWindow']==Decimal(run['realtime']['delta'])
            and b['change']==b['http']+b['realtimeWindow']+b['other']
            and b['cumulative']==b['previous']+b['change']<=b['limit'], '批次费用不一致')


    if 'API02' in rows:
        from .preset_review import validate_preset
        validate_preset(run, seen)

    if 'recheck' in run:
        validate_recheck(run, start, end, seen)


    if 'dashboardRetry' in run:
        validate_dashboard(run, end)


def validate_dashboard(run, end):
    """Keep console readbacks separate from new inferences and charges."""
    retry=run['dashboardRetry']
    first=datetime.fromisoformat(retry['started'])
    require(datetime.fromisoformat(run['recheck']['login']['retryAt'])<=first
            and datetime.fromisoformat(retry['previousEnd'])<first
            and datetime.fromisoformat(retry['ended'])==end
            and retry['additionalCalls']==0 and Decimal(retry['additionalUsd'])==0
            and retry['paymentSubmitted'] is False, '后台复测时间或新增费用不符')
    for role in ('primary','member'):
        login=retry[role]
        require(login['method']=='email_magic_link' and login['http']==200, '缺少复测登录依据')
    check=retry['memberCheck']
    require(first==datetime.fromisoformat(retry['primary']['at'])<datetime.fromisoformat(retry['ownerConfirmed'])
            <datetime.fromisoformat(retry['roleRestored'])<datetime.fromisoformat(retry['removedAt'])
            <datetime.fromisoformat(retry['member']['at'])<datetime.fromisoformat(check['at'])<=end
            and check['matched'] and check['inMenu'] is False and check['oldSessionChecked'] is False
            and run['rows']['G27']['status']!='已核验', '撤权前后身份或范围不一致')
    logs=retry['logs']
    require(logs.keys()==run['events'].keys(), '缺少后台请求明细')
    for code,log in logs.items():
        original=run['events'][code]
        require(log['key']==code and log['ref']==original['ref'] and log['unique'] and log['exact']
                and log['listed'] and log['model'] and log['billMatched']
                and Decimal(log['price'])==Decimal(original['meteredUsd'])
                and first<=datetime.fromisoformat(log['at'])<=end, '后台日志匹配失败 '+code)
    for code in ['Z01',*[p['textReceipt'] for p in run['policy']]]:
        log=logs[code]
        policy=run['events'][code]['policy']
        require(log.get('flowId') and log['success'] and log['azure']
                and log['zdr']==('yes' if policy['zdr'] else 'no')
                and log['collection']==policy['data_collection']
                and log['fallback']==('yes' if policy.get('allow_fallbacks',True) else 'no'),
                '文本路由与后台决策不符 '+code)
    ws=run['realtime']
    voice=retry['voice']
    started=datetime.fromisoformat(ws['at'])
    require(voice['matchedBy']=='model_time_tokens_amount' and voice['responseId'] is False
            and voice['unique'] and voice['model'] and voice['exact']
            and started<=datetime.fromisoformat(voice['created'])<=started+timedelta(milliseconds=ws['elapsedMs'])
            and first<=datetime.fromisoformat(voice['at'])<=end
            and voice['total']==ws['usage']['total_tokens'] and voice['inputMatched'] and voice['outputMatched']
            and Decimal(voice['price'])==Decimal(ws['delta']) and voice['flowId'] and voice['zdr']=='no'
            and voice['fallback']=='yes' and voice['collection']=='allow', '语音基线与后台匹配依据不符')
    team=run['rows']['G27']['recording']['steps']
    require(team[0]['target'] and team[0]['noKeys'] and team[1]['result']['count']==retry['retainedOwners']==1
            and not team[1]['result']['remainingMember'] and team[6]['onlyOwner'] and not team[7]['pending']
            and team[13]['amount']==retry['budgetUsd']==10 and team[13]['hard'] and team[13]['enabled']
            and not team[20]['knownCard'] and not retry['storedPaymentMethod']
            and not team[26]['submitted'], '团队与付款状态证据不足')
    for k,row in run['rows'].items():
        for proof in row['checks']:
            require(proof['kind']!='登录受限','过期的登录限制 '+k)
            if 'video' not in proof:
                continue
            where=proof['video']
            clip=run['rows'].get(where['task'],{}).get('recording')
            require(clip and proof['source']==clip['record'] and proof['sha256']==clip['recordSha256']
                    and 1<=where['seq']<=len(clip['steps'])
                    and clip['steps'][where['seq']-1]['page'].startswith('/dashboard'), '跨题录像定位错误 '+k)
        for step in row.get('recording',{}).get('steps',[]):
            if step['page']!='/dashboard/logs' or not step.get('key'):
                continue
            log=voice if step['key']=='WS' else logs.get(step['key'])
            require(log and all(step[field]==log[field] for field in step.keys() & log.keys()),
                    '录像与后台回执不符 '+k)



def validate_recheck(run, start, end, current_refs):
    """Tie each replay to its previous scope while keeping both sets of receipts distinct."""
    check=run['recheck']
    prior=check['previousCalls']
    status=check['priorStatus']
    require(re.fullmatch(r'[0-9a-f]{64}',check['sourceSha256'])
            and datetime.fromisoformat(check['previousEnd'])<start
            and status.keys()==run['rows'].keys()-{'API02'}, '补测基准或时间不符')
    require(prior and prior.keys()<=run['events'].keys(), '缺少原请求的复测结果')
    refs={x['ref'] for x in prior.values()}
    require(len(refs)==len(prior) and refs.isdisjoint(current_refs)
            and all(re.fullmatch(r'[a-f0-9]{16}',v) for v in refs), '补测重复使用旧回执')
    for key, old in prior.items():
        event=run['events'][key]
        require(old['status'] in ('符合判据','输出截断','HTTP 错误','业务未达标')
                and all(old[k]==event[k] for k in ('model','route')), '补测对照条件不匹配 '+key)
    old={k:Decimal(v) for k,v in check['previousBudget'].items()}
    require(old['previous']+old['change']==old['cumulative']==Decimal(run['budget']['previous'])
            and old['limit']==Decimal(run['budget']['limit'])
            and old['change']==old['http']+old['realtimeWindow']+old['other'], '补测预算未衔接')
    login=check.get('login')
    if login and login.get('http')==429:
        at=datetime.fromisoformat(login['at'])
        require(start<=at<=end and login['method']=='email_magic_link' and login['retryAfter']>0
                and at+timedelta(seconds=login['retryAfter'])==datetime.fromisoformat(login['retryAt']),
                '登录限流时间不符')


def include(data, assets):
    if not FOLDER.is_dir():
        return
    from .build import safe
    run = safe(json.loads((FOLDER/(NAME+'.json')).read_text()))
    validate(run, assets['questions.json'])
    for key,row in run['rows'].items():
        if 'recording' in row:
            assets.update(recording_assets(key,row))
    for suffix in ('.json','.xlsx'):
        assets[NAME+suffix]=FOLDER/(NAME+suffix)
    data['faqRun']=run
