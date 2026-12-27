"""Build a portable report only from reviewed browser records."""
from datetime import datetime
from tempfile import TemporaryDirectory
import json
import subprocess
from pathlib import Path
import re
from urllib.parse import urlsplit

from live_scenarios.portal import save_file, publish_icons, icon_tags, ICONS
from .cards import materials,moderator
from .journeys import plans as journey_plans,link_observations
from .catalog import extension,participant_files
from .flows import project
from .experiment_media import select_recordings
from .exploration import publish_visits

from . import ROOT, STUDY, REPORT
from .protocol import (require, content, load, load_suite, digest, unique,
                       SECRETS, validate_products)


def read(path):
    return json.loads(load(path))


def safe(source):
    # Literal placeholders in the observed documentation examples are not credentials.
    scanned=content(source).replace('"api_key=os.environ"','""').replace(r'"api_key=\"<API_KEY>\""','""')
    require(not SECRETS.search(scanned), '结果中含个人信息或敏感字段')
    return source


def visible_url(url,product):
    u=urlsplit(url)
    require(u.scheme=='https' and 'https://'+u.netloc in product['origins'] and not u.query
        and re.fullmatch(r'/[a-zA-Z0-9_.:/&~-]*',u.path)
        and (not u.fragment or re.fullmatch(r'[A-Za-z0-9-]{1,65}',u.fragment))
        and (u.path.startswith('/docs/') or not re.search(
        r'/(?:dashboard|account|workspaces|auth|login|sign[-_]?(?:in|up)|settings|chat|activity|invite|credits|console|app|payment|billing-portal|org_[^/]*)(?:/|$)',u.path,re.I)), '非公开站点或未知页面')
    return url


def plain_file(path):
    require(path.is_file() and not path.is_symlink(),'来源不是普通文件 '+path.name)
    return path


def dashboard_evidence(suite,expanded):
    """Verify fresh recordings against the task and the actual seven-step test design."""
    root=STUDY.parent/'gateway-infron/dashboard'
    manifest=safe(read(plain_file(root/'review.json')))
    actor=manifest['actor']
    designs=journey_plans(suite,expanded)
    suite,expanded=project(suite,expanded,designs)
    tasks=unique(suite['tasks']+expanded['tasks'])
    runs,files={},{}
    for key,review in manifest['reviews'].items():
        require(key in tasks and digest(content(tasks[key]).encode())==review['taskHash'],
                '后台实测题面发生变化 '+key)
        folder=root/key
        prefix='console/infron/'+key+'/'
        require(not folder.is_symlink() and folder.resolve().parent==root.resolve(),'录像目录无效')
        def asset(name):
            path=plain_file(folder/name)
            files[prefix+name]=path
            return path
        document=asset(key+'.json')
        require(digest(document.read_bytes())==review['recordHash'],'后台实测与审阅版本不一致 '+key)
        rec=safe(read(document))
        require((rec['id'],rec['site'],rec['redaction'])==(key,'infron','account-masked'),
                '实测归属或脱敏不符')
        require(digest(asset(key+'.mp4').read_bytes())==rec['sha256'],'实测录像摘要不符')
        steps=rec['steps']
        duration=rec['video']['duration_ms']
        refs=review['refs']
        require(len(refs)==len(tasks[key]['criteria']) and
                all(type(n) is int and abs(n)<=len(steps) for n in refs) and
                review['friction'] and all(1<=item['step']<=len(steps) and item['detail'].strip()
                    and item['fix'].strip() for item in review['friction']),'实测判据或建议缺少步骤')
        index=[]
        for i,s in enumerate(steps,1):
            h=s['frame']
            until=steps[i]['ms'] if i<len(steps) else duration
            require(s['seq']==i and 0<=s['ms']<=s['still']<until and
                    re.fullmatch('[0-9a-f]{64}',h) and digest(asset(h+'.jpg').read_bytes())==h,
                    '实测原帧或时间轴不符')
            index.append(dict(id=i,frame_ms=s['still'],sha256=h))
        require(read(asset('steps.json'))==index and digest(asset(key+'.jpg').read_bytes()) in
                {s['frame'] for s in steps},'实测步骤或封面不是已核验的原帧')
        segments=rec['segments']
        require(rec['began']==segments[0]['began'] and segments[0]['start']==0 and
                all(0<=p['start']<duration for p in segments),'实测分段时间不符')
        verification=rec.get('verification')
        require(verification and rec.get('backend',{}).get('evidence') and rec['backend']['kind'] in
                {'dashboard','billing-log','catalog','isolated'}, '缺少可核验的后台记录 '+key)
        if verification:
            require(verification['journeyHash']==digest(content(designs[key]).encode()) and
                    len(verification['steps'])==7 and
                    all(x['name']==stage['name'] and x['source'] in
                        ('现场','本地','回执','部分','受限') and x['result'].strip() and
                        (x.get('step') is None or 1<=x['step']<=len(steps))
                        for x,stage in zip(verification['steps'],designs[key]['steps'])),
                    '复测内容与任务流程或录像不匹配 '+key)
        clip=dict(task=key,product='infron',actor=actor,mode=review['mode'],label=review.get('label','后台实测'),
                  began=rec['began'],state='done' if all(n>0 for n in refs) else 'partial',
                  observation=review['observation'],limit=review['limit'],refs=refs,
                  friction=review['friction'],steps=steps,step_count=len(steps),duration=duration,
                  actions=rec.get('actions'),browser=actor['browser'],captureNote=rec['captureNote'],
                  segments=segments,backend=rec['backend'],measurements=rec['measurements'],sha256=rec['sha256'],
                  record_sha256=review['recordHash'],record=prefix+key+'.json',mediaDir=prefix,
                  poster=prefix+key+'.jpg',frames=prefix+'steps.json',movie=prefix+key+'.mp4')
        if review.get('incident'):
            clip['incident']=review['incident']
        if verification:
            clip['verification']=verification
            if any(step['source'] in ('部分','受限') for step in verification['steps']):
                clip['state']='partial'
        runs[key]={'infron':clip}
    return runs,files


