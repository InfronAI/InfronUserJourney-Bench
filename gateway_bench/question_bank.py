"""Question-led catalog. Keep new plans distinct from the measured task definitions."""
from itertools import product
import json
import re
from urllib.parse import urlsplit

from . import ROOT
from .scope import active
from .protocol import SECRETS, content, load, require, unique

FILENAME = 'realtime-zdr.json'
STRICT = dict(zdr=True, data_collection='deny', allow_fallbacks=False)
FIELDS = 'id task related title role question gap setup run compare verify recover criteria proof sources'.split()
ISOLATED = '使用获准的隔离账号与合成输入。没有必要权限或预算时，只核对已有的脱敏证据，记录缺口。'


def validate_criteria(criteria, key):
    require(isinstance(criteria, list) and all(isinstance(s, str) and s.strip() for s in criteria)
            and len(criteria) == len(set(criteria)) == 3, '必须有三项独立判据 '+key)


def matrix():
    # These are input preferences. A preset can lock multiple fields or reject a combination.
    for i, (zdr, collection, fallback) in enumerate(
            product((False, True), ('allow', 'deny'), (None, True, False)), 1):
        prefs = dict(zdr=zdr, data_collection=collection)
        if fallback is not None:
            prefs['allow_fallbacks'] = fallback
        expectations = ['核对端点实际留存与训练政策' if not zdr else '仅可转发给有有效 ZDR 证明的端点',
                        '核实数据收集限制' if collection == 'deny' else '记录其余生效限制',
                        {None: '核实继承值', True: '仅在合格集合内回退', False: '备用转发为零'}[fallback]]
        yield dict(id=f'P{i:02}', preferences=prefs, expected='，'.join(expectations), status='pending')


def steps(c):
    return [
        ('准备样本', ['确认本次授权范围、可用环境和停止条件。', c['setup']]),
        ('执行任务', [c['run'], '记录操作时间和直接结果，保留未满足的前置条件。']),
        ('对照测试', [c['compare'], '标明变化字段和无法固定的因素。']),
        ('后台核验', [c['verify'], '核对证据所指的身份、端点、产品和时间窗。', '记录无法查看的字段及缺失依据。']),
        ('恢复复测', [c['recover'], '复核变更清单，记录恢复结果或未做变更。']),
        ('量化验收', c['criteria']),
        ('留存证据', [c['proof'], '将每条判据关联到独立的脱敏证据或明确缺口。', '区分隔离模拟、平台实测和书面材料。'])
    ]


def additions(task_ids, source=None):
    spec = json.loads(load(ROOT/'realtime_zdr.json')) if source is None else source
    updates = json.loads(load(ROOT/'additional_questions.json'))
    require(not SECRETS.search(content([spec, updates])), '补充用例含敏感信息')
    refs = spec['sources']
    for label, url in refs.values():
        u = urlsplit(url)
        require(label and u.scheme == 'https' and u.netloc in ('infron.ai', 'developers.openai.com')
                and not u.query and not u.fragment, '补充用例文档来源不符')
    parents = set(task_ids)
    cases = unique(spec['cases'] + updates)
    require(cases and not cases.keys() & parents, '补充用例与核心题号冲突')
    realtime_ids = {c['id'] for c in spec['cases']}
    items = []
    for k, c in cases.items():
        require(re.fullmatch(r'(ZDR|B|API)[0-9]{2}', k) and set(c) == set(FIELDS)
                and all(isinstance(c[f], str) and c[f].strip() for f in FIELDS
                        if f not in ('related','sources','criteria')), '补充用例缺少任务条件')
        require(c['task'] in parents and set(c['related']) <= parents - {c['task']}
                and (not k.startswith('ZDR') or c['sources']) and set(c['sources']) <= refs.keys(), '补充用例引用无效 '+k)
        validate_criteria(c['criteria'], k)
        items.append(dict(c, status='pending', link='#task/'+k, protocol=k in realtime_ids,
                          steps=[dict(name=n, actions=a) for n,a in steps(c)]))
    return dict(spec, cases=[c for c in items if c['id'].startswith('ZDR')],
                matrix=list(matrix()), strict=STRICT.copy()), unique(items)


