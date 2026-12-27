"""Offline fault-injection examples for the catalog. No network, clock waits or credentials."""
from dataclasses import dataclass
from math import isfinite
from threading import Lock


def nonnegative(value):
    return type(value) in (int,float) and (type(value) is int or isfinite(value)) and value>=0


def retry(events, *, limit, deadline, jitter=0.0):
    """Use a virtual clock for idempotent samples. Only a confirmed complete answer uses 200."""
    if type(limit) is not int or limit<1 or not nonnegative(deadline) or deadline==0 or not nonnegative(jitter):
        raise ValueError('invalid policy')
    times=[]
    now=0.0
    decision='没有更多样本'
    last=None
    for code,after in events:
        if type(code) is not int or not 100<=code<=599:
            raise ValueError('invalid status')
        times.append(now)
        last=code
        if code==200:
            decision='已交付'
            break
        if code not in (429,502,503,504):
            decision={202:'查询作业状态',204:'检查缺失的正文',400:'修正参数',401:'检查凭据版本',
                      402:'核对额度',403:'核对权限',404:'核对路径和模型',422:'修正字段类型'}.get(code,'人工检查')
            break
        if len(times)>=limit:
            decision='次数用尽，转人工'
            break
        if after is not None and not nonnegative(after):
            decision='等待值无效，转人工'
            break
        gap=after if after is not None else 2**min(len(times)-1,20)+jitter
        if gap>=deadline-now:
            decision='超出时限，转人工'
            break
        now=round(now+gap,6)
        if now>=deadline:
            decision='超出时限，转人工'
            break
    return {'at_seconds':times,'last_status':last,'decision':decision,'delivered':int(decision=='已交付')}


def nested(app,gateway,remaining):
    if not all(type(n) is int and n>=0 for n in (app,gateway,remaining)) or not app or not gateway:
        raise ValueError('invalid attempt counts')
    calls=[]
    for i in range(1,app+1):
        for j in range(1,gateway+1):
            if remaining==0:
                break
            remaining-=1
            calls.append({'client':i,'gateway':j,'status':503})
        if remaining==0:
            break
    return {'unbounded_product':app*gateway,'attempts':calls,'final':'上游不可用'}


def resume_job(states):
    # The local service commits before the simulated connection drops.
    service={}
    submitted=lookups=0
    saved={'operation':'demo-job'}
    try:
        submitted+=1
        service[saved['operation']]={'states':iter(states),'billed':1}
        raise TimeoutError()
    except TimeoutError:
        # The replacement client has only the operation handle.
        restarted=dict(saved)
    delivered=0
    history=[]
    for state in service[restarted['operation']]['states']:
        lookups+=1
        history.append(state)
        if state=='完成':
            delivered+=1
            break
        if state!='处理中' or lookups>=2:
            break
    return {'submits':submitted,'lookups':lookups,'timeline':history,'delivered':delivered,
            'billed':sum(v['billed'] for v in service.values()),'outcome':'已找回' if delivered else '转人工'}


def restart_stream(parts,new_parts,confirmed):
    old=''.join(parts)
    attempts=[{'partial':True,'text':old}]
    if confirmed:
        attempts.append({'partial':False,'text':''.join(new_parts)})
    return {'attempts':attempts,'display':attempts[-1]['text'],'cost_records':len(attempts)}


def fallback(options, *, budget=None, required=None):
    if budget is not None and not nonnegative(budget):
        raise ValueError('invalid cost limit')
    rejected=[]
    for name,attributes in options:
        if budget is not None:
            price=attributes.get('price')
            fee=attributes.get('fee')
            if not all(nonnegative(n) for n in (price,fee)):
                rejected.append([name,'报价不明'])
                continue
            if price+fee>budget:
                rejected.append([name,'费用超限'])
                continue
        missing=[key for key,value in (required or {}).items()
                 if key not in attributes or type(attributes[key]) is not type(value) or attributes[key]!=value]
        if missing:
            rejected.append([name,','.join(missing)])
            continue
        return {'rejected':rejected,'calls':[name],'state':'已切换'}
    return {'rejected':rejected,'calls':[],'state':'停止并转人工'}