def assemble(study=STUDY, *, definitions_only=False):
    lock=read(study/'freeze.json')
    suite=load_suite(ROOT/'suite.json',lock)
    actor=safe(read(study/'execution.json'))
    products=validate_products(safe(read(ROOT/'products.json')))
    sites=lock['products']
    require(set(products)==set(sites) and len(sites)==len(products),'站点映射不符')
    exercise=materials(suite)
    candidates=safe(read(ROOT/'candidate-products.json'))
    from .simulator import playground
    from .connections import pattern
    expanded=safe(extension(suite))
    if definitions_only:
        runs,selected={},{}
    else:
        dashboard,assets=dashboard_evidence(suite,expanded)
        runs,selected=select_recordings([dashboard],assets)
    designs=journey_plans(suite,expanded)
    suite,expanded=project(suite,expanded,designs)
    expanded['playground']=safe(playground())
    expanded['diagnostics']={'rubric':expanded['diagnostics']['rubric']}
    expanded['notes']={key:expanded['notes'][key] for key in ('guides','mediaReviewed')}
    for key in ('base','status'):
        expanded.pop(key,None)
    data={
        'suite':suite,'extension':expanded,'freeze':{'products':sites},
        'journeys':designs,
        'actor':actor,'supplementActor':actor,'products':products,
        'candidates':{'products':[{k:p[k] for k in ('id','name')} for p in candidates['products']]},
        'providerDefaults':{site:pattern('codex',site) for site in sites},
        'runs':runs,'findings':{},
        'practice':exercise['practice'],'moderator':moderator(exercise)
    }
    if definitions_only:
        from .exploration import missions
        data['missions']=missions(suite['tasks']+expanded['tasks'])
        data['explorations']={}
    else:
        publish_visits(data,selected)
    from .question_bank import question_bank
    data['faq'], data['supplemental'] = question_bank(suite['tasks']+expanded['tasks'], designs, data['missions'], suite['roles'])
    return data,selected


