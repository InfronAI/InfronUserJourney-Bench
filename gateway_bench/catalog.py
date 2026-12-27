"""Searchable catalog. The frozen measurement suite and its scoring stay separate."""
from datetime import date
from io import BytesIO
import json
import re
from urllib.parse import urlsplit
from zipfile import ZipFile

from . import ROOT
from .scope import RETIRED, current_tasks
from .cards import page
from .journeys import plans,participant_brief
from .flows import project
from .exploration import missions
from .question_bank import question_bank
from .protocol import SECRETS, content, digest, load, require, task_card, unique

CATALOG_PACK = 'JourneyBench-participants.zip'
TRACKS = {'A':('agent',18),'M':('capabilities',18),'F':('failure',18),
          'T':('debug',12),'R':('recover',12)}


def supplemental_links(notes):
    """Keep editorial research and observed task outcomes separate."""
    stamp=notes.get('followupReviewed')
    require(isinstance(stamp,str) and date.fromisoformat(stamp).isoformat()==stamp,'缺少补查日期')
    allowed={'openrouter':{'openrouter.ai','learn.openrouter.ai'},'requesty':{'docs.requesty.ai'}}
    targets={'openrouter':{'G07','G20','G31','G32','X02'},'requesty':{'G20','G31','G32','G34'}}
    expected={(k,s) for s,ids in targets.items() for k in ids}
    items=notes.get('followupGuides')
    require(isinstance(items,list),'缺少补查条目')
    for item in items:
        text={'site','task','title','fact','action','limit'}
        require(isinstance(item,dict) and set(item)==text|{'links'} and
                all(isinstance(item[k],str) and item[k].strip() for k in text) and
                isinstance(item['links'],list) and item['links'],'补充说明缺少依据或边界')
        key=item['task'],item['site']
        require(key in expected,'补查对象不匹配或重复')
        expected.remove(key)
        for link in item['links']:
            require(isinstance(link,list) and len(link)==2 and all(isinstance(s,str) and s.strip() for s in link)
                    and urlsplit(link[1]).hostname in allowed[key[1]],'补查链接与站点不符')
            yield link[1]
    require(not expected,'缺少补查范围')


def media_links(notes):
    """Check moderator references independently from the blind site trials."""
    hosts={'infron':'infron.ai','openrouter':'openrouter.ai','requesty':'docs.requesty.ai'}
    guides=notes['guides']
    require({tid for tid,g in guides.items() if 'siteNotes' in g}=={'M12','M16'},
            '媒体参数核对范围错误')
    stamp=notes.get('mediaReviewed')
    require(isinstance(stamp,str) and date.fromisoformat(stamp).isoformat()==stamp,'缺少公开资料核对日期')
    for tid in ('M12','M16'):
        matches=guides[tid]['siteNotes']
        require(isinstance(matches,dict) and matches.keys()==hosts.keys(),'媒体参数核对缺少站点 '+tid)
        for site,entry in matches.items():
            fields={'title','setup','check','limit'}
            require(isinstance(entry,dict) and set(entry)==fields|{'links'} and
                    all(isinstance(entry[f],str) and entry[f].strip() for f in fields) and
                    isinstance(entry['links'],list) and entry['links'],'媒体说明不全 '+tid)
            seen=set()
            for pair in entry['links']:
                require(isinstance(pair,list) and len(pair)==2 and
                        all(isinstance(v,str) and v.strip() for v in pair),'媒体说明缺少出处 '+tid)
                _,link=pair
                url=urlsplit(link)
                require(link not in seen and url.netloc==hosts[site] and url.path.startswith('/') and
                        len(url.path)>1 and not any(c.isspace() for c in link),'媒体来源重复或站点不符 '+tid)
                seen.add(link)
                yield link


