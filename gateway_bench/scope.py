"""Separate active tasks from immutable experiment inputs and their billing receipts."""
import json
from . import ROOT
from .protocol import digest, load, require

SCOPE = json.loads(load(ROOT/'catalog-scope.json'))
RETIRED = frozenset(SCOPE['retired'])


def active(mapping):
    return {k:v for k,v in mapping.items() if k not in RETIRED}


def current_tasks(catalog):
    """Project the measured suite only after its original evidence has been validated."""
    catalog['tasks'] = [t for t in catalog['tasks'] if t['id'] not in RETIRED]
    catalog['scenes'] = [dict(s,tasks=[k for k in s['tasks'] if k not in RETIRED])
                         for s in catalog['scenes'] if any(k not in RETIRED for k in s['tasks'])]
    if 'notes' in catalog:
        catalog['notes'] = dict(catalog['notes'],guides=active(catalog['notes']['guides']))
    for k in ('materials','missions','examples'):
        if k in catalog:
            catalog[k] = active(catalog[k])
    return catalog


def validate_retained(run, bank, serialized):
    """Pin both sides of the scope change without duplicating retired plans."""
    if run['questionsSha256']==digest(serialized.encode()) and set(run['rows'])==set(bank):
        return
    rows=run['rows']
    require(rows.keys()==bank.keys() | RETIRED and not bank.keys() & RETIRED,
            '批次与现行范围不一致')
    labels=[[k,rows[k]['question'],rows[k]['group']] for k in sorted(RETIRED)]
    require(run['questionsSha256']==SCOPE['original']
            and digest(serialized.encode()) in (SCOPE['retained'], SCOPE['published'])
            and digest((json.dumps(labels,ensure_ascii=False,indent=2)+'\n').encode())==SCOPE['retiredLabels'],
            '核验结果与问题目录不匹配')


def evaluation_step(step):
    # The frozen journey remains intact for historical recording validation.
    return dict(step,actions=[step['actions'][0],
        '核对同一对象和时段的前后台结果。缺少必要证据时判为未通过，注明未满足的条件。'])


def project_report(data, assets):
    current_tasks(data['suite'])
    current_tasks(data['extension'])
    for name in ('missions','journeys','runs','explorations','retestCalls'):
        if name in data:
            data[name]=active(data[name])
    # Change the shared evidence rule only after the recorded wording was verified.
    for key,journey in data['journeys'].items():
        current = evaluation_step(journey['steps'][5])
        journey['steps'][5]=current
        data['faq']['items'][key]['steps'][5]=current
    assets['questions.json']=json.dumps(data['faq'],ensure_ascii=False,indent=2)+'\n'
    data['practice']['use']=active(data['practice']['use'])
    data['moderator']['notes']=active(data['moderator']['notes'])
    from .build import scene_catalog
    for name, val in [('catalog',scene_catalog(data)),('missions',data['missions'])]:
        assets[name+'.json']=json.dumps(val,ensure_ascii=False,indent=2)+'\n'
    require(data['missions'].keys()==data['journeys'].keys()=={t['id'] for t in scene_catalog(data,with_plans=False)['tasks']},
            '任务、流程与场景的现行范围不匹配')
