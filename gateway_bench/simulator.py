"""Bounded, deterministic recovery comparisons for online and offline readers.

Precompute every allowed setting using the same local reference policy as the
catalog. The viewer selects a record. It cannot send requests or run commands.
"""
from itertools import product

from .recovery import (Batch,breaker_sequence,fallback,nested,restart_stream,
                       resume_job,retry,rollout,rotate)


def summary(state,title,events,why):
    if state not in {'ok','stop','review'} or not title or not events or not why:
        raise ValueError('incomplete scenario result')
    return {'state':state,'title':title,'timeline':events,'reason':why}


def timed(profile,limit,window):
    busy=profile=='R02'
    events=([(503,None)]*3 if busy else [(429,2),(429,4)])+[(200,None)]
    run=retry(events,limit=limit,deadline=window,jitter=.2 if busy else 0)
    sequence=[]
    for idx,t in enumerate(run['at_seconds']):
        code,after=events[idx]
        if code==200:detail='200 · 收到完整回答'
        elif after is None:detail=f'{code} · 本次退避 {2**idx+.2:g} 秒'
        else:detail=f'{code} · 要求等待 {after} 秒'
        sequence.append([f'{t:g} 秒',detail])
    reached=bool(run['delivered'])
    suggestion=('成功后停止，没有再次调用。' if reached else
                '下一次尝试不会早于等待时间。恰好到达截止时间也要停止。' if run['decision'].startswith('超出') else
                '初次请求也占一次额度。客户端与网关共同遵守这个上限。')
    return summary('ok' if reached else 'stop',f"{run['decision']} · {len(sequence)} 次请求",sequence,suggestion)


def persistent(code):
    run=retry([(code,None),(200,None)],limit=4,deadline=10)
    fix={400:'在隔离副本校验参数，移除不受支持字段。',401:'核对凭据引用和生效版本，不记录明文。',
         402:'核对余额、预留及组织限额，禁止自动充值。',403:'核实角色、模型和地域策略。',
         404:'检查版本前缀、模型 ID 和实际出站路径。',422:'按错误中的路径核对嵌套字段类型。'}[code]
    return summary('stop',run['decision'],[['收到',f'HTTP {code}'],['尝试次数',f"{len(run['at_seconds'])} 次"]],
                   fix+'输入或授权条件没有变化时，禁止原样重发。')


def shared(layers,limit):
    app,gateway=layers
    data=nested(app,gateway,limit)
    rows=[[f"客户端第 {v['client']} 次",f"网关第 {v['gateway']} 次 · {v['status']}"] for v in data['attempts']]
    return summary('stop',f"实际尝试 {len(rows)} 次 · 两层最多 {data['unbounded_product']} 次",rows,
                   '各层均包含第一次请求。共用的剩余次数耗尽，或两层已完成所有尝试时停止。')


def lookup(states):
    data=resume_job(states)
    events=[['第 1 步','已提交，连接超时']]+[[f'查询 {i}',s] for i,s in enumerate(data['timeline'],1)]
    return summary('ok' if data['delivered'] else 'review',
                   f"{data['outcome']} · 提交 {data['submits']} 次",events,
                   '用原作业号查询，最多两次。无可靠状态时不重新提交，先核对处理结果和用量。')


def stream(confirmed):
    run=restart_stream(['甲','乙'],['甲','乙','丙'],confirmed)
    rows=[['第 1 段','甲乙 · 流已断开，回答不完整']]
    if confirmed:rows.append(['再次生成','甲乙丙 · 独立结果'])
    return summary('ok' if confirmed else 'review',f"展示「{run['display']}」 · {run['cost_records']} 条用量记录",
                   rows,'旧内容保留为未完成。明确同意并确认没有待执行工具后，才能单独生成新回答。')


def diversion(kind,label,attrs):
    needs={'R07':{},'R08':{'region':1,'training':False,'retention_days':0},
           'R09':{'tools':True,'strict':True}}[kind]
    run=fallback([('B',attrs)],budget=0 if kind=='R07' else None,required=needs)
    accepted=bool(run['calls'])
    reasons={'training':'训练限制不符','retention_days':'缺少零留存证明','region':'区域不符',
             'tools':'不支持工具','strict':'缺少严格结构能力'}
    gap='全部满足' if accepted else '、'.join(reasons.get(k,k) for k in run['rejected'][0][1].split(','))
    why={'R07':'上限为零。模型价格和附加费用都必须确定为零。','R08':'要求原区域、禁止训练和零留存。三项必须同时有依据。',
         'R09':'备用模型必须支持工具和严格结构，不能通过丢弃参数来恢复。'}[kind]
    return summary('ok' if accepted else 'stop',run['state'],
                   [['候选 B',label],['资格检查',gap],['模拟调用',f"{len(run['calls'])} 次"]],why)


def circuit(passed):
    run=breaker_sequence(passed)
    rows=[['第 0 至 2 秒','连续失败 3 次，暂停调用'],['第 3 至 31 秒','冷却中，拒绝新请求'],
          ['第 32 秒',f"同时尝试 8 次，仅放行 {run['probes']} 次探测"],
          ['第 33 秒','恢复放行' if run['next_admitted'] else f"继续暂停至第 {run['blocked_until']} 秒"]]
    return summary('ok' if passed else 'stop','探测成功，解除熔断' if passed else '探测失败，重新计时',
                   rows,'只让一个探测请求进入。完成探测之前，其他请求保持暂停。')