def validate(suite, extra):
    require(extra['format']=='journeybench-catalog-extension' and extra['status']=='pending'
            and extra['base']==suite['revision'], '目录版本或范围不符')
    require(not SECRETS.search(content(extra)), '扩展目录包含敏感字段')
    require(set(extra['tracks'])=={name for name,_ in TRACKS.values()}
            and not set(extra['tracks']).intersection(suite['tracks']), '扩展方向不符')
    tasks,scenes=unique(extra['tasks']),unique(extra['scenes'])
    expected={f'{k}{i:02d}' for k,(_,n) in TRACKS.items() for i in range(1,n+1)}
    require(set(tasks)==expected and len(suite['tasks'])==42, '目录题号不全')
    combined=unique(suite['tasks']+extra['tasks'])
    unique(suite['scenes']+extra['scenes'])
    require(len({t['title'].strip() for t in combined.values()})==len(combined) and
            len({t['goal'].strip() for t in combined.values()})==len(combined),'重复任务')
    roles=unique(suite['roles'])
    order=[]
    for scene in scenes.values():
        require(scene['name'] and scene['story'] and len(scene['tasks'])==6,'场景信息缺失')
        for tid in scene['tasks']:
            require(tid in tasks and tasks[tid]['scene']==scene['id']
                    and scene['track']==TRACKS[tid[0]][0],'场景归属有误')
            order.append(tid)
    require(order==list(tasks),'场景顺序有误或任务遗漏')
    for tid,t in tasks.items():
        require(t['role'] in roles and t['phase'] in suite['phases'] and t['access'] in suite['access']
                and t['device'] in suite['devices'] and t['entry'] in suite['entries']
                and t['lane']=='extension','测试条件无效 '+tid)
        require(all(isinstance(t[f],str) and t[f].strip() for f in
                    ('title','goal','input','evidence','stop')), '执行信息缺失 '+tid)
        for f in ('tags','actions','criteria'):
            a=t[f]
            require(isinstance(a,list) and all(isinstance(x,str) and x.strip() for x in a)
                    and len(a)==len(set(a)) and (len(a)>=2 if f=='tags' else len(a)==3),
                    '步骤、判据或关键词不完整 '+tid)
    for f in ('actions','criteria'):
        require(len({tuple(t[f]) for t in tasks.values()})==len(tasks),'操作或验收标准整组重复')
    exercise=extra['materials']
    require(set(exercise)=={k for k,t in tasks.items() if t['access']=='public' or
                (k.startswith('M') and t['access']=='replay')},'扩展演练的材料清单不一致')
    for tid,mat in exercise.items():
        require(mat['budget'] and mat['fixture'] and set(mat)<={'notice','materials','budget','fixture'},
                '扩展材料缺少范围或含多余字段')
        for block in mat.get('materials',[]):
            require(block['columns'] and block['rows'] and all(len(r)==len(block['columns']) for r in block['rows']),
                    '扩展演练表格列数不符 '+tid)
    examples=extra['examples']
    require(set(examples)=={k for k in tasks if k[0] in 'FT'},'故障演练材料覆盖不全')
    for ex in examples.values():
        require(all(isinstance(ex[k],str) and ex[k].strip() for k in
                    ('title','sample','inspect','resolve')),'故障排查或恢复依据不完整')
    notes=extra['notes']
    guides=notes['guides']
    require(set(guides)=={k for k in tasks if k[0] in 'AM'},'接入说明覆盖不全')
    require({s['product'] for s in notes['sources']}=={'openrouter','requesty','infron'},'站点说明不全')
    needs=notes['prerequisites']
    require(set(needs)=={'A07','A11','T01','T03','T05','M12','M16'} and
            all(v.strip() and tid in tasks for tid,v in needs.items()),'缺少待验证条件')
    links=[*media_links(notes),*supplemental_links(notes)]
    sections=['rbac','sso','service-accounts']
    references=notes.get('membershipGuide')
    require(isinstance(references,list) and len(references)==len(sections),'缺少成员和密钥官方说明')
    for item,section in zip(references,sections,strict=True):
        require(isinstance(item,dict) and set(item)=={'title','body','label','url'} and
                all(isinstance(v,str) and v.strip() for v in item.values()) and
                item['url']=='https://docs.requesty.ai/features/'+section,'成员权限资料缺失或不符')
        links.append(item['url'])
    for guide in guides.values():
        require(all(guide[k].strip() for k in ('title','setup','sample','check')) and
                isinstance(guide['links'],list) and guide['links'] and
                len(set(guide['links']))==len(guide['links']) and
                ('reference' not in guide or guide['reference'].strip()),'接入检查项或资料缺失')
        links.extend(guide['links'])
    for source in notes['sources']:
        require(source['links'] and all(source[k].strip() for k in ('guidance','recovery','retention','evidence','gap'))
                and source['round'] in (1,2) and source['case'] in unique(suite['tasks'])
                and source['follow'] and set(source['follow'])<=set(tasks),'排障资料缺失')
        links.extend(url for name,url in source['links'])
    for link in links:
        url=urlsplit(link)
        require(url.scheme=='https' and url.hostname and not url.username and not url.password
                and not url.query and not url.fragment and not url.port,'仅接受公开文档地址')
    diag=extra['diagnostics']
    routes=unique(diag['routes'])
    used=set()
    for flow in routes.values():
        require(flow['label'] and flow['aliases'] and re.fullmatch('[a-z0-9-]+',flow['id']),
                '排障索引信息不足')
        steps=flow['steps']
        require(isinstance(steps,list) and len(steps)==3 and all(isinstance(s,str) and s.strip() for s in steps)
                and len(set(steps))==3,'排障缺少定位、取证或恢复步骤')
        for group,prefix in (('check','FAM'),('trace','T'),('recover','R')):
            ids=flow[group]
            require(ids and len(set(ids))==len(ids)
                    and all(x in tasks and x[0] in prefix for x in ids),'排障索引断链')
            used.update(ids)
    require({k for k in tasks if k[0] in 'FTR'}<=used,'存在孤立的排障题目')
    info=diag.get('turnstile',{})
    base='https://developers.cloudflare.com/turnstile/troubleshooting/client-side-errors/'
    require(isinstance(info,dict) and info.get('links')==[
        ['Cloudflare 错误码表',base+'error-codes/'],['组件的自动重试',base]
    ] and isinstance(info.get('groups'),list),'缺少验证组件公开说明')
    codes=[]
    for row in info['groups']:
        require(isinstance(row,dict) and set(row)=={'title','check','next','codes'} and
                all(isinstance(row[k],str) and row[k].strip() for k in ('title','check','next')) and
                isinstance(row['codes'],list) and row['codes'] and
                all(isinstance(c,str) for c in row['codes']),'缺少验证组件的排查依据')
        codes.extend(row['codes'])
    require(len(codes)==len(set(codes)) and set(codes)=={
            '110100','110110','110200','110600','110620','200100','200500','300*','400020','400021','400070','600*'
            },'验证组件错误码范围有误')
    require(len(diag['rubric'])==5 and all(len(r)==4 and all(r) for r in diag['rubric']),
            '错误友好性量表缺失')
    notes=diag.get('failureNotes')
    require(isinstance(notes,dict) and set(notes)=={'400','429'},'缺少两次未通过请求的判读')
    for code,tid,example in [('429','G03','F09'),('400','G11','F04')]:
        item=notes[code]
        require(isinstance(item,dict) and set(item)=={'task','exercise','review','proposal','next','drills'} and
                item['task']==tid and item['exercise']==example and example in routes[code]['check'] and
                isinstance(item['review'],dict) and set(item['review'])=={v[0] for v in diag['rubric']} and
                all(isinstance(v,str) and v.strip() for v in [*item['review'].values(),item['proposal'],item['next']]) and
                isinstance(item['drills'],list) and item['drills'] and
                all(isinstance(k,str) and k.startswith('R') and k in tasks for k in item['drills']) and
                len(item['drills'])==len(set(item['drills'])),'请求判读缺少依据或演练链接')
    return extra


