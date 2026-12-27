"""Validate a separate, time-bounded run against current recordings and billing evidence."""
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
import re

from . import ROOT
from .protocol import SECRETS, content, digest, require

NAME = 'Infron-Regression-120'


def validate_team(record, first):
    rows = record['rows']
    team = record.get('teamEvidence', {})
    for key, item in team.items():
        require(re.fullmatch('[a-z][A-Za-z0-9-]{2,40}', key) and
                first <= datetime.fromisoformat(item['at']) and
                item['actor'] in ('Owner', 'Member', 'Billing manager') and
                item['title'] and item['observation'] and
                re.fullmatch('[a-f0-9]{64}', item['sourceSha256']) and
                item['tasks'] and len(set(item['tasks'])) == len(item['tasks']) and
                set(item['tasks']) <= rows.keys(), '团队核验缺少角色、时间或对应任务')
        if 'image' in item:
            require(item['image'] == 'regression/team/'+key+'.jpg' and
                    re.fullmatch('[a-f0-9]{64}', item['sha256']), '团队截图索引无效')
    for key, row in rows.items():
        expected = sorted((k for k, v in team.items() if key in v['tasks']),
                          key=lambda k: datetime.fromisoformat(team[k]['at']))
        require(row.get('teamChecks', []) == expected, '团队核验与实验记录不一致')


def validate(record, visits, catalog, old_refs):
    require(not SECRETS.search(content(record)), '本轮记录包含私密内容')
    rows, calls = record['rows'], record['receipts']
    require(record['catalogSha256'] == digest(catalog.encode()) and
            set(rows) == {t['id'] for t in json.loads(catalog)['tasks']}, '复测与当前任务单不一致')
    require(record['product'] == 'infron' and record['count'] == len(visits) and
            set(visits) == {i for i, r in rows.items() if r['recorded']}, '本轮录像与索引不一致')
    first = datetime.fromisoformat(record['started'])
    validate_team(record, first)
    refs = set()
    for code, call in calls.items():
        log = call['dashboard']
        require(re.fullmatch(r'[A-Z][0-9A-Z]{1,12}', code) and code == call['id'] == log['id']
                and call['ref'] == log['ref'] and re.fullmatch('[0-9a-f]{16}', call['ref'])
                and call['ref'] not in refs | old_refs, '请求编号重复或使用了旧回执')
        refs.add(call['ref'])
        require(first <= datetime.fromisoformat(call['at']) <= datetime.fromisoformat(call['checkedAt'])
                <= datetime.fromisoformat(log['at']), '请求、计费或后台核验时间顺序错误')
        require(log['image'] == 'regression/logs/'+code+'.jpg' and log['matches'] and log['details']
                and call['billMatched'] and Decimal(log['fee']) == Decimal(call['meteredUsd']) >= 0,
                '后台记录与实付金额不一致')
        require(call['tasks'] and set(call['tasks']+call.get('referenceOnly', [])) <= rows.keys() and
                not set(call['tasks']).intersection(call.get('referenceOnly', [])), '任务与回执关联错误')
        if call['http'] == 200:
            require(call['checks'] and all(call['checks'].values()) == call['pass'], '缺少业务断言')
        else:
            require(not call.get('pass'), '错误请求被当作成功')
        if 'activity' in call:
            a = call['activity']
            require(a['ref'] == call['ref'] and a['tag'] == log['fields']['Tag'] and
                    Decimal(a['cost']) == Decimal(log['fee']), '用量筛选归属错误')
    money = record['cost']
    require(sum(Decimal(c['meteredUsd']) for c in calls.values()) ==
            Decimal(money['actual']) == Decimal(money['delta']) and
            Decimal(money['previous']) + Decimal(money['actual']) <= Decimal(money['limit']),
            '本次费用无法对账或超出授权')
    for key, row in rows.items():
        require(row['id'] == key and row['requests'] == [c for c,e in calls.items() if key in e['tasks']]
                and row['other'] == [c for c,e in calls.items() if key in e.get('referenceOnly', [])],
                '直接请求与参考请求错位')
        require(all(first <= datetime.fromisoformat(x['at']) and
                    re.fullmatch('[a-f0-9]{64}',x['sha256']) and x['observation']
                    for x in row['checks']), '补充检查缺少本轮时间或摘要')
        if key not in visits:
            continue
        v=visits[key]
        require(v['actor']['id']==record['batch'] and first<=datetime.fromisoformat(v['began'])
                and v['link']==row['link'] and v['metrics']==row['metrics'] and v['duration']==row['duration']
                and v['sha256']==row['sha256'] and v['observation']==row['observation']
                and v['limit']==row['limit'] and v['friction']==row['suggestions'], '本轮任务与录像信息不一致')
    require(len({v['sha256'] for v in visits.values()})==len(visits), '多项任务共用录像')


def include(data, assets):
    parent=ROOT.parent/'studies/gateway-infron/regression'
    index=parent/(NAME+'.json')
    if not index.is_file():
        return
    require(not index.is_symlink(), '无效的复测来源')
    record=json.loads(index.read_text())
    prior=assets['Infron-Live.json']
    if isinstance(prior,Path):
        prior=prior.read_bytes()
    validate(record,data['explorations'],assets['catalog.json'],{r['ref'] for r in json.loads(prior)['rows']})
    for key, item in record.get('teamEvidence', {}).items():
        if 'image' not in item:
            continue
        path = parent/'team'/(key+'.jpg')
        require(path.is_file() and not path.is_symlink() and path.resolve().parent == parent.resolve()/'team'
                and digest(path.read_bytes()) == item['sha256'], '团队截图丢失或不匹配')
        assets[item['image']] = path
    for e in record['receipts'].values():
        a=e['dashboard']
        path=parent/'logs'/(e['id']+'.jpg')
        require(path.is_file() and not path.is_symlink() and path.resolve().parent==parent.resolve()/'logs'
                and digest(path.read_bytes())==a['sha256'], '后台截图丢失或不匹配')
        assets[a['image']]=path
    for key,row in record['rows'].items():
        for i,frame in enumerate(row.get('clientFrames',[]),1):
            filename=key+'-'+str(i)+'.png'
            path=parent/'clients'/filename
            require(key in ('A07','A11') and frame['path']=='regression/clients/'+filename
                    and path.is_file() and not path.is_symlink() and path.resolve().parent==parent.resolve()/'clients'
                    and digest(path.read_bytes())==frame['sha256'], '客户端截图与记录不符')
            assets[frame['path']]=path
    book=parent/(NAME+'.xlsx')
    require(book.is_file() and not book.is_symlink() and digest(book.read_bytes())==record['workbookSha256'],
            '复测明细表与数据不一致')
    assets[book.name]=book
    assets[index.name]=index
    data['regression']=record
