"""Check the independently timed Presets experiment and its evidence."""
from datetime import datetime
from decimal import Decimal
import re

from .protocol import require
from .preset_timing import LIMIT, window


def validate_intervals(review, refs, end):
    """Recompute switch windows from the individual dispatch times and routed providers."""
    t = review['timing']
    instant = datetime.fromisoformat
    start = instant(t['boundAt'])
    settled = instant(t['balanceAt'])
    require(instant(review['changes']['clean']['at']) < start < settled < instant(t['revokedAt'])
            < instant(t['removedAt']) <= end and t['input'] == review['requests'][2]['input']
            and t['readback']['only'] == 'azure' and all(t['readback'].values()), '间隔复测配置或清理时间不符')
    events = {e['id']:e for e in t['receipts']}
    require(len(events)==len(t['receipts']) and len(t['groups'])>=2, '间隔复测缺少独立样本')
    total = Decimal(0)
    previous = 'azure'
    checked_ids = set()
    ordered = []
    for index,g in enumerate(t['groups'],1):
        key = f'T{index}'
        target = g['target']
        zero = instant(g['zero'])
        ids = [key+'-before']+[f'{key}-{i+1:03}' for i in range(len(g['ids']))]
        require(g['id']==key and ids==[g['baseline'],*g['ids']] and set(ids)<=events.keys()
                and g['previous']==previous and {previous,target}=={'azure','openai'}
                and g['verb']=='PUT' and g['http']==200 and g['readbackTarget']==target
                and start < instant(g['saveStarted']) < zero <= instant(g['readback']) < settled,
                '切换方向、时间或对照缺失')
        ordered.extend(ids)
        rows = [events[i] for i in ids]
        require(instant(rows[0]['received']) < instant(g['saveStarted']) and rows[0]['pass']
                and instant(rows[0]['at']) > start, '保存前未核实原线路')
        for n,e in enumerate(rows):
            sent, received, checked = (instant(e[k]) for k in ('at','received','checkedAt'))
            ref = e['ref']
            fee = Decimal(e['meteredUsd'])
            require(ref not in refs and re.fullmatch('[a-f0-9]{16}',ref) and sent < received <= checked <= settled
                    and e['offset']==round((sent-zero).total_seconds()*1000)
                    and e['expected']==(target if n else previous) and e['pass']==(e['providerSeen']==e['expected'])
                    and e['http']==200 and e['model']==t['input']['model'] and e['answer']=='693'
                    and e['tier']=='standard' and e['billMatched'] and 0<=fee<=Decimal('0.0005'),
                    '间隔复测回执不符')
            refs.add(ref)
            total += fee
            if 'dashboard' in e:
                d = e['dashboard']
                require(d['sample']==e['id'] and d['ref']==ref and d['exact'] and d['listed'] and d['flowId']
                        and d['model'] and d['provider'].lower()==e['providerSeen'] and d['retries']=='0'
                        and d['fallback']=='no' and d['zdr']=='yes' and d['collection']=='deny'
                        and d['billMatched'] and Decimal(d['price'])==fee and checked<=instant(d['at'])<=end,
                        '间隔复测与后台决策不符')
                checked_ids.add(e['id'])
        computed = window(rows[1:],target,g['zero'])
        require(all(g[k]==v for k,v in computed.items()), '间隔复测的生效时间与回执不符')
        previous = target
        start = max(instant(e['checkedAt']) for e in rows)
    require(ordered==list(events) and checked_ids and
            total==Decimal(t['charged'])==Decimal(t['observedDelta'])<=Decimal(t['cap'])==LIMIT,
            '间隔复测账单或证据不完整')
    return total


