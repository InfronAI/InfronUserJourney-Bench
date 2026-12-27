"""Link a restricted projection of the two published runs to the frozen task IDs."""
from collections import Counter
from datetime import datetime
import json
import re

from . import ROOT
from .protocol import content, digest, require, SECRETS, unique

INDEX = ROOT / 'retest-index.json'
ROUNDS = (
    ('gateway-20261220-063-xhigh', ('infron','openrouter','requesty')),
    ('gateway-20261220-r2-xhigh', ('openrouter','requesty')),
)
STATES = {'done':'实测完成','partial':'部分完成','sample':'样本复核','local':'本地完成',
          'localgap':'本地有缺口','blocked':'前提受限','failed':'未通过','waiting':'待核验'}
ACTOR = ('Codex','0.179.0','gpt-6.3-astra','xhigh')


def read_checked(folder):
    raw=(folder/'results.json').read_bytes()
    lines=(folder/'manifest.sha256').read_text().splitlines()
    checksum=digest(raw)
    require([s for s in lines if s.endswith('  results.json')]==[checksum+'  results.json'],
            '复测导出清单与记录不符')
    return json.loads(raw),checksum


def timed(value):
    require(isinstance(value,str) and datetime.fromisoformat(value).utcoffset() is not None,'复测时间缺少时区')
    return value


def project(suite,folders):
    tasks=unique(suite['tasks'])
    result={'actor':list(ACTOR),'labels':STATES,'rounds':[]}
    history={}
    require(len(folders)==len(ROUNDS),'须同时核对两轮导出')
    for i,((run,sites),folder) in enumerate(zip(ROUNDS,folders)):
        source,checksum=read_checked(folder)
        actor=tuple(source.get(k) for k in ('agent','version','model','effort' if i else 'reasoning'))
        require(actor==ACTOR and source['run']==run,'复测执行环境或批次不符')
        if i:
            require(source['baseline']==ROUNDS[0][0],'前轮不一致')
        items=unique(source['tasks'])
        require(items.keys()==tasks.keys(),'复测题号不同')
        report={'run':run,'sha256':checksum,'published':source['stamp' if i else 'generated'],
                'sites':list(sites),'rows':{}}
        waiting=[]
        for tid,t in tasks.items():
            item=items[tid]
            require(t['title']==item['title'] and set(item['sites'])==set(sites),'复测题名或站点不符')
            group=report['rows'][tid]={}
            for site in sites:
                row=item['sites'][site]
                key=tid+'-'+site
                require(row['id']==key and row['site']==site,'复测证据与站点不符')
                if i:
                    require(row['previous']==history[key],'复测前轮状态不符')
                history[key]=row['status']
                if row['status']=='waiting':
                    waiting.append(key)
                when='at' if i else ('updated' if row.get('updated') else 'began')
                group[site]={k:row[k] for k in ('method','status','note','limits')}
                group[site].update(time=row.get(when),kind=when,film=bool(row.get('media')))
        counts=Counter(r['status'] for group in report['rows'].values() for r in group.values())
        if i:
            require(sorted(source['pending'])==sorted(waiting),'待核验明细不匹配')
        else:
            require(not waiting and source['statusCounts']==counts,'首轮结果统计不一致')
        result['rounds'].append(report)
    result['context']={s:{k:source['context'][s][k] for k in ('where','member','cleanup')} for s in sites}
    result['context']['cost']=source['context']['cost']
    from .member_history import from_archives
    result['membership']=from_archives(folders)
    return validate(result,suite)


def validate(index,suite):
    require(not SECRETS.search(content(index)),'复测摘要含个人信息或敏感字段')
    context=index['context']
    require(set(context)=={'openrouter','requesty','cost'} and isinstance(context['cost'],str) and
            all(set(context[s])=={'where','member','cleanup'} and
                all(isinstance(v,str) and v.strip() for v in context[s].values()) for s in ROUNDS[1][1]),
            '复测账号与清理说明不完整')
    from .member_history import validate as check_timeline
    check_timeline(index.get('membership'))
    require(set(index)=={'actor','labels','rounds','context','membership'} and index['labels']==STATES and
            index['actor']==list(ACTOR) and len(index['rounds'])==2,'复测摘要版本不符')
    tasks=unique(suite['tasks'])
    for i,((run,sites),report) in enumerate(zip(ROUNDS,index['rounds'])):
        require(set(report)=={'run','sha256','published','sites','rows'} and
                re.fullmatch('[0-9a-f]{64}',report['sha256']) and report['run']==run and
                report['sites']==list(sites) and tasks.keys()==report['rows'].keys(),'复测索引范围不符')
        published=datetime.fromisoformat(timed(report['published']))
        for group in report['rows'].values():
            require(set(group)==set(sites),'复测站点缺失')
            for row in group.values():
                require(set(row)=={'method','note','limits','status','time','kind','film'} and
                        type(row['film']) is bool and row['status'] in STATES and
                        row['kind'] in (('at',) if i else ('began','updated')) and
                        all(isinstance(row[k],str) and row[k].strip() for k in ('method','note','limits')),
                        '复测摘要字段不完整')
                if row['status']=='waiting':
                    require(i and row['time'] is None and not row['film'],'待核验项不得附实测时间或录像')
                else:
                    require(datetime.fromisoformat(timed(row['time']))<=published,'证据时间晚于发布')
    return index


def sources():
    parent=ROOT.parent/'work'/'private-evidence'
    return tuple(parent/f'JourneyBench-20261220-{tag}Codex-GPT63-xhigh' for tag in ('','R2-'))


def snapshot(suite):
    data=validate(json.loads(INDEX.read_text()),suite)
    folders=sources()
    if all((p/'manifest.sha256').is_file() for p in folders):
        require(data==project(suite,folders),'复测摘要已过期，请重新运行 python -m gateway_bench.retests --write')
    return data


def main():
    import argparse
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--write',action='store_true',help='更新两轮审核后的脱敏摘要')
    args=ap.parse_args()
    suite=json.loads((ROOT/'suite.json').read_text())
    data=project(suite,sources())
    if args.write:
        INDEX.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    else:
        require(data==snapshot(suite),'复测摘要不匹配')
    for report in data['rounds']:
        print(report['run'],dict(Counter(row['status'] for group in report['rows'].values() for row in group.values())))


if __name__=='__main__':
    main()