def observations():
    """Validate measurements without promoting loopback transport to a platform result."""
    log=json.loads(load(ROOT/'client-observations.json'))
    require(log['scope']=='loopback' and log['sha256']==digest((ROOT/'client_probe.py').read_bytes())
            and not SECRETS.search(content(log)), '本地观测与运行器不匹配')
    clients={'codex':('A01','/v1/responses'),'claude':('A02','/v1/messages')}
    require({r['client'] for r in log['results']}==clients.keys() and len(log['results'])==2,'缺少客户端')
    for row in log['results']:
        tid,endpoint=clients[row['client']]
        require(row['mode']=='loopback' and row['case']==tid and row['version']
                and all(e['endpoint']==endpoint for e in row['events']),'本地接口不匹配')
        if row['passed']:
            require(row['correction_visible'] and row['original_intact'] and row['exit']==0
                    and len(row['events'])==2 and row['events'][0]['read_tool']
                    and row['events'][1]['result_received']
                    and all(e['model_agrees'] for e in row['events']),'工具证据不全')
    require(len(log['errors'])==8 and {(e['client'],e['fixture_status']) for e in log['errors']}==
            {(c,code) for c in clients for code in [400,401,403,429]}, '故障对照缺失')
    for row in log['errors']:
        times=[e['at_ms'] for e in row['attempts']]
        require(row['mode']=='loopback' and row['requests']==len(times) and 0<len(times)<=8
                and times==sorted(times) and times[0]==0
                and row['attempts'][0]['http']==row['fixture_status'],'故障时间线不符')
        if row.get('status')=='timeout':
            require(row['exit'] is None and row['checks']['status_visible'] is None,'超时不得推断提示')
        if row['checks']['recovered']:
            require(row['exit']==0 and row['attempts'][-1]['http']==200,'恢复缺少成功回执')
    return log