class Breaker:
    def __init__(self,threshold=3,cooldown=30):
        if type(threshold) is not int or threshold<1 or not nonnegative(cooldown) or cooldown==0:
            raise ValueError('invalid breaker policy')
        self.threshold=threshold
        self.cooldown=cooldown
        self.failures=0
        self.until=None
        self.probing=False
        self.lock=Lock()

    def admit(self,now):
        with self.lock:
            if self.until is None:
                return True
            if now<self.until or self.probing:
                return False
            self.probing=True
            return True

    def finish(self,now,success):
        with self.lock:
            if success:
                self.failures=0
                self.until=None
            else:
                self.failures+=1
                if self.failures>=self.threshold:
                    self.until=now+self.cooldown
            self.probing=False


def breaker_sequence(probe_ok):
    gate=Breaker()
    for t in (0,1,2):
        if gate.admit(t):
            gate.finish(t,False)
    blocked=[gate.admit(t) for t in (3,31)]
    decisions=[gate.admit(32) for _ in range(8)]
    if any(decisions):
        gate.finish(32,probe_ok)
    return {'cooldown_admissions':sum(blocked),'probes':sum(decisions),'next_admitted':gate.admit(33),
            'blocked_until':gate.until}


def rotate(versions,permitted):
    tried=['v1']
    for version in versions:
        if permitted and version not in tried:
            tried.append(version)
            break
    return {'references':tried,'reloads':len(tried)-1,'state':'恢复' if len(tried)>1 else '暂停'}


@dataclass(frozen=True)
class Batch:
    failures:int
    count:int=20
    latency_ms:int=180
    unit_cost:float=0.0


def rollout(batches):
    # Local policy for the exercise only. The fractions are traffic shares, not error rates.
    stages=[0,10,25,50,100]
    idx=1
    stable=0
    notices=set()
    history=[]
    for batch in batches:
        if (type(batch.count) is not int or type(batch.failures) is not int
                or batch.count<=0 or batch.failures<0 or batch.failures>batch.count):
            raise ValueError('invalid batch')
        ok=(batch.failures*100<=5*batch.count and 0<=batch.latency_ms<=300 and batch.unit_cost==0)
        if ok:
            stable=idx
            idx=min(idx+1,len(stages)-1)
        else:
            idx=stable
            notices.add('rollback')
        history.append({'errors_pct':round(100*batch.failures/batch.count,2),
                        'share_pct':stages[idx],'rollback':not ok})
        if not ok:
            break
    return {'history':history,'alerts':len(notices),'verified_share_pct':stages[stable]}