def render(data):
    html=load(ROOT/'index.html')
    css=load(ROOT/'style.css')+'\n'+load(ROOT/'workspace.css')
    js='\n'.join(load(ROOT/n) for n in ('icons.js','viewer.js','journeys.js','catalog.js','connections.js','model-examples.js','simulator.js','compare.js','player.js','experiments.js','records.js','faq_run.js','blackbox.js','guide_audit.js','coverage_run.js','doc_review.js','retest.js','method.js','current_round.js','events.js'))
    body=content(data).replace('&',r'\u0026').replace('<',r'\u003c').replace('>',r'\u003e')
    return (html.replace('__ICONS__',icon_tags('gw/icons/')).replace('/*BENCH_CSS*/',css)
            .replace('/*BENCH_JS*/',js).replace('__BENCH_DATA__',body))


def write_assets(out,assets):
    for name,item in assets.items():
        dest=out/name
        if isinstance(item,Path) and dest.is_file() and not dest.is_symlink() and digest(item.read_bytes())==digest(dest.read_bytes()):
            continue
        save_file(dest,item)


def scene_catalog(data,*,with_plans=True):
    suite,extra=data['suite'],data['extension']
    tasks=suite['tasks']+extra['tasks']
    return {
        'format':'journeybench-catalog',
        **{k:suite[k] for k in ('roles','phases','entries','lanes','access','devices','fixtures','controls')},
        'tracks':{**suite['tracks'],**extra['tracks']},
        'scenes':suite['scenes']+extra['scenes'],
        'tasks':[{**t,'journey':data['journeys'][t['id']]} for t in tasks] if with_plans else tasks
    }


def api_evidence(data,catalog):
    """Link metered calls to their reviewed steps without treating a replay as a new charge."""
    folder=ROOT.parent/'studies/gateway-infron/results'
    runs=data['runs']
    hashes={line[66:]:line[:64] for line in load(folder/'SHA256SUMS').splitlines()}
    files={}
    for name in ('Infron-Live.json','Infron-Live.xlsx','Infron-120.json','Infron-120.xlsx'):
        raw=plain_file(folder/name).read_bytes()
        require(digest(raw)==hashes.get(name),'接口实测文件摘要不符 '+name)
        files[name]=raw
    live=safe(json.loads(files['Infron-Live.json']))
    study=safe(json.loads(files['Infron-120.json']))
    require(study['journeyCatalogSha256']==digest(catalog.encode()) and
            unique(study['rows']).keys()==data['journeys'].keys(),'复测清单与任务流程不匹配')
    for row in study['rows']:
        clip=runs.get(row['id'],{}).get(live['subjectId'])
        if clip and clip.get('verification'):
            diag=row['diagnostics']
            require(diag.get('verification')==clip['verification'] and
                    diag['movieSha256']==clip['sha256'] and diag['recordSha256']==clip['record_sha256'],
                    '复测清单与录像批次不匹配 '+row['id'])
    original=json.dumps(scene_catalog(data,with_plans=False),ensure_ascii=False,indent=2)+'\n'
    require(digest(original.encode())==live['catalogSha256'],'实测时的题面与基础任务不符')
    data['qaEvidence']=safe(link_observations(live,study,runs,data['journeys']))
    from .trace_audit import reconcile,verify_features
    reconcile(live,study,runs)
    verify_features(study,live,data['journeys'])
    data['qaEvidence']['extraChecks']=study['extraChecks']
    data['qaEvidence']['featureCounts']=study['featureIndex']['counts']
    data['qaEvidence']['featureRows']=[r for r in study['featureIndex']['rows'] if r['task']]
    data['qaEvidence']['coverage']=study['coverage']
    data['qaEvidence']['areas']=study['areas']
    data['qaEvidence']['budget']=live['budget']
    data['qaEvidence']['blocked']={r['id']:{field:r[field] for field in ('method','evidence','scope')}
        for r in study['rows'] if r['status']=='验证受限'}
    # Keep the exact tested definition fingerprint alongside the enriched delivery catalog.
    live['testedCatalogSha256']=live['catalogSha256']
    live['catalogSha256']=digest(catalog.encode())
    files['Infron-Live.json']=(json.dumps(live,ensure_ascii=False,indent=2)+'\n').encode()
    require(live['subjectId']=='infron' and live['totals']['calls']==len(live['rows']),
            '接口实测数据未对齐')
    links={}
    for row in live['rows']:
        steps={}
        for evidence in row.get('videoEvidence',[]):
            key,n=evidence['taskId'],evidence['step']
            clip=runs.get(key,{}).get(live['subjectId'])
            require(clip and clip.get('measurements') and key in row['tasks'] and
                    type(n) is int and 1<=n<=len(clip['steps']) and
                    evidence['link']==f"#records/all/{key}/{clip['actor']['id']}/{clip['product']}/{n}",
                    '请求与实测录像步骤不对应')
            steps.setdefault(key,[]).append(n)
        for key,seq in steps.items():
            calls=links.setdefault(key,{})
            require(row['id'] not in calls and len(seq)==len(set(seq)) and
                    row['billing']['matched'] and row['billing']['meteredUsd']==row['costUsd'],
                    '请求重复或费用未核对')
            calls[row['id']]=dict(http=row['http'],costUsd=row['costUsd'],status=row['status'],steps=seq)
    for key,calls in links.items():
        runs[key][live['subjectId']]['requests']=calls
    return files