def extension(suite):
    extra=json.loads(load(ROOT/'catalog-extension.json'))
    extra['diagnostics']=json.loads(load(ROOT/'diagnostics.json'))
    extra['notes']=json.loads(load(ROOT/'connection-notes.json'))
    extra['examples']=json.loads(load(ROOT/'fault-exercises.json'))
    extra['materials']=json.loads(load(ROOT/'catalog-materials.json'))
    return validate(suite,extra)


def combined(suite,extra):
    """For moderators only. Omit answers, scores and any run-specific data."""
    validate(suite,extra)
    design=plans(suite,extra)
    suite,extra=project(suite,extra,design)
    visits=missions(suite['tasks']+extra['tasks'])
    faq,voice=question_bank(suite['tasks']+extra['tasks'],design,visits,suite['roles'])
    return current_tasks({'format':'journeybench-catalog','revision':extra['revision'],
            'frozen_revision':suite['revision'],'frozen_sha256':digest((ROOT/'suite.json').read_bytes()),
            'counts':{'frozen':len(unique(suite['tasks']).keys()-RETIRED),'pending':len(unique(extra['tasks']).keys()-RETIRED)},
            'supplemental':voice,'faq':faq,
            **{f:suite[f] for f in ('roles','phases','entries','lanes','access','devices','fixtures','controls')},
            'tracks':{**suite['tracks'],**extra['tracks']},
            'scenes':suite['scenes']+extra['scenes'],
            'tasks':[{**t,'scope':'frozen','journey':design[t['id']]} for t in suite['tasks']]+
                    [{**t,'scope':'extension','status':'pending','journey':design[t['id']]} for t in extra['tasks']],
            'missions':visits,
            'diagnostics':extra['diagnostics'],'notes':extra['notes'],'examples':extra['examples'],'materials':extra['materials']})


def participant(exercise,extra,tid):
    """Named clients are part of the new assignments. Never include moderator notes."""
    if tid not in unique(extra['tasks']):
        return task_card(exercise,tid)
    t=unique(extra['tasks'])[tid]
    s=unique(extra['scenes'])[t['scene']]
    example=extra['examples'].get(tid)
    return {'revision':extra['revision'],'scenario':s['story'],'scenario_name':s['name'],
            'role':unique(exercise['roles'])[t['role']],
            'task':{k:t[k] for k in ('id','title','goal','scene','role','phase','access','entry','lane','device')},
            'fixture':t['input'],'access':exercise['access'][t['access']],
            **({'notice':'以下均为本地合成材料，只按已给条件作答。',
                'materials':[{'name':'合成样本','columns':['事件或观察'],
                              'rows':[[line] for line in example['sample'].splitlines()]}]} if example else {}),
            'start':exercise['entries'][t['entry']],'device':exercise['devices'][t['device']],
            'phase':exercise['phases'][t['phase']],'exposure':'unassisted','route':None,
            'stop':t['stop'],'budget':'默认使用合成材料或本地模拟。真实调用须有独立的范围和预算。',
            **extra['materials'].get(tid,{})}


def participant_files(exercise,extra):
    from ux_bench.release import _manifest,_write
    buf=BytesIO()
    hashes={}
    files={}
    design=plans(exercise,extra)
    exercise,extra=project(exercise,extra,design)
    visits=missions(exercise['tasks']+extra['tasks'])
    prefix='JourneyBench-participants/'
    with ZipFile(buf,'w') as z:
        for t in exercise['tasks']+extra['tasks']:
            tid=t['id']
            if tid in RETIRED:
                continue
            card=participant(exercise,extra,tid)
            card['brief']=participant_brief(design[tid])
            card['exploration']=visits[tid]
            card['access']=exercise['access'][t['access']]
            card['budget']=visits[tid]['timing']+' '+design[tid]['boundary']
            if t['access']=='public':
                card['stop']='查阅完成后继续核对授权后台。完成复查或因权限受限停止，并说明未核项。'
                card['task'].update(title=t['title'],goal=t['goal'])
            card['stop']=visits[tid]['stop']+' '+card['stop']
            for suffix,body in (('.html',page(card)),('.json',json.dumps(card,ensure_ascii=False,indent=2)+'\n')):
                name=tid+suffix
                _write(z,prefix+name,body.encode(),hashes)
                files['cards/'+name]=body
        _manifest(z,prefix,hashes)
    files[CATALOG_PACK]=buf.getvalue()
    return files
