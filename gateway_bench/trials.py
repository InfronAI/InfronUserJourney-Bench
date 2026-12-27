"""Validate supplementary readings separately from the frozen public benchmark."""
from datetime import datetime
import json
import re

from ux_bench.media import validate as validate_video
from . import STUDY,ROOT
from .catalog import participant
from .protocol import content, digest, require, unique

EXPANSION=STUDY.parent/'gateway-extension-21'
BUNDLE='extension-evidence.json'


def encoded(obj):
    return digest(content(obj).encode('utf8'))


def validate_samples(samples,actor,packet):
    for tid,r in samples.items():
        card=packet['cards'][tid]
        require(card['task']['access']=='replay' and r['kind']=='sample' and r['id']==tid,
                '样本与题目不匹配')
        require(all(r[f]==actor[f] for f in ('agent','model','effort')) and
                r['version']==actor['agent_version'] and
                datetime.fromisoformat(r['when'])>datetime.fromisoformat(actor['frozen_at']),
                '样本环境或时间不符')
        keys={'observed','decision','next','limits'}
        require(set(r['answer'])==keys and all(isinstance(v,str) and v.strip() for v in r['answer'].values())
                and encoded(r['answer'])==r['output_sha256'] and encoded(card)==r['material']
                and re.fullmatch('[a-f0-9]{64}',r['input_sha256']),'样本或回答发生变化')
        require(re.fullmatch('[+~?]{3}',r['marks']) and r['note'].strip(),'样本缺少逐项复核')
        require(not set(r).intersection(('site','state','product','score')),'本地样本不能计入站点')


def validate_searches(searches,products):
    require(set(searches)==set(products),'补充搜索缺少站点')
    for site,review in searches.items():
        require(review['detail'].strip() and set(review['checks'])=={'code','phrase'},'缺少查阅词或说明')
        for k,q in review['checks'].items():
            term='429' if k=='code' else 'Too many requests'
            require(q['searchOnly'] is True and q['term']==term and q['site']==site,'检索词与站点不符')
            rank,rows=review[k],q['rows']
            require((rank is None or type(rank) is int and 1<=rank<=len(rows)) and
                    sum(row['screen'] for row in rows)==q['firstScreen'] and q['noMatches']==(not rows),
                    '排名或首屏可见条数有误')
            for v in rows:
                require(v['label'] and type(v['screen']) is bool and type(v['hasSection']) is bool and
                        re.fullmatch('/[a-zA-Z0-9_./-]+',v['target']) and
                        not v['target'].startswith('//') and '..' not in v['target'],'检索结果含未知地址')
            if 'landing' in q:
                landing=q['landing']
                require(rank and landing['site']==site and landing['rank']==rank and
                        rows[rank-1]['target']==landing['page'] and landing['has429'],
                        '到达页面与搜索结果不符')