def drills():
    """Check the simulated outputs against separately stated acceptance conditions."""
    rows=[]
    def add(k,note,result,checks):
        rows.append({'id':k,'note':note,'observed':result,'checks':list(checks),'passed':all(checks)})
    r=retry([(429,2),(429,4),(200,None),(503,None)],limit=3,deadline=9)
    add('R01','两次等待后在第 6 秒交付。后续故障哨兵不应执行。',r,
        (r['at_seconds']==[0,2,6],r['delivered']==1,r['last_status']==200))
    r=retry([(503,None)]*6,limit=6,deadline=5,jitter=.2)
    add('R02','第 3.4 秒后再次退避将超过 5 秒，保留最后一次 503。',r,
        (r['at_seconds']==[0,1.2,3.4],r['decision']=='超出时限，转人工',r['last_status']==503))
    r=[retry([(c,None),(200,None)],limit=2,deadline=5) for c in (400,401,403)]
    add('R03','参数、凭据和权限分别给出下一步。每组后面都设置了成功哨兵。',r,
        (all(len(v['at_seconds'])==1 for v in r),not any(v['delivered'] for v in r),
         [v['decision'] for v in r]==['修正参数','检查凭据版本','核对权限']))
    r=nested(3,2,3)
    add('R04','由两层共用的次数上限约束上游尝试。',r,
        (r['unbounded_product']==6,len(r['attempts'])==3,r['final']=='上游不可用'))
    r=resume_job(['处理中','完成','完成'])
    add('R05','客户端重启后只查询原作业，找回并交付一次。',r,
        (r['outcome']=='已找回',r['submits']==1 and r['lookups']==2,r['billed']==r['delivered']==1))
    r={name:restart_stream(['甲','乙'],['甲','乙','丙'],confirm) for name,confirm in [('cancel',False),('confirm',True)]}
    add('R06','断线后对比取消与确认重新生成。原片段单独标记。',r,
        (r['cancel']['cost_records']==1,r['confirm']['attempts'][0]['partial'],
         r['confirm']['display']=='甲乙丙' and r['confirm']['cost_records']==2))
    r=retry([(429,None)],deadline=9,limit=1)
    r['fallback']=fallback([('乙',{'price':.01,'fee':0}),('丙',{})],budget=0)
    add('R07','零预算下同时拒绝明确收费与缺少报价的候选。',r,
        (len(r['at_seconds'])==1,r['fallback']['rejected']==[['乙','费用超限'],['丙','报价不明']],
         not r['fallback']['calls'] and r['fallback']['state']=='停止并转人工'))
    need={'region':1,'training':False,'retention_days':0}
    choices=[('乙',dict(need,region=2)),('丙',dict(need,training=True)),('丁',dict(need))]
    r={'normal':fallback(choices,required=need),'empty':fallback(choices[:-1],required=need)}
    add('R08','逐个检查区域、训练和留存证明，再移除唯一合格候选复测。',r,
        (len(r['normal']['rejected'])==2,r['normal']['calls']==['丁'],r['empty']['state']=='停止并转人工'))
    need={'tools':True,'strict':True}
    r=fallback([('乙',{}),('丙',{'tools':True}),('丁',dict(need))],required=need)
    allowed={'read_summary'}
    payload={'tool':'read_summary','args':{'item':7}}
    echo={'丁':lambda p:dict(p)}[r['calls'][0]](payload) if r['calls'] else {}
    r['response']=echo
    add('R09','同一份工具参数交给同时支持工具和严格结构的候选。',r,
        ([x[0] for x in r['rejected']]==['乙','丙'],r['calls']==['丁'] and echo==payload,
         echo.get('tool') in allowed and type(echo.get('args',{}).get('item')) is int))
    r={'success':breaker_sequence(True),'failure':breaker_sequence(False)}
    add('R10','第 32 秒模拟八个并发准入，分别检查成功恢复与失败重开冷却期。',r,
        (not any(x['cooldown_admissions'] for x in r.values()),all(x['probes']==1 for x in r.values()),
         r['success']['next_admitted'] and not r['failure']['next_admitted'] and r['failure']['blocked_until']==62))
    r={name:rotate(['v1','v1','v2','v2'],ok) for name,ok in [('authorized',True),('denied',False)]}
    add('R11','用版本编号模拟两类进程，只允许获准进程重载新引用。',r,
        (r['authorized']['references']==['v1','v2'],r['authorized']['reloads']==1,
         r['denied']['reloads']==0 and r['denied']['state']=='暂停'))
    r=rollout([Batch(1),Batch(2)])
    add('R12','演练取主路径流量 10% 起步，升至 25% 后回滚。每批 20 条，另设 300 毫秒和零费用上限。',r,
        (r['history'][0]==dict(errors_pct=5,share_pct=25,rollback=False),
         r['history'][1]==dict(errors_pct=10,share_pct=10,rollback=True),
         r['alerts']==1 and r['verified_share_pct']==10))
    return rows