def report_files(data,media):
    assets=dict(media)
    exercise=materials(read(ROOT/'suite.json'))
    assets.update(participant_files(exercise,data['extension']))
    assets['catalog.json']=json.dumps(scene_catalog(data),ensure_ascii=False,indent=2)+'\n'
    from .question_bank import FILENAME
    from .guide_audit import NAME as GUIDE_NAME, load_audit
    data['guides']=load_audit(data['faq']['items'])
    assets[GUIDE_NAME]=json.dumps(data['guides'],ensure_ascii=False,indent=2)+'\n'
    assets['questions.json']=json.dumps(data['faq'],ensure_ascii=False,indent=2)+'\n'
    assets[FILENAME]=json.dumps(data['supplemental'],ensure_ascii=False,indent=2)+'\n'
    assets.update({'icons/'+n:ROOT/'icons'/n for n in ICONS})
    assets.update(api_evidence(data,assets['catalog.json']))
    from .regression import include
    include(data,assets)
    from . import faq_run
    faq_run.include(data,assets)
    from . import supplement
    supplement.include(data,assets)
    if 'faqRun' in data:
        from .results import publish
        publish(data,assets)
        return assets
    result=subprocess.run(['node',str(ROOT/'records-export.mjs')],input=content(data),
                          encoding='utf-8',stdout=subprocess.PIPE,check=True,timeout=60)
    rows=safe(json.loads(result.stdout))
    require(len(rows)==sum(map(len,data['runs'].values())) and
            all(r['suggestions'] and r['media']['movie'] in media for r in rows),'录像与建议未对齐')
    data['records_file']='records.json'
    assets['records.json']=result.stdout
    data['api_evidence']={'json':'Infron-Live.json','book':'Infron-Live.xlsx'}
    data['infron_review']={'json':'Infron-120.json','book':'Infron-120.xlsx'}
    return assets


def build(out=REPORT,*,compiled=None):
    out=Path(out).resolve()
    if compiled is None and out==REPORT.resolve():
        from .current_round import folder, publish
        active=folder()
        if active:return publish(active,out)
    if compiled is None:
        data,media=assemble()
        assets=report_files(data,media)
    else:
        data,assets=compiled
    html=render(data)
    out.mkdir(exist_ok=True,parents=True)
    if not (out/'favicon.ico').exists():
        publish_icons(out)
    target=out/'gw'
    require(not target.is_symlink() and (not target.exists() or
            ((target/'catalog.json').is_file() and (out/'index.html').is_file())),
            '输出目录含有未知文件，请另选空目录')
    # Replace the generated tree as a unit so a removed recording cannot survive a rebuild.
    with TemporaryDirectory(dir=out.parent,prefix='.journey-build-') as temp:
        stage=Path(temp)
        write_assets(stage/'gw',assets)
        save_file(stage/'index.html',html)
        if target.exists():
            target.rename(stage/'prior')
        try:
            (stage/'gw').rename(target)
            (stage/'index.html').replace(out/'index.html')
        except OSError:
            if target.exists():
                target.rename(stage/'failed')
            if (stage/'prior').exists():
                (stage/'prior').rename(target)
            raise
    return html