def compliance_plans():
    """Compile current clause checks independently of the recorded FAQ batch."""
    spec = json.loads(load(ROOT/'compliance.json'))
    require(spec['id']=='compliance' and not SECRETS.search(content(spec)), '合规用例范围或内容无效')
    refs = spec['sources']
    for label, url in refs.values():
        u = urlsplit(url)
        require(label and u.scheme=='https' and u.netloc=='infron.ai' and not u.query and not u.fragment,
                '合规用例引用须指向官网原文')
    cases = unique(spec['cases'])
    items = {}
    for key, c in cases.items():
        require(re.fullmatch(r'CMP[0-9]{2}',key) and set(c)==set(FIELDS)-{'gap'}
                and all(isinstance(c[f],str) and c[f].strip() for f in c.keys()-{'criteria','sources','related'})
                and c['title'].endswith('？') and c['sources'] and set(c['sources'])<=refs.keys(),
                '合规用例或引用不完整 '+key)
        validate_criteria(c['criteria'], key)
        items[key] = dict(id=key, group=spec['id'], question=c['title'], link='#task/'+key,
                          role=c['role'], situation=c['question'], criteria=c['criteria'],
                          status='pending', protocol=False, parent=c['task'], related=c['related'],
                          steps=[dict(name=n, actions=a) for n,a in steps(c)],
                          gap=c['proof'], boundary=spec['boundary'], sources=c['sources'],
                          references={name:refs[name] for name in c['sources']})
    topic = dict(id=spec['id'], name=spec['name'], icon=spec['icon'], tasks=list(items))
    return topic, items


def question_bank(tasks, designs, missions, roles, groups=None):
    people = unique(roles)
    base = active(unique(tasks))
    voice, pending = additions(base)
    groups = json.loads(load(ROOT/'questions.json')) if groups is None else groups
    require(not SECRETS.search(content(groups)), '问题目录含敏感字段')
    index = unique(groups)
    items, topics, seen = {}, [], set()
    for group, spec in index.items():
        entries = spec['questions']
        require(entries and re.fullmatch('[a-z-]+', group) and spec['name'] and spec['icon'], '问题分类无效')
        topics.append(dict(id=group, name=spec['name'], icon=spec['icon'], tasks=list(entries)))
        for k, entry in entries.items():
            require(k not in items and k in base.keys() | pending.keys(), '题号重复或没有对应的测试计划 '+k)
            change = entry if isinstance(entry, dict) else {}
            if change:
                require(k in base and {'question','criteria'} <= change.keys() <= {'question','criteria','execute'},
                        '验收条件调整无效 '+k)
            q = change.get('question', entry)
            require(isinstance(q, str) and q.endswith('？') and q not in seen and len(q)>6, '问题不完整或重复 '+k)
            seen.add(q)
            info = dict(id=k, group=group, question=q, link='#task/'+k)
            if k in pending:
                c = pending[k]
                data = dict(role=c['role'], situation=c['question'], criteria=c['criteria'],
                            protocol=c['protocol'],
                            status='pending', parent=c['task'], related=c['related'],
                            steps=c['steps'], gap=c['gap'], sources=c['sources'],
                            boundary=voice['boundary'] if k.startswith('ZDR') else ISOLATED)
            else:
                t, m = base[k], missions[k]
                plan = designs[k]
                actions = list(plan['steps'])
                # Do not edit the procedure or marks associated with historical evidence.
                if 'execute' in change:
                    run = change['execute']
                    require(isinstance(run, str) and run.strip(), '缺少执行条件 '+k)
                    actions[1] = dict(actions[1], action=run, actions=[run, *actions[1]['actions'][1:]])
                data = dict(role=people[t['role']]['job'], roleId=t['role'], situation=m['question'],
                            context=m['situation'], followup=m['followup'], status='registered',
                            criteria=change.get('criteria', t['criteria']), steps=actions,
                            updated=bool(change), boundary=plan['boundary'], target=actions[5]['actions'][0])
            validate_criteria(data['criteria'], k)
            require(len(data['steps']) == 7 and
                    sum(len(s['actions']) for s in data['steps']) == 17, '缺少判据或执行步骤 '+k)
            items[k] = dict(**info, **data)
    require(items.keys() == base.keys() | pending.keys(), '有测试项未分配到用户问题')
    topic, plans = compliance_plans()
    require(topic['id'] not in index and not (plans.keys() & items.keys()), '合规用例编号冲突')
    for k, row in plans.items():
        require(row['parent'] in base and set(row['related'])<=base.keys()-{row['parent']}
                and row['question'] not in seen, '合规用例重复或引用无效 '+k)
        seen.add(row['question'])
    topics.insert(list(index).index('privacy')+1,topic)
    items.update(plans)
    from .industry import attach
    industries = attach(topics,items,base)
    ordered = {k:items[k] for group in topics for k in group['tasks']}
    from .model_plans import attach as attach_models
    return dict(groups=topics, items=ordered, industries=industries, market=attach_models(ordered)), voice
