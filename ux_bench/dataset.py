"""Product adapter and portable benchmark checks. No production requests here."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from . import ROOT, VERSION


def ensure(ok, why):
    if not ok:
        raise ValueError(why)


def index(records):
    table = {}
    for row in records:
        key = row.get('id')
        ensure(isinstance(key, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,48}', key)
               and key not in table, '标识不合法或重复')
        table[key] = row
    return table


def validate_spec(spec):
    """Each task has one primary scenario, a role, and independently observable criteria."""
    ensure(spec['format'] == VERSION, '未知规格')
    for key in ['product', 'revision', 'protocol']:
        ensure(isinstance(spec[key], str) and spec[key].strip(), '缺少项目说明')
    u = urlsplit(spec['origin'])
    ensure(u.scheme in ('https', 'http') and u.netloc and not u.username and not u.password
           and not u.query and not u.fragment and u.path in ('','/'), '无效产品地址')
    scenarios, people, tasks = (index(spec[k]) for k in ('scenarios', 'roles', 'tasks'))
    ensure(scenarios and people and tasks, '缺少场景、角色或任务')
    memberships = []
    for s in scenarios.values():
        ensure(s['name'] and s['story'] and s['tasks'], '场景缺少任务或说明')
        memberships.extend(s['tasks'])
    ensure(Counter(memberships) == Counter(tasks.keys()), '每个任务必须对应一个主场景')
    for p in people.values():
        ensure(all(p[k].strip() for k in ('actor','name','context','skill','boundary')), '角色或操作边界不完整')
    for t in tasks.values():
        ensure(t['role'] in people and t['phase'] in spec['phases'], '未知角色或访问阶段')
        ensure(t['title'].strip() and t['goal'].strip() and t['via'].strip(), '任务缺少入口或目标')
        ensure(t['path'].startswith('/') and not t['path'].startswith('//') and '\\' not in t['path']
               and not re.search(r'(?i)(?:token|secret|pass|key|code|email)=',t['path']), '非法入口')
        ensure(t['device'] in ('desktop','mobile'), '未知设备')
        ensure(t['criteria'] and all(isinstance(c,str) and c.strip() for c in t['criteria'])
               and len(set(t['criteria']))==len(t['criteria']), '验收条件为空或重复')
        ensure(all(type(i) is int and 0 < i <= len(t['criteria']) for i in t.get('essential', [])), '关键条件编号错误')
        seen = {t['id']}
        prior = t.get('prior')
        while prior:
            ensure(prior in tasks and prior not in seen and tasks[prior]['role']==t['role'], '回访引用缺失、跨角色或循环')
            seen.add(prior)
            prior = tasks[prior].get('prior')
    return spec


def evaluate(answers, essential=(), *, detour=False, blocked=False):
    """The denominator is declared. Never mark unknown evidence as a pass."""
    ensure(answers and all(x is None or type(x) is bool for x in answers), '条件应为真、假或待确认')
    ensure(all(type(i) is int and 1<=i<=len(answers) for i in essential), '关键条件编号错误')
    if blocked or all(x is None for x in answers):
        return 'blocked'
    if any(answers[i-1] is False for i in essential):
        return 'failed'
    if all(x is True for x in answers):
        return 'detour' if detour else 'done'
    if any(x is True for x in answers) or None in answers:
        return 'partial'
    return 'failed'


def validate_results(data):
    validate_spec(data)
    refs = set()
    for t in data['tasks']:
        steps=t['steps']
        ensure(steps and len(t['criteria'])==len(t['results']), '缺少任务结果')
        for s in steps:
            ensure(s['id'] not in refs and re.fullmatch(r'[a-f0-9]{64}',s['sha256']), '截图证据错误')
            refs.add(s['id'])
        ensure(all(type(n) is int and 1<=abs(n)<=len(steps) for n in t['results']), '验收步骤引用错误')
        status=evaluate([r>0 for r in t['results']],t.get('essential',[]),detour=t['outcome']=='detour')
        ensure(status==t['outcome'], '结果与验收条件不一致 '+t['id'])
    for issue in index(data['issues']).values():
        ensure(issue['evidence'] and set(issue['evidence'])<=refs, '问题引用了未知证据')
    return data


SPEC_KEYS = ('format','product','origin','revision','protocol','roles','scenarios','phases','tasks')
TASK_KEYS = ('id','title','phase','path','via','device','role','goal','criteria','prior','memory','essential')


def specification(data):
    """A blind copy. No previous outcomes, videos, notes, help text or references."""
    obj={k:data[k] for k in SPEC_KEYS}
    obj['tasks']=[{k:t[k] for k in TASK_KEYS if k in t} for t in data['tasks']]
    obj['scenarios']=[{k:s[k] for k in ('id','name','story','tasks')} for s in data['scenarios']]
    return validate_spec(obj)


def add_recordings(out, records, tasks):
    from live_scenarios.portal import available, save_file
    for t in tasks:
        sid=t['id']
        if not available(records,sid+'.json'):
            continue
        record=json.loads((records/(sid+'.json')).read_text())
        cap=record['capture']
        ensure(sid==record['id'] and record['kind']=='chromium-tab-screencast' and cap['streamed']>1,
               '录像与任务不一致')
        for ext,key in [('.mp4','sha256'),('.jpg','posterSha256')]:
            filename=sid+ext
            ensure(available(records,filename),'缺少已核准的录像文件')
            raw=(records/filename).read_bytes()
            ensure(sha256(raw).hexdigest()==record[key], '录像摘要不一致')
            if not available(out/'records',filename) or (out/'records'/filename).read_bytes()!=raw:
                save_file(out/'records'/filename,raw)
        save_file(out/'records'/(sid+'.json'),records/(sid+'.json'))
        record['capture']={k:v for k,v in cap.items() if k not in ('clock','kinds','anchors')}
        t['movie']=record


def build_dataset(out, batches, scenarios):
    from live_scenarios.portal import available
    # Use the verified, image-light copy of the released study. No dependency on local logins.
    viewer=(out/'reports/v0.7/index.html').read_text(encoding='utf-8')
    raw=json.loads(viewer.split('<script type="application/json" id="study">',1)[1].split('</script>',1)[0])
    data={k:raw[k] for k in ('roles','phases','issues','levels','origin','outcomes','stats')}
    data.update(format=VERSION, product='Infron', revision='0.8',tasks=raw['missions'],
                scenarios=json.loads((ROOT/'scenarios.json').read_text()),
                protocol='按角色、访问阶段和入口执行任务。按条件关联证据，单独记录绕路和受阻。')
    validate_results(data)
    records=out.parents[2]/'studies/infron-video-v08/records'
    add_recordings(out,records,data['tasks'])
    spec_file=records.parent/'benchmark.json'
    if available(records.parent,'benchmark.json'):
        ensure(specification(data)==json.loads(spec_file.read_text()),'已发布题面已变动，请核对版本')
    if available(records.parent,'focus.json'):
        focuses=json.loads((records.parent/'focus.json').read_text())
        by_task=index(data['tasks'])
        by_issue=index(data['issues'])
        for key,ref in focuses.items():
            task=by_task[ref['task']]
            item=by_issue[key]
            if 'movie' not in task:
                continue
            ensure(1<=ref['step']<=len(task['movie']['steps']), '录像时间点缺失')
            ensure(any(e.startswith(task['id']+'-') for e in item['evidence']), '录像与问题不对应')
            item['focus']=ref
    checks=[]
    for sid, s in scenarios.items():
        runs=[]
        for batch in batches:
            for r in batch['runs']:
                if r['scenario_id']!=sid:
                    continue
                runs.append({**{k:r.get(k) for k in ('run_id','batch_id','started_utc','steps','screenshot_rel','video_rel','status','output','verified_pass','evaluation')},
                             'source':batch['driver'],'model':batch['model']})
        checks.append(dict(id=sid,title=s['title'],goal=s['agent_task']['goal'],role=s['persona'],url=s['entry_url'],runs=runs))
    data['probes']=checks
    ensure(Counter(sid for s in data['scenarios'] for sid in s['probes'])==Counter(c['id'] for c in checks), '专项检查与场景不匹配')
    return data