def reference_update(allowed,new):
    result=rotate(['v1','v2' if new else 'v1'],allowed)
    rows=[['第一次','旧引用 v1 失效'],['检查新版本','发现 v2' if new else '仍然是 v1'],
          ['重载',f"{result['reloads']} 次"]]
    return summary('ok' if result['reloads'] else 'stop',result['state'],rows,
                   '仅获准进程可重载，且只尝试不同的新引用。演练使用版本标签，没有保存或读取任何凭据。')


def gradual(second):
    plan=rollout([Batch(1),second,Batch(0),Batch(0)])
    rows=[]
    share=10
    for batch,result in zip([Batch(1),second,Batch(0),Batch(0)],plan['history']):
        detail=f"{result['errors_pct']:g}% 错误 · {batch.latency_ms} 毫秒 · "+('有费用' if batch.unit_cost else '零费用')
        rows.append([f'主路 {share}%',detail])
        share=result['share_pct']
    return summary('stop' if plan['alerts'] else 'ok',('回滚至' if plan['alerts'] else '已验证')+
                   f" {plan['verified_share_pct']}%",rows,
                   '每批 20 条，错误率最多 5%，延迟最多 300 毫秒，单次费用为零。一项超限即回滚至上一批验证过的比例。')

def scenarios(prompt,fn,*options):
    """Render all permitted settings once for both the online and file viewers."""
    def dimension(title,items,selected=0):
        return {'name':title,'options':[label for label,_ in items],'selected':selected}
    controls=[dimension(*spec) for spec in options]
    cases={}
    for numbers in product(*(range(len(v['options'])) for v in controls)):
        values=[arg[1][i][1] for i,arg in zip(numbers,options,strict=True)]
        cases['-'.join(str(i) for i in numbers)]=fn(*values)
    return {'prompt':prompt,'controls':controls,'cases':cases}


def playground():
    exercises={}
    def add(key,prompt,fn,*options):
        exercises[key]=scenarios(prompt,fn,*options)
    def numbers(name,values,selected,suffix):
        return (name,[(str(n)+suffix,n) for n in values],values.index(selected))

    attempts=numbers('最多请求次数',[1,2,3,4,5],3,' 次')
    intervals=[3,5,6,7,8,9,12]
    add('R01','前两次返回 429，分别要求等待 2 秒、4 秒。第三次才能收到完整回复。',
        lambda n,w:timed('R01',n,w),attempts,numbers('截止时间',intervals,9,' 秒'))
    add('R02','连续三次 503 后恢复。每次退避翻倍，再加入固定的 0.2 秒扰动。',
        lambda n,w:timed('R02',n,w),numbers('最多请求次数',[1,2,3,4,5],4,' 次'),
        numbers('截止时间',intervals,5,' 秒'))
    add('R03','失败后的下一条样本为成功。当前错误是否允许原样重试？',
        persistent,numbers('第一次响应',[400,401,402,403,404,422],401,''))
    add('R04','每次上游请求都返回 503。观察两层重试能否被同一个上限约束。',
        shared,('客户端 × 网关',[('2 × 2',(2,2)),('3 × 2',(3,2)),('3 × 3',(3,3))],1),
        numbers('共同尝试上限',[1,2,3,4,6,9],3,' 次'))
    add('R05','作业已提交，客户端没收到结果。重启后只保留原作业号。',lookup,
        ('服务端查询结果',[('已完成',['完成']),('先处理后完成',['处理中','完成']),
                   ('两次都在处理',['处理中','处理中']),('状态未知',['未知'])],1))
    add('R06','原回答在第二个字符后中断。新一轮会重复开头，且可能单独计费。',stream,
        ('用户选择',[('保留片段，停止',False),('确认重新生成',True)]))
    for key,prompt,variants in [
        ('R07','免费路径返回限流。检查候选 B 是否会产生任何费用。',[
            ('模型免费，附加费未知',{'price':0}),('模型免费，有附加费',{'price':0,'fee':.01}),
            ('模型收费，零附加费',{'price':.01,'fee':0}),('模型和附加费均为零',{'price':0,'fee':0})]),
        ('R08','主路径不可用，业务要求仍然生效。',[
            ('跨区域',{'region':2,'training':False,'retention_days':0}),
            ('可能用于训练',{'region':1,'training':True,'retention_days':0}),
            ('留存期限未知',{'region':1,'training':False}),
            ('原区域、禁训练、零留存',{'region':1,'training':False,'retention_days':0})]),
        ('R09','当前任务必须使用工具，并通过严格结构校验。',[
            ('只支持文本',{}),('仅支持工具',{'tools':True}),('工具和严格结构均支持',{'tools':True,'strict':True})])]:
        add(key,prompt,lambda pair:diversion(key,*pair),('备用模型',[(a,(a,b)) for a,b in variants]))
    add('R10','主路径连续三次故障。经过 30 秒冷却后，多路请求同时到达。',circuit,
        ('探测结果',[('失败',False),('成功',True)]))
    add('R11','旧引用失效后，测试进程能否按权限恢复？',reference_update,
        ('进程权限',[('不允许重载',False),('允许重载',True)],1),
        ('可见版本',[('只有旧版本',False),('已发布新版本',True)],1))
    add('R12','从 10% 流量开始，依次恢复到 25%、50% 和全部流量。改变第二批的结果。',gradual,
        ('第二批表现',[('错误率 10%',Batch(2)),('响应 301 毫秒',Batch(0,latency_ms=301)),
                   ('产生费用',Batch(0,unit_cost=.01)),('全部达标',Batch(0))]))
    return exercises