def validate_preset(run, refs):
    row = run['rows']['API02']
    review = row['presetReview']
    period = run['followup']
    instant = datetime.fromisoformat
    begin, end = instant(period['started']), instant(period['ended'])
    require(period['id'] == row['id'] and instant(run['ended']) < begin < end == instant(row['reviewedAt'])
            and all(begin <= instant(c['at']) <= end for c in row['checks']), '预设核验时间不符')
    steps = row['recording']['steps']
    stage = {s['kind']:s for s in steps}
    provider = review['provider']
    require(len(review['configuration']) == 5 and stage['new']['initial'] == [False]*5
            and stage['review']['json'] == stage['readback']['json'] == {'provider':provider}
            and stage['review']['model'] == stage['saved-route']['model'] == 'openai/gpt-4.1-mini'
            and stage['conflict']['warning'] and stage['privacy']['fields'][-1] == [True,True]
            and stage['saved-route']['only'] == 'azure' and provider['only'] == ['azure']
            and provider['allow_fallbacks'] is False and provider['zdr'] and provider['data_collection']=='deny'
            and stage['restore']['json'] == {'provider':provider}
            and stage['switch-openai']['json'] == {'provider':dict(provider,only=['openai'])}
            and review['formClicks']==sum(len(s['clicks']) for s in steps[stage['new']['seq']-1:stage['save']['seq']])
            and review['formMs']==stage['save']['ready']-stage['new']['ms'], '预设保存、回读或变更证据不符')
    times = review['changes']
    require(times['bound']['bound']==1 and times['bound']['prior']==0
            and times['revoke']['noKeys'] and times['clean']['presetRemoved']
            and end>=instant(times['clean']['at']) > instant(times['revoke']['at']), '临时资源未清理')
    calls = review['requests']
    require([c['id'] for c in calls] == ['PS'+str(i) for i in range(12)], '预设对照不全')
    total = Decimal(0)
    last = begin
    for n, event in enumerate(calls):
        stamp = instant(event['at'])
        ref = event['ref']
        fee = Decimal(event['charged'])
        require(ref not in refs and re.fullmatch('[0-9a-f]{16}',ref) and event['logMatched']
                and last<=stamp<=instant(event['checkedAt'])<=end and fee>=0, '预设回执重复或时间不符')
        refs.add(ref)
        last = instant(event['checkedAt'])
        total += fee
        if n<2:
            require(event['scope']=='configured' and event['insufficient'] and event['http']==429
                    and not fee and event['outcome']=='余额受限', '余额限制不能归因给预设')
            continue
        log = event['dashboard']
        require(event['scope']=='temporary' and instant(times['bound']['at'])<stamp<instant(times['revoke']['at'])
                and log['ref']==ref and log['sample']==event['id'] and log['billMatched'] and log['exact']
                and log['model'] and log['listed'] and fee==Decimal(log['price'])
                and last<=instant(log['at'])<=end, '预设与后台回执不符')
        if event.get('seq'):
            frame = steps[event['seq']-1]
            require(frame['page']=='/dashboard/logs' and frame['sample']==event['id'], '预设日志录像错位')
        if n==5:
            require(event['input']['provider']==dict(only=['google-vertex'],allow_fallbacks=False)
                    and event['http']==404 and not fee and not event['prompt_tokens'] and not event['completion_tokens']
                    and log['all404'] and log['matches']==2 and all(log['observed']) and event['outcome']=='符合',
                    '没有证实拒绝与零扣费')
            continue
        require(event['http']==200 and event['answer']==event['expected']=='693' and event['returnedModel']
                and event['tier']=='standard' and event['provider']==log['provider'].lower() and log['flowId']
                and log['zdr']=='yes' and log['collection']=='deny' and log['fallback']=='no' and log['retries']=='0',
                '预设路由和控制台决策不符')
        expected = 'openai' if n in (4,7,8) else 'azure'
        require(event['expectedRoute']==expected and (event['outcome']=='符合')==(expected==event['provider']),
                '预设选路判定不符')
        if n>=7:
            change = instant(times['openai' if n<9 else 'azure']['at'])
            require(change<stamp and (n>=9 or stamp<instant(times['azure']['at']))
                    and event['afterSaveSeconds']==round((stamp-change).total_seconds(),3), '变更后请求时间不符')
    require(calls[2]['input']==calls[7]['input']==calls[9]['input']==calls[10]['input']
            and calls[3]['input']==dict(calls[2]['input'],preset='custom-jb-preset-1224-qa')
            and calls[4]['input']==dict(calls[3]['input'],provider={'only':['openai']})
            and calls[3]['input']==calls[6]['input']==calls[8]['input']==calls[11]['input']
            and [c['id'] for c in calls if c['outcome']=='选路不符']==['PS9']
            and row['status']=='发现问题', '变更前后需要同一请求对照')
    addition = validate_intervals(review,refs,end)
    require(total == Decimal(review['charged']) <= Decimal(review['cap']) == LIMIT
            and total+addition==Decimal(review['totalCharged'])
            and Decimal(run['budget']['cumulative'])+total+addition == Decimal(review['cumulative']) <= Decimal(run['budget']['limit']),
            '预设追加费用不符')
