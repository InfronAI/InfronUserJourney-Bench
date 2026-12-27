"""Current-only publications. A reset starts from definitions, never a previous score or film."""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED
import json, os, re
from . import ROOT, REPORT
from .protocol import digest, require
from .acceptance import validate

WORK = ROOT.parent/'work'
ACTIVE = WORK/'active-round.json'
def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def folder():
    if not ACTIVE.is_file():
        return None
    name=read(ACTIVE)['folder']
    require(re.fullmatch('round-[a-zA-Z0-9-]+',name) and not (WORK/name).is_symlink(),'无效的复测目录')
    return WORK/name

def dump(x):
    return json.dumps(x,ensure_ascii=False,indent=2)+'\n'

def check_receipts(requests, rows, begin):
    """One ledger entry per request, including zero-cost errors and shared samples."""
    by_id = {}
    refs = set()
    for item in requests:
        name, ref = item['id'], item.get('ref')
        require(name and name not in by_id, '重复的请求样本')
        require(datetime.fromisoformat(item['at']) >= begin, '拒绝导入旧请求')
        if ref:
            require(ref not in refs, '重复的请求回执')
            refs.add(ref)
        require(not item.get('billMatched') or (ref and item.get('meteredUsd') is not None), '已对账请求缺少回执或金额')
        by_id[name] = item
    fields = ('ref', 'model', 'route', 'at', 'http', 'meteredUsd', 'billMatched')
    for key, result in rows.items():
        used = set()
        for entry in result.get('receipts', []):
            code = entry['id']
            require(code not in used and code in by_id, '用例引用的样本重复或缺失 '+key)
            used.add(code)
            source = by_id[code]
            require(source.get('billMatched') is True and all(source.get(f) == entry.get(f) for f in fields),
                    '用例与本轮账本不一致 '+key)
            source['tasks'] = sorted(set(source.get('tasks', ())) | {key})
        preview = result.get('observations', {}).get('requestPreview')
        if preview:
            from .request_preview import validate_preview
            validate_preview(preview, {name: by_id[name] for name in used})


def assemble_current(base):
    from .build import assemble, scene_catalog, safe, participant_files, materials, ICONS
    from .question_bank import FILENAME
    data,files=assemble(definitions_only=True)
    q=data['faq']['items']
    if 'API01' in q:
        from .request_preview import current_steps
        q['API01']['steps']=current_steps(q['API01']['criteria'])
    plan=read(base/'plan.json')
    begin=datetime.fromisoformat(plan['start'])
    def current(value):
        require(datetime.fromisoformat(value)>=begin,'拒绝导入旧实验')
    def attach(relative):
        file=base/'public'/relative
        require(file.is_file() and (base/'public').resolve() in file.resolve().parents
                and not file.is_symlink() and '..' not in relative and not relative.startswith('/'),'无效的证据路径')
        files[relative]=file
        return file
    data['supplemental'].pop('observations',None)
    for row in q.values():
        row['status']='pending'
        row['updated']=False
    data['actor']=data['supplementActor']={'id':plan['id'],'date':plan['start'][:10],'agent':'JourneyBench'}
    data['qaEvidence']=dict(featureRows=[],extraChecks={},controls={},byTask={})
    report=dict(id=plan['id'],start=plan['start'],checks={},films={},notes=[],requests=[])
    scan=read(base/'checks/pages.json')
    current(scan['at'])
    guides=read(base/'checks/guide.json')
    for doc in guides['docs']:
        current(doc['checkedAt'])
    report['docs']=scan['summary']
    report['site']=list(read(base/'checks/site.json').values())
    for row in report['site']:
        current(row['time'])
    data['guides']=guides
    market=data['faq']['market']
    catalog=base/'private/models.json'
    if catalog.is_file():
        inventory=read(catalog)
        current(inventory['at'])
        market.update(observedAt=inventory['at'],entries=len(inventory['items']),sha256=digest(catalog.read_bytes()))
        for model in market['models'].values():
            model['listed']=model['id'] in inventory['items']
    else:
        market.update(observedAt=plan['start'],entries=0,sha256='')
        for model in market['models'].values():model['listed']=None
    replay=base/'checks/replay.json'
    data['policyTests']={}
    if replay.is_file():
        for key,item in read(replay).items():
            current(item['reviewedAt'])
            require(q[key]['modelPlan']['mode']=='回放' and item['id']==key and
                    [c['expected'] for c in item['assertions']]==q[key]['criteria'],'策略用例已变更')
            data['policyTests'][key]=item
        files['Infron-policy.json']=dump(safe(data['policyTests']))
    data['coverageRun']=dict(audit=dict(cases=plan['audit'],findings=scan['findings']),rows={},films={})
    data['automated']=['ZDR11','G03','B01','B02','M09']
    data['retestCalls']=plan['calls']
    results=dict(total=len(q),product='infron',rows={},films={},events={},receipts={})
    summary=base/'public/observations.json'
    if summary.exists():
        batch=read(summary)
        require(batch['id']==plan['id'],'批次号不匹配')
        report.update({k:batch[k] for k in ['requests','notes','checks','billing','sources','audit'] if k in batch})
        for key,clip in batch.get('films',{}).items():
            current(clip['began'])
            require(digest(attach(clip['movie']).read_bytes())==clip['sha256'],'录像校验失败')
            require(clip['steps'] and all(0<=s['ms']<clip['durationMs'] for s in clip['steps']),'无效的录像时间轴')
            files[clip['record']]=dump(clip)
            report['films'][key]=clip
    for path in sorted((base/'evidence').glob('*.json')):
        row=read(path)
        key=row['id']
        require(key==path.stem and key in q and row['round']==plan['id'],'用例归属错误')
        current(row['reviewedAt'])
        film=row['recording']
        current(film['began'])
        validate(row,q[key])
        require(60000<=film['durationMs']<=180000 and min(film['pages'],film['clicks'])>=20,'录像不满足场景标准')
        for kind,hashkey in [('movie','sha256'),('record','recordSha256')]:
            require(digest(attach(film[kind]).read_bytes())==film[hashkey],'录像或步骤校验失败')
        for step in film['steps']:
            if step.get('image'):attach(step['image'])
        if film.get('poster'):attach(film['poster'])
        results['rows'][key]=row
        q[key]['status']='complete'
        report['checks'].pop(key,None)
    require(len(set(r['recording']['sha256'] for r in results['rows'].values()))==len(results['rows']), '独立录像重复')
    check_receipts(report['requests'], results['rows'], begin)
    for entry in report['checks'].values():
        if entry.get('film'):require(entry['film'] in report['films'],'缺少引用录像')
    data['roundWorkbook']=False
    if (base/'public/Infron-regression.xlsx').is_file() and (base/'public/book-index.json').is_file():
        manifest=read(base/'public/book-index.json')
        if manifest==dict(batch=plan['id'],report=digest(dump(report).encode()),records=digest(dump(results).encode())):
            attach('Infron-regression.xlsx')
            data['roundWorkbook']=True
    data['currentRound']=safe(report)
    data['faqRun']=safe(results)
    files.update(participant_files(materials(read(ROOT/'suite.json')),data['extension']))
    files.update({'icons/'+n:ROOT/'icons'/n for n in ICONS})
    files.update({'catalog.json':dump(scene_catalog(data)),'questions.json':dump(data['faq']),
        'infron-guides.json':dump(guides),'missions.json':dump(data['missions']),FILENAME:dump(data['supplemental']),
        'Infron-doc-audit.json':dump(scan),'Infron-results.json':dump(results),
        'Infron-regression.json':dump(report),'records.json':dump(list(results['rows'].values()))})
    return data,files

