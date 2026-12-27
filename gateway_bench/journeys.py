"""Execution plans and linked observations. Never rescore a recording against a later plan."""
from decimal import Decimal
from .flows import PATHS, task_flow
import json
import re

from . import ROOT
from .protocol import require, content, SECRETS, unique, load

METHODS = {'B':'边界值分析','E':'等价类划分','D':'决策表测试','S':'状态转换测试'}
AREAS = {'keys':'API 密钥','settings':'项目设置','members':'成员与权限','models':'模型目录',
         'logs':'请求日志','usage':'用量分析','limits':'限额与容量','routing':'路由策略',
         'billing':'账单与结算','budgets':'预算','jobs':'作业与产物'}
BOUNDARIES = {
    'public':'公开操作计数只覆盖起点。使用已授权的请求与账号继续后台核验，缺少实证的步骤单列。',
    'change':'仅在隔离空间操作。未获准保存时取消草稿并刷新，只保留明确要求保留的设置。',
    'call':'按批准的次数和预算发送合成请求，每次单独追踪，失败不自动补发。',
    'pair':'只使用隔离项目和获准的测试身份。无权限时停止，未观察到的权限保持未知。',
    'replay':'先复核脱敏样本，再查对应后台记录。获准实调时另列现场证据，故障注入仅限隔离环境。',
    'isolated':'只用隔离副本和合成数据。故障由本地回放，真实调用仅采用已获准的范围。'
}
LOCAL='只在本地回放。后台步骤用对应日志或策略快照核对，不影响线上流量，不计为平台实测。'


def plans(suite,extra,source=None):
    source=json.loads(load(ROOT/'journeys.json')) if source is None else source
    require(not SECRETS.search(content(source)), '流程材料含敏感信息')
    scenes=unique(suite['scenes']+extra['scenes'])
    tasks=unique(suite['tasks']+extra['tasks'])
    context,cases=source['context'],source['cases']
    require(set(context)==set(scenes) and set(cases)==set(tasks),'流程与场景或任务不匹配')
    for collection,fields in [(context,'story setup proof'),(cases,'method area normal variant check retest target')]:
        for key,row in collection.items():
            require(set(row)==set(fields.split()) and all(isinstance(v,str) and v.strip() for v in row.values()),
                    '流程缺少必要字段 '+key)
    for k in ('normal','variant','check','retest'):
        require(len({v[k] for v in cases.values()})==len(tasks),'流程重复 '+k)
    require(set(PATHS)==set(scenes),'场景后台路径缺失或冗余')
    branches=json.loads(load(ROOT/'feature_paths.json'))
    require(set(branches)<=set(tasks) and all(len(v)==2 and all(v) for v in branches.values()),'扩展功能路径无效')
    out={}
    for key,t in tasks.items():
        s=context[t['scene']]
        c=cases[key]
        require(c['method'] in METHODS and c['area'] in AREAS and re.search(r'[0-9]',c['target']),
                '缺少测试方法、后台范围或量化目标 '+key)
        local=key.startswith('R') or key=='T04'
        mode='本地演练' if local else {'replay':'回执复核','public':'前台与后台联测',
            'isolated':'隔离环境','pair':'双账号核对','change':'配置核对','call':'授权调用'}[t['access']]
        steps=[('准备样本',s['setup']),('执行任务',c['normal']),('对照测试',c['variant']),
               ('后台核验',c['check']),('恢复复测',c['retest']),('量化验收',c['target']),('留存证据',s['proof'])]
        flow=task_flow(t,c,s)
        sequence=flow.pop('sequence')
        if key in branches:
            title,action=branches[key]
            flow['branch']=dict(title=title,action=action)
        require(len(sequence)==7 and sum(map(len,sequence))==17 and all(all(group) for group in sequence),'流程动作不全')
        out[key]=dict(**flow,story=s['story'],technique=METHODS[c['method']],area=AREAS[c['area']],
                      mode=mode,boundary=LOCAL if local else BOUNDARIES[t['access']],
                      steps=[dict(name=name,action=action,actions=actions)
                             for (name,action),actions in zip(steps,sequence,strict=True)])
    return out


def participant_brief(plan):
    # Preserve the unassisted task. No moderator procedure, thresholds or prior outcomes.
    return dict(context=plan['story'],control=plan['boundary'],deliverable=plan['steps'][-1]['action'])


def link_observations(live,study,runs,designs):
    """Keep request, account and video provenance distinct from the proposed seven steps."""
    require(live['catalogSha256']==study['catalogSha256'],'接口与核验样本的任务定义不一致')
    rows=unique(live['rows'])
    scope={t['taskId']:t for t in live['relatedTasks']}
    require(set(scope)<=designs.keys() and len(scope)==len(live['relatedTasks']),'实测任务不匹配')
    receipts={}
    for k,r in rows.items():
        require(r['billing']['matched'] and Decimal(r['billing']['meteredUsd'])==Decimal(r['costUsd'])
                and r['tasks'] and set(r['tasks'])<=scope.keys(),'接口证据与任务或账单不匹配 '+k)
        if r['http']==200:
            require(r.get('checks') and r['pass']==all(r['checks'].values()),'内容验收结果不一致 '+k)
        expected=('通过' if r['pass'] else '判据未满足') if r['http']==200 else '请求错误'
        require(r['status']==expected,'请求状态与业务判定不一致 '+k)
        receipts[k]={f:r[f] for f in ('id','model','route','at','http','status','costUsd','elapsedMs',
            'label','providerSeen','streaming','outputLimit',
            'checks','finish','textLength','answer','total_tokens','reasoning_tokens','cached_tokens',
            'firstEventMs','textMs','videoEvidence') if f in r}
        receipts[k]['billing']=dict(input=r['billing']['input'],output=r['billing']['output'],
            meteredUsd=r['billing']['meteredUsd'],checkedAt=r['billing']['checkedAt'])
        if 'review' in r:
            receipts[k]['observation']=r['review']['observation']
            receipts[k]['next']=r['review']['next']
    by_task={}
    for k,t in scope.items():
        calls=[r for r in rows.values() if k in r['tasks']]
        require(t['calls']==[x['id'] for x in calls] and calls,'请求关联缺失或重复 '+k)
        by_task[k]=dict(scope=t['scope'],ids=t['calls'],httpOK=sum(r['http']==200 for r in calls),
            passed=sum(r['status']=='通过' for r in calls),matched=len(calls),
            costUsd=format(sum(Decimal(x['costUsd']) for x in calls),'.6f'))
    controls={}
    for item in study['rows']:
        k=item['id']
        if item['type']!='隔离团队' or runs.get(k,{}).get('infron',{}).get('measurements'):
            continue
        require(k in designs,'未知的控制台证据')
        controls[k]={field:item[field] for field in ('method','at','evidence','scope')}
    return dict(subject=live['subjectId'],receipts=receipts,byTask=by_task,controls=controls)

