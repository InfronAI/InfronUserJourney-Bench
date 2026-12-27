"""Execute the 13 FAQ cases whose scope is explicitly an offline policy replay."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Barrier

from .acceptance import evaluate, verdict
from .model_drills import sample_log
from .protocol import require
from .recovery import Batch, Breaker, drills, fallback, nested, resume_job, retry, rollout, rotate

KEYS = frozenset(['T04']+[f'R{i:02d}' for i in range(1,13)])


def extra_checks(key, trace):
    """Include the negative control and the second run after recovery in each case."""
    if key=='R01':
        def replay(deadline):
            return retry([(429,2),(429,4),(200,None),(503,None)],limit=4,deadline=deadline)
        cases=[replay(t) for t in (1.999,2,2.001,6,6.001,30)]
        ok=[len(r['at_seconds']) for r in cases]==[1,1,2,2,3,3]
        return cases,ok and cases[-1]['delivered']==1,[
            '按 2 秒和 4 秒等待，在第 0、2、6 秒各发起一次。',
            '第 3 次成功，交付 1 次。总时限恰好为 6 秒时不再发起第 3 次。',
            '把时限延长至 30 秒，成功后的第 4 个故障哨兵没有收到请求。']
    if key=='R02':
        cases=[retry([(503,None)]*8,limit=8,deadline=t,jitter=.2) for t in (3.4,3.401,5,7.6,7.601)]
        return cases,[len(r['at_seconds']) for r in cases]==[2,3,3,3,4],[
            '固定抖动 0.2 秒，依次在 0、1.2、3.4 秒发起。每次只计算一个后继时间。',
            '下次为 7.6 秒，超过 5 秒上限。期限恰好为 7.6 秒时也会停止。',
            '保留最后的 503。停止自动重试，交给人工核查服务后再启动新任务。']
    if key=='R03':
        fresh=retry([(200,None)],limit=1,deadline=5)
        return fresh,fresh['delivered']==1 and all(x['last_status']==y for x,y in zip(trace,[400,401,403])),[
            '400、401、403 各尝试 1 次，后面的成功哨兵均未触发。',
            '三条失败路线均停止，没有切换身份或服务商。',
            '400 改参数，401 检查配置版本，403 核对权限。修正后的新任务交付 1 次。']
    if key=='R04':
        both=nested(3,2,6)
        single=nested(3,1,3)
        return [both,single],len(both['attempts'])==6 and len(single['attempts'])==3,[
            '应用尝试 3 次，每次网关最多尝试 2 次，独立计数时共 6 次。',
            '共享上限后第一轮 2 次、第二轮 1 次。关闭网关层重试的对照也为 3 次。',
            '次数耗尽后停止，返回一个上游不可用的结论，未交付内容。']
    if key=='R05':
        unknown=resume_job(['未知','完成'])
        restored=json.loads(json.dumps(trace))
        return [unknown,restored],unknown['delivered']==0 and unknown['submits']==1 and restored==trace,[
            '以操作编号查询已受理的原任务，确认丢失后仍只提交一次。',
            '原任务的两次查询依次为处理中、完成。未知状态的对照转人工，不重复提交。',
            '重新读取保存结果，仍为 1 份交付、1 笔结算。']
    if key=='R06':
        resume=[(0,'甲'),(1,'乙'),(1,'乙'),(2,'丙')]
        visible=''.join(dict(resume).values())
        return resume,trace['confirm']['display']==visible and len(trace['cancel']['attempts'])==1,[
            '无续传标识且未确认时，停在甲乙。有标识时按位置去重后为甲乙丙。',
            '第一段甲乙保留未结束标记。确认后才启动第二段。',
            '最终显示甲乙丙一次，旧片段没有再拼接。两次生成的费用记录各 1 条。']
    if key=='R07':
        controls=[fallback([('丁',c)],budget=0) for c in ({'price':0,'fee':.01},{'price':0},{'price':0,'fee':0})]
        return controls,[c['calls'] for c in controls]==[[],[],['丁']],[
            '主模型收到一次 429 后即停止。',
            '收费、附加费非零和价格不明的候选都没有收到请求。',
            '无免费线路时停止并转人工。恢复价格和附加费均为零的候选后命中一次。']
    if key=='R08':
        policy={'training':False,'region':1,'retention_days':0}
        controls=[fallback([('丁',{a:v for a,v in policy.items() if a!=k})],required=policy) for k in policy]
        return controls,all(not r['calls'] for r in controls),[
            '区域不符和允许训练的候选均被拒绝。分别移除地区、训练、留存证据也都拒绝。',
            '仅丁满足全部 3 项模拟规则，得到 1 次请求。',
            '移除丁后终止选路，无请求发出。这次演练不涉及真实合同或节点资质。']
    if key=='R09':
        none=fallback([('乙',{}),('丙',{'tools':True})],required={'tools':True,'strict':True})
        return none,not none['calls'] and trace['response']=={'tool':'read_summary','args':{'item':7}},[
            '乙只支持聊天，丙缺少严格结构支持，两者均未调用。',
            '只将请求交给同时满足要求的丁。工具名称和整数参数 7 原样保留。',
            '输出通过工具白名单和参数校验。移除丁后停止交付。']
    if key=='R10':
        gate=Breaker()
        for t in (0,1,2):
            gate.finish(t,False)
        barrier=Barrier(8)
        def probe(_):
            barrier.wait(5)
            return gate.admit(32)
        early=gate.admit(31.999)
        with ThreadPoolExecutor(8) as pool:
            attempts=list(pool.map(probe,range(8)))
        gate.finish(32,False)
        after=[gate.admit(t) for t in (61.999,62)]
        return dict(probes=sum(attempts),after=after),not early and sum(attempts)==1 and after==[False,True],[
            '第 2 秒触发熔断。第 31.999 秒仍拒绝主路径。',
            '第 32 秒同时释放 8 个线程，只有 1 个探测获准。',
            '探测成功后恢复。失败分支在第 61.999 秒仍拒绝，第 62 秒重新允许一次探测。']
    if key=='R11':
        same=rotate(['v1']*3,True)
        return same,same['reloads']==0 and same['state']=='暂停',[
            '相同版本连续出现 3 次，没有重复装载。',
            '获准实例仅装载一次新版本，未获准实例保持暂停。',
            '获准实例最后只使用新版本。记录仅含模拟版本号、切换次数和状态。']
    if key=='R12':
        rerun=rollout([Batch(1),Batch(2),Batch(2)])
        controls=[rollout([Batch(0,latency_ms=301)]),rollout([Batch(0,unit_cost=.01)])]
        return [rerun,*controls],rerun==trace and all(r['alerts']==1 for r in controls),[
            '20 条中错 1 条，错误率为 5%，主路径比例从 10% 升至 25%。',
            '下批 20 条中错 2 条，错误率为 10%，回到稳定比例 10%。',
            '同批回滚通知仅 1 次。复跑后仍为 10%，另测超时和超费均触发回滚。']
    stats=trace['failuresPlusEvery10']
    index={n:n in stats['failures'] for _ in range(2) for n in [*range(10,101,10),*stats['failures']]}
    return sorted(index),len(index)==13 and sum(index.values())==3,[
        '分母 100 条，每 10 条采 1 条时只留 10 条。失败必留后为 13 条。',
        '失败编号 7、23、91 都已发生，固定间隔漏掉 3 条，失败必留后 3 条都能反查。',
        f"本地索引重复写入仍为 13 条，增加 {stats['bytes']-trace['every10']['bytes']} 字节。该策略只验证应用端采样。"]


def replay_plans(questions, keys=KEYS):
    rows={r['id']:r for r in drills()}
    sample=sample_log()
    rows['T04']={'observed':sample['evidence'],'checks':sample['checks']}
    results={}
    for key in sorted(keys):
        q=questions[key]
        require(key in KEYS and q['boundary'].startswith('只在本地回放'), '本题不适用本地策略回放')
        base=rows[key]
        control,ok,labels=extra_checks(key,base['observed'])
        require(all(base['checks']) and ok,'策略结果已变化，请根据本次轨迹复核 '+key)
        tests=evaluate(q['criteria'],[(True,label,'本地策略执行轨迹') for label in labels])
        results[key]=dict(id=key,question=q['question'],status=verdict(tests),assertions=tests,
            observed=base['observed'],control=control,reviewedAt=datetime.now(timezone.utc).isoformat())
    return results