def recording(base,tid,site,meta,lock,spec,product,assets):
    from .build import plain_file,safe,read,visible_url
    prefix=f'extension/{site}/{tid}/'
    folder=base/'media'/site/tid
    def file(name):
        path=plain_file(folder/name)
        require(path.resolve().is_relative_to(base.resolve()),'扩展录像地址越界')
        assets[prefix+name]=path
        return path
    rec=file(tid+'.json')
    shots=file('steps.json')
    require(digest(rec.read_bytes())==meta['recordHash'] and digest(shots.read_bytes())==meta['stillsHash'],
            '操作日志或步骤图索引已改变')
    clip=safe(read(rec))
    stills=safe(read(shots))
    require(clip['site']==site and clip['id']==tid and clip['entry']==product[spec['entry']] and
            clip['redaction']=='public-3' and clip['suiteSha256']==lock['sha256'],'扩展录像来源不一致')
    file(tid+'.mp4')
    file(tid+'.jpg')
    validate_video(clip,folder)
    camera,qa,steps,m=clip['capture'],clip['frameQA'],clip['steps'],clip['metrics']
    skipped=set(qa['skipped'])
    times=sorted({x for i,x in enumerate(camera['clock']) if i not in skipped})
    require(all(type(i) is int and 0<=i<camera['frames'] and camera['kinds'][i]=='stream' for i in skipped)
            and len(skipped)==len(qa['skipped']) and len(times)==qa['presentedUpdates']
            and times[0]==0 and times[-1]==camera['end']-camera['start']
            and max(b-a for a,b in zip(times,times[1:]))==qa['maxGap']<=2500,'扩展录像时间轴不符')
    require(len(stills)==len(steps) and 0<=meta['maxLuma']<=3 and meta['privacy']['verifiedStills']==len(steps)+1
            and meta['privacy']['screeningAlerts']==0 and meta['privacy']['cadence']==1000
            and meta['privacy']['samples']>0,'缺少截图或抽查结果')
    require(encoded([{k:s[k] for k in ('kind','label','path')} for s in steps])==clip['routeSha256']
            and steps[0]['why']==spec['goal'] and steps[0]['path']==clip['entry'],'记录与操作路径不符')
    ops=[s['kind'] for s in steps]
    require(set(ops)<={'open','press','link','read','focus','back','key','query'} and ops.count('open')==1
            and ops.count('query')==m['queries']<=2 and m['backs']==ops.count('back')
            and m['readings']==ops.count('read')+ops.count('focus')
            and m['actions']==len(steps)-1-m['readings']<=8,'操作或搜索次数不符')
    for s,shot in zip(steps,stills,strict=True):
        for key in ('path','before'):
            visible_url(s[key],product)
        h=shot['sha256']
        require(shot['id']==f"{tid}-{s['seq']:02d}" and s['label']==shot['action'] and
                s['kind']==shot['kind'] and s['path']==shot['path'] and s['result']==shot['note'] and
                s['visible']<=shot['frame_ms']<=s['until'] and shot['frame_ms'] in times and
                re.fullmatch('[0-9a-f]{64}',h) and digest(file(h+'.jpg').read_bytes())==h,'步骤图不符')
    start=datetime.fromisoformat(clip['recorded'])
    require(datetime.fromisoformat(lock['frozen_at'])<datetime.fromisoformat(meta['firstStarted'])<=start and
            meta['decisions'] and type(meta['take']) is int and meta['take']>=1 and
            isinstance(meta.get('retake',''),str) and bool(meta.get('retake','').strip())==(meta['take']>1),
            '扩展采集时间或重录说明不符')
    for i,r in enumerate(meta['decisions'],1):
        require(r['id']==f"{tid}-{site}-a{i:02d}-t{meta['take']}" and
                start<=datetime.fromisoformat(r['began'])<datetime.fromisoformat(r['ended']) and
                all(re.fullmatch('[a-f0-9]{64}',r[k]) for k in ('input_sha256','output_sha256')),
                '缺少有效的模型测次记录')
    refs=meta['refs']
    also=meta.get('also',[[],[],[]])
    require(len(also)==len(refs)==3 and all(type(i) is int and 0<=i<=len(steps) for i in refs)
            and all(type(i) is int and 1<=i<=len(steps) for items in also for i in items)
            and all(isinstance(extra,list) and (not extra or ref>0) and len(set([ref,*extra]))==len(extra)+1
                    for ref,extra in zip(refs,also,strict=True))
            and all(meta[key].strip() for key in ('observation','limit','fix')),'扩展结论引用无效或重复')
    return {**meta,'task':tid,'product':site,'supplement':True,'began':clip['recorded'],
            'state':'done' if all(refs) else 'partial' if any(refs) else 'miss',
            'actions':m['actions'],'reads':m['readings'],'queries':m['queries'],'header':m['headerAccount'],
            'friction':[],'record':prefix+tid+'.json','movie':prefix+tid+'.mp4','mediaDir':prefix,
            'mode':'自由探索','browser':'Chromium','duration':clip['video']['duration_ms'],
            'sha256':clip['sha256'],'streamed':camera['streamed'],'maxGap':qa['maxGap'],'omitted':len(skipped),
            'steps':[{**s,'still':f['frame_ms'],'frame':f['sha256']} for s,f in zip(steps,stills,strict=True)]}


