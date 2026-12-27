"""Portable role-task protocol. The product-specific operator and the score are separate."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re

from .dataset import ensure, index, evaluate, validate_spec


def _execution_label(value):
    ensure(isinstance(value,str) and 0<len(value.strip())<=80 and '\n' not in value,'执行标识必须是非空短文本')
    return value.strip()

ATTEMPT = 'ux-attempt-1'
STATUS = ('done','detour','partial','failed','blocked')


def fingerprint(value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def prepare(spec,task_id):
    validate_spec(spec)
    task=index(spec['tasks'])[task_id]
    scenario=next(s for s in spec['scenarios'] if task_id in s['tasks'])
    return {
        'format':ATTEMPT, 'revision':spec['revision'], 'spec_sha256':fingerprint(spec),
        'task':task_id, 'scenario':scenario['id'], 'role':task['role'],
        'id':'', 'operator':'', 'product':spec['product'],
        'agent':'', 'agent_version':None, 'model':'', 'model_version':None, 'version_source':'',
        'session_id':'', 'comparison_exclusion':'',
        'started':'', 'duration_ms':None, 'environment':'',
        'steps':[], 'attachments':[], 'blocked_reason':'', 'detour_reason':'',
        'judgments':[{'criterion':i,'met':None,'step':None} for i in range(1,len(task['criteria'])+1)],
        'note':''
    }


def check_file(root, item):
    rel=Path(item['file'])
    path=root/rel
    ensure(not rel.is_absolute() and '..' not in rel.parts and not path.is_symlink()
           and path.is_file() and path.resolve()==path.absolute()
           and path.resolve().is_relative_to(root), '附件路径无效')
    ensure(path.suffix.lower() in ('.jpg','.png','.webp','.mp4','.webm','.json','.txt'), '未知附件格式')
    ensure(0 < path.stat().st_size < 512*1024*1024,'附件为空或过大')
    with path.open('rb') as f:
        h=sha256()
        for block in iter(lambda:f.read(1024*1024),b''):
            h.update(block)
    ensure(h.hexdigest()==item['sha256'],'附件摘要不一致')
    return path


def score(spec, run, directory):
    """Score signed-off, evidence-referenced judgments. Never infer a judgment from a URL."""
    validate_spec(spec)
    ref=prepare(spec,run['task'])
    for key in ('format','revision','spec_sha256','scenario','role'):
        ensure(run.get(key)==ref[key], '运行与基准不匹配 '+key)
    task=index(spec['tasks'])[run['task']]
    ensure(re.fullmatch('[A-Za-z0-9_-]{1,64}',run['id']), '运行编号无效')
    ensure(run['operator'] in ('ai','human','script'), '必须标注操作者类型')
    ensure(run['product']==spec['product'],'运行产品不匹配')
    identity={'product':run['product'],'operator':run['operator']}
    if run['operator']=='ai':
        for k in ('agent','model','version_source'):
            identity[k]=_execution_label(run[k])
        for k in ('agent_version','model_version'):
            identity[k]=None if run[k] is None else _execution_label(run[k])
    ensure(datetime.fromisoformat(run['started']).utcoffset() is not None, '开始时间必须含时区')
    ensure(isinstance(run['environment'],str) and run['environment'].strip(), '缺少环境说明')
    ensure(type(run['duration_ms']) is int and 0<=run['duration_ms']<=86400000, '时长错误')
    attachments=index(run['attachments'])
    root=Path(directory).resolve()
    for obj in attachments.values():
        check_file(root,obj)
    blocked=bool(run['blocked_reason'].strip())
    detour=bool(run['detour_reason'].strip())
    ensure(not (blocked and detour),'受阻与绕路完成不能同时标记')
    steps=run['steps']
    ensure(steps or blocked,'没有有效步骤时须说明阻塞原因')
    last=-1
    for i,s in enumerate(steps,1):
        ensure(type(s['seq']) is int and s['seq']==i and type(s['ms']) is int
               and last<=s['ms']<=run['duration_ms'], '时间线不连续')
        ensure(all(isinstance(s[k],str) and s[k].strip() for k in ['action','expect','observed']), '缺少动作、预期或观察')
        ensure(s['evidence'] in attachments,'缺少步骤证据')
        last=s['ms']
    answers=[]
    ensure(len(task['criteria'])==len(run['judgments']), '条件数不一致')
    for i,r in enumerate(run['judgments'],1):
        ensure(type(r['criterion']) is int and r['criterion']==i,'条件顺序错误')
        n=r['step']
        ensure((r['met'] is None and n is None) or
               (type(r['met']) is bool and type(n) is int and 1<=n<=len(steps)),'结论必须引用本次操作步骤')
        answers.append(r['met'])
    ensure(blocked or any(a is not None for a in answers), '请记录判断或阻塞原因')
    result=evaluate(answers,task.get('essential',[]),detour=detour,blocked=blocked)
    ensure(not detour or result=='detour','绕路必须完成全部目标')
    for k in ('session_id','comparison_exclusion'):
        ensure(isinstance(run.get(k,''),str), '比较字段应为文本')
    ensure(not run.get('session_id') or re.fullmatch(r'[A-Za-z0-9_-]{1,80}',run['session_id']), '实验批次标识无效')
    return {'id':run['id'],'task':task['id'],'role':task['role'],'scenario':run['scenario'],
            **identity,'outcome':result,'met':answers.count(True),
            'unknown':answers.count(None),'criteria':len(answers),'steps':len(steps),
            'duration_ms':run['duration_ms'],'sha256':fingerprint(run),
            'session_id':run.get('session_id',''),'environment':run['environment'],
            'comparison_exclusion':run.get('comparison_exclusion','').strip(),
            'blocked_reason':run['blocked_reason'].strip()}


def aggregate(rows):
    counts=Counter(r['outcome'] for r in rows)
    valid=len(rows)-counts['blocked']
    done=counts['done']+counts['detour']
    return {'runs':len(rows),'scorable':valid,'complete':done,
            'completion_rate':round(done/valid,6) if valid else None,
            'status':{s:counts[s] for s in STATUS}}


def evaluate_batch(spec, paths):
    rows={}
    for path in paths:
        path=Path(path)
        obj=json.loads(path.read_text(encoding='utf-8'))
        batch=obj.get('format')=='ux-attempts-1'
        if batch:
            ensure(obj.get('spec_sha256')==fingerprint(spec),'运行集的题面摘要不匹配')
        attempts=obj['attempts'] if batch else [obj]
        ensure(type(attempts) is list and attempts, '缺少运行记录')
        for record in attempts:
            info=score(spec,record,path.parent)
            ensure(info['id'] not in rows,'运行编号重复')
            rows[info['id']]=info
    data=list(rows.values())
    # A declared agent/model change creates a new group, even for one website.
    fields=('product','operator','agent','agent_version','model','model_version')
    groups={}
    for r in data:
        key=tuple(r.get(k) for k in fields)
        groups.setdefault(key,[]).append(r)
    cohorts=[{**dict(zip(fields,key)),**aggregate(items)} for key,items in groups.items()]
    return {'spec_sha256':fingerprint(spec),'cohorts':cohorts,'runs':data}