def publish(base,output=REPORT,dest=None):
    from .build import build
    data,files=assemble_current(base)
    build(output,compiled=(data,files))
    if dest is not None:
        dest=Path(dest)
        dest.mkdir(parents=True,exist_ok=True)
        from .catalog import CATALOG_PACK
        from .release import CATALOG_SITE
        names=['catalog.json','questions.json','infron-guides.json','Infron-results.json','Infron-regression.json',
               'Infron-doc-audit.json','records.json',CATALOG_PACK]
        names.extend(n for n in ('Infron-regression.xlsx','Infron-policy.json') if n in files)
        for optional in ('Infron-regression.xlsx','Infron-policy.json'):
            if optional not in names:
                for suffix in ('','.sha256'):(dest/(optional+suffix)).unlink(missing_ok=True)
        with TemporaryDirectory(dir=dest) as tmp:
            stage=Path(tmp)
            for name in names:
                (stage/name).write_bytes((output/'gw'/name).read_bytes())
            with ZipFile(stage/CATALOG_SITE,'w',compression=ZIP_DEFLATED,compresslevel=3) as zipfile:
                prefix='JourneyBench-gateway/'
                assets={'index.html':output/'index.html','README.md':ROOT/'OFFLINE.md'}
                assets.update({'gw/'+name:output/'gw'/name for name in files})
                hashes=[]
                for name,file in sorted(assets.items()):
                    raw=file.read_bytes()
                    hashes.append(digest(raw)+'  '+name)
                    zipfile.writestr(prefix+name,raw)
                zipfile.writestr(prefix+'SHA256SUMS','\n'.join(hashes)+'\n')
            with ZipFile(stage/CATALOG_SITE) as z:
                require(z.testzip() is None,'离线包校验失败')
            for name in names+[CATALOG_SITE]:
                (stage/(name+'.sha256')).write_text(digest((stage/name).read_bytes())+'  '+name+'\n')
            for file in stage.iterdir():
                file.replace(dest/file.name)
    return dict(round=data['currentRound']['id'],questions=len(data['faq']['items']),
                records=len(data['faqRun']['rows']),files=len(files))