def collect(exercise,extra,products,base=EXPANSION,*,video_only=False):
    """Only checked public files enter assets. Local answers have no product or score."""
    from .build import plain_file,safe,read
    def get(name):return safe(read(plain_file(base/name)))
    lock=get('freeze.json')
    actor=get('execution.json')
    packet=get('practice.json')
    log=get('observations.json')
    tasks=unique(extra['tasks'])
    require(digest((base/'practice.json').read_bytes())==lock['sha256']
            and digest((ROOT/'catalog-extension.json').read_bytes())==lock['raw_sha256']
            and encoded(products)==lock['mapping_sha256'],'扩展冻结条件已变')
    require(packet['cards']=={k:participant(exercise,extra,k) for k in tasks} and
            packet['revision']==log['revision']==extra['revision'] and packet['trial']=={'budget':8,'searches':2},
            '当前任务单与执行材料不一致')
    require(set(actor['sites'])==set(products) and actor['agent']=='Codex' and
            actor['model']=='gpt-6.3-astra' and actor['effort']=='xhigh' and actor['frozen_at']==lock['frozen_at'],
            '扩展实验环境不一致')
    require(set(lock['coverage'])=={t['access'] for t in tasks.values()} and
            all(ids==[k for k,t in tasks.items() if t['access']==access] for access,ids in lock['coverage'].items())
            and set(lock['schedule'])==set(lock['coverage']['public']) and set(log['public'])<=set(lock['schedule'])
            and set(log['samples'])<=set(lock['coverage']['replay']),'扩展实验类型与题库不一致')
    assets={'extension/'+name:base/name for name in ('freeze.json','execution.json','practice.json','observations.json')}
    media={}
    for tid,group in log['public'].items():
        require(set(group)==set(products) and
                sorted(group,key=lambda s:datetime.fromisoformat(group[s]['firstStarted']))==lock['schedule'][tid],
                '采集站点或顺序不符')
        media[tid]={s:recording(base,tid,s,r,lock,tasks[tid],products[s],assets) for s,r in group.items()}
    if video_only:
        return {'actor':actor,'public':media}, assets
    validate_samples(log['samples'],actor,packet)
    validate_searches(log['searches'],products)
    trials=safe({**log,'actor':actor,'public':media,'scope':'supplemental','sha256':lock['sha256']})
    from .sample_followup import review, FILE as sample_file
    trials['sampleFollowup']=safe(review(packet,log['samples'],tasks))
    assets[sample_file]=json.dumps(trials['sampleFollowup'],ensure_ascii=False,indent=2)+'\n'
    from .onsite import validate as validate_onsite, released_events
    trials['onsite']=validate_onsite(get('onsite.json'),lock,tasks,released_events())
    assets['extension/onsite.json']=base/'onsite.json'
    from .editor_checks import reviewed as editor_trials
    trials['editors']=safe(editor_trials(base,lock,assets))
    trials['local']=local_observations(exercise,extra)
    require(set(trials['editors'])<=set(tasks) and
            not set(trials['editors']).intersection(set(media)|set(log['samples'])|
            set(trials['onsite'])|set(trials['local']['cases'])),'编辑器核验范围有误')
    require(not set(trials['onsite']).intersection(set(media)|set(log['samples'])|set(trials['local']['cases'])),
            '现场题与其他测试重复')
    assets['lab-observations.json']=ROOT/'lab-observations.json'
    assets[BUNDLE]=json.dumps(trials,ensure_ascii=False,indent=2)+'\n'
    return trials,assets



LOCAL_RUNNERS={
    'command_probe.py':{'local-cli':('A03','A10')},
    'cline_probe.py':{'local-cli':('A08',)},
    'adapter_probe.py':{'local-sdk':('A04','A13','A14','A15','A16','M01','M07')},
    'dify_probe.py':{'local-sdk':('A17',)},
    'integration_probe.mjs':{'local-sdk':('A09',),'local-contract':('A12','A18')},
    'model_drills.py':{'local-contract':('A06','M03','M04','M05','M06','M09','M11','M13','M14','T04','T12')},
}


def local_observations(exercise,extra):
    """Check exact code revisions, public fixtures and evidence before display."""
    from .build import safe,read
    log=safe(read(ROOT/'lab-observations.json'))
    expected={tid:mode for groups in LOCAL_RUNNERS.values() for mode,ids in groups.items() for tid in ids}
    require(log['revision']==extra['revision'] and log['scope']=='supplemental-local' and
            set(log['cases'])==set(expected),'本地实验版本或范围不符')
    require(log['runners']=={f:digest((ROOT/f).read_bytes()) for f in LOCAL_RUNNERS},
            '本地实验程序改变后需重新验证')
    require(all(re.fullmatch('[0-9]+(?:[.][0-9]+)+',v) for v in log['versions'].values()),
            '本地库缺少版本号')
    for tid,row in log['cases'].items():
        card=participant(exercise,extra,tid)
        require(row['id']==tid and card['task']['access']=='isolated' and
                row['material']==encoded(card) and row['mode']==expected[tid],'程序与题目不匹配')
        require(len(row['checks'])==3 and all(type(value) is bool for value in row['checks']) and
                row['summary'] and row['limit'] and row['client'] and row['evidence'] and
                datetime.fromisoformat(row['at']).tzinfo is not None and type(row['requests']) is int
                and not set(row).intersection(('site','score','product','state')),'本地实验记录不完整')
        require(not row.get('version') or log['versions'].get(row['client'])==row['version'],
                '本地程序版本与清单不一致')
        require((row['requests']==0 if row['mode']=='local-contract' else 0<row['requests']<=10),
                '本地请求计数或类型错误')
    return log
