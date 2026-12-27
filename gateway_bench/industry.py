"""Industry is orthogonal to the functional topic. Keep each question in one topic."""
import json
import re
from . import ROOT
from .protocol import SECRETS, content, load, require, unique


def plans():
    from .question_bank import steps, validate_criteria
    entries = unique(json.loads(load(ROOT/'industries.json')))
    require(not SECRETS.search(content(entries)), '行业用例含敏感信息')
    from .model_plans import requirements
    targets,_=requirements()
    sectors, cases = {}, {}
    for sector, spec in entries.items():
        require(re.fullmatch('[a-z-]+',sector) and spec['name'] and spec['brief'] and spec['cases'],
                '行业缺少名称或场景')
        sectors[sector]={k:spec[k] for k in ('name','brief','keywords')}
        for case in spec['cases']:
            fields='id group parent role question situation models setup run compare verify recover'.split()
            require(case.keys()==set(fields+['criteria']) and
                    all(isinstance(case[k],str) and case[k].strip() for k in fields),'行业操作缺失')
            key,group,parent,role,title,situation,model,setup,run,compare,verify,recover=(case[k] for k in fields)
            criteria=case['criteria']
            require(key in targets and len(targets[key]['candidates'])>=2,'行业模型需求缺失 '+key)
            require(re.fullmatch('[A-Z]{3}[0-9]{2}',key) and key not in cases and title.endswith('？'),
                    '行业题号或问题无效 '+key)
            validate_criteria(criteria,key)
            proof='将样本、对照和恢复结果关联到同一任务，保存可复查的输出差异、请求编号和费用。'
            actions=steps(dict(setup=setup,run=run,compare=compare,verify=verify,recover=recover,
                               criteria=criteria,proof=proof))
            cases[key]=dict(id=key,group=group,parent=parent,industry=sector,models=model,role=role,
                candidates=targets[key]['candidates'],modelPlan=targets[key]['modelPlan'],
                question=title,situation=situation,criteria=criteria,link='#task/'+key,
                steps=[dict(name=n,actions=a) for n,a in actions],gap=proof,protocol=False,related=[],
                status='pending',boundary='使用合成或自有样本，先核对候选模型、授权范围和计费单位。仅按客户端、产品页面与公开接口可核实的结果验收。')
    return sectors,cases


def attach(topics, items, base):
    sectors, additions=plans()
    groups=unique(topics)
    titles={v['question'] for v in items.values()}
    for key,row in additions.items():
        require(key not in items and row['question'] not in titles and row['group'] in groups
                and row['parent'] in base,'行业用例引用或题目重复 '+key)
        titles.add(row['question'])
        groups[row['group']]['tasks'].append(key)
        items[key]=row
    return sectors


def remove_new_plans(catalog):
    # Only remove exactly compiled additions when reconstructing the recorded batch.
    sectors, additions=plans()
    items=catalog['items']
    require(catalog.pop('industries')==sectors and
            list(items)==[k for g in catalog['groups'] for k in g['tasks']] and
            all(items.get(k)==row for k,row in additions.items()), '行业计划与当前用例不一致')
    for g in catalog['groups']:
        keys=[k for k,v in additions.items() if v['group']==g['id']]
        if keys:
            require(g['tasks'][-len(keys):]==keys,'行业分类或顺序不匹配')
            del g['tasks'][-len(keys):]
    for k in additions:
        del items[k]
