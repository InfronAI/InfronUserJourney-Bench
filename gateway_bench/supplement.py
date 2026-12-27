"""Keep later browser observations separate from the original transaction receipts."""
from datetime import datetime
from decimal import Decimal
import json
import re

from . import ROOT
from .guide_audit import LABELS, ERROR_LABELS
from .protocol import digest, require

FOLDER = ROOT.parent / 'studies/gateway-infron/supplement'
NAME = 'Infron-coverage.json'
# GitBook routes the first page in these sections through their root.
DOC_ROUTES = {
    'overview/quickstart':'/docs',
    'models-and-providers-apis/sandbox-api/request-preview':'/docs/models-and-providers-apis',
    'confidential-ai/overview':'/docs/confidential-ai',
}


def check_film(key, film, folder):
    require(re.fullmatch(r'[A-Z]+\d+', key) and film['task'] == key, '无效的录像编号')
    prefix = f'supplement/{key}/'
    require(all(film[field] == prefix+key+ext for field,ext in
                [('movie','.mp4'),('record','.json'),('poster','.jpg')]), '录像路径错误 '+key)
    files = {}

    def add(suffix, sha=None):
        path = folder/key/suffix
        require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(folder.resolve())
                and path.stat().st_size and (not sha or digest(path.read_bytes())==sha), '素材无效 '+suffix)
        files[prefix+suffix] = path
        return path

    add(key+'.mp4',film['sha256'])
    source=json.loads(add(key+'.json',film['recordSha256']).read_text())
    poster=digest(add(key+'.jpg').read_bytes())
    stills=json.loads(add('steps.json').read_text())
    steps=film['steps']
    span=film['durationMs']
    require(source['id']==key and source['sha256']==film['sha256'] and source['steps']==steps and
            source['video']['duration_ms']==span and source['segments']==film['segments'] and
            source.get('cases')==film.get('cases') and source.get('matched')==film.get('matched') and
            source['began']==film['began'] and datetime.fromisoformat(film['began']).tzinfo and
            span>0 and abs(sum(s['source_ms'] for s in film['segments'])-span)<=42*len(film['segments'])
            and steps and poster in {s['frame'] for s in steps}, '录像摘要与采集记录不符 '+key)
    require(film['pages']==len({s['page'] for s in steps}) and
            film['clicks']==sum(len(s['clicks']) for s in steps), '页面或操作计数不符 '+key)
    for i,(s,frame) in enumerate(zip(steps,stills,strict=True)):
        end=steps[i+1]['ms'] if i+1<len(steps) else span
        require(s['seq']==i+1 and s['label'] and re.fullmatch(r'/(?:console/chat-completions|(?:docs|dashboard|models)(?:/[a-zA-Z0-9./_-]+)?)',s['page'])
                and 0<=s['ms']<=s['ready']<=s['still']<end and
                all(s['ms']<=n<=s['ready'] for n in s['clicks']) and
                re.fullmatch(r'[0-9a-f]{64}',s['frame']) and
                frame==dict(id=i+1,frame_ms=s['still'],sha256=s['frame']), '步骤与原帧不符 '+key)
        add(s['frame']+'.jpg',s['frame'])
    return files


def index(data, run):
    rows={}
    films=run['films']
    faq=data['faqRun']['rows']
    guides=data['guides']
    cases={c['id']:c for c in guides['cases']}
    groups={g['id']:g for g in guides['groups']}
    chapters={}
    if 'live' in run:
        live=run['live']
        total=sum(Decimal(e['charged']) for e in live['rows'])
        require({'LIVE01','LOG01'}<=set(films) and len({r['ref'] for r in live['rows']})==len(live['rows'])==8
                and 0<=total==Decimal(live['charged'])==Decimal(live['delta'])<=Decimal(live['cap'])==Decimal('0.005')
                and datetime.fromisoformat(live['clearedAt'])>=datetime.fromisoformat(live['ended']),
                '补测费用、回执或清理记录不一致')
        for r in live['rows']:
            model=r['input']['model']
            require(r['route']=='chat/completions' and model==r['model']=='openai/gpt-4.1-mini'
                    and r['passed']==all(r['checks'].values()) and r['log']['matches']==1 and r['log']['exact']
                    and Decimal(r['log']['price'])==Decimal(r['charged']) and 0<=Decimal(r['charged'])<=Decimal('.0005')
                    and datetime.fromisoformat(r['at'])<=datetime.fromisoformat(r['checkedAt'])<=datetime.fromisoformat(r['log']['at']),
                    '实调回执不一致 '+r['id'])
    original=data['faqRun']['events']
    require(run['receipts'].keys()==original.keys(), '请求回查范围与批次不符')
    for key,receipt in run['receipts'].items():
        event=original[key]
        require(receipt['id']==key and receipt['ref']==event['ref'] and
                datetime.fromisoformat(receipt['at'])>=datetime.fromisoformat(event['at']), '请求回查标识失配')
        if receipt.get('matched'):
            require(receipt['http']==200 and receipt.get('sameRequest') and receipt.get('sameUsage')
                    and Decimal(receipt['billed'])==Decimal(str(event['meteredUsd'])) and
                    all(receipt.get(field)==event['log_'+field] for field in ('prompt_tokens','completion_tokens')
                        if event.get('log_'+field) is not None), '回查金额或用量不符 '+key)
        if 'expected' in receipt:
            price=data['faqRun']['prices'][key]
            expected=(Decimal(price['inputPrice'])*price['input']+Decimal(price['outputPrice'])*price['output'])/10**6
            require(expected.quantize(Decimal('.000001'))==Decimal(receipt['expected']) and
                    Decimal(receipt['billed'])-Decimal(receipt['expected'])==Decimal(receipt['delta']),
                    '费用复核不符 '+key)
    for key,ref in run.get('related',{}).items():
        steps=faq[ref['task']]['recording']['steps']
        require(1<=ref['step']<=len(steps) and steps[ref['step']-1]['label']==ref['label'], '关联录像与步骤不符 '+key)
    for probe in run.get('probes',{}).values():
        require(probe['source']=='GET /v1/models' and datetime.fromisoformat(probe['at']).tzinfo and
                isinstance(probe['count'],int) and probe['count']>=0 and probe['limit'] and probe['measure'],
                '模型目录测量项不完整')
    if run.get('catalog'):
        z=run['catalog']
        require(z['url']=='https://infron.ai/models/'+z['model'] and z['model']==faq['ZDR11']['nodeReview']['target']
                and len(z['samples'])>=2 and z['samples'][-1]['at']==z['at'] and
                all(datetime.fromisoformat(r['at']).tzinfo and r['nodes'] and
                    re.fullmatch('[0-9a-f]{64}',r['htmlSha256']) for r in z['samples']), '目录检查缺失')
    require(len(run['links'])==len(guides['docs']), '文档检查数不符')
    for i,(item,d) in enumerate(zip(run['links'],guides['docs'],strict=True)):
        require(item['id']==i and item['ok'] and item['matched'] and item['code']=='200' and
                item['sha256']==d['sha256'] and datetime.fromisoformat(item['at']).tzinfo,
                '文档原文、标题或请求状态不符')
    from .doc_review import review_rows
    reviews=review_rows(data,run)
    for key,film in films.items():
        if key in reviews:
            continue
        if key in faq:
            require(not faq[key].get('recording') and film['supplement'] and
                    60000<=film['durationMs']<=180000 and film['pages']>=20 and film['clicks']>=20
                    and all(any(s['page'].startswith(u) for s in film['steps']) for u in ['/dashboard','/docs']),
                    '主用例补录不完整 '+key)
            continue
        if key in ('LIVE01','LOG01'):
            calls=run['live']['rows']
            require([r['id'] for r in calls]==[ch['id'] for ch in film['cases']], '调用录像与回执未对齐')
            field='case' if key=='LIVE01' else 'sample'
            for r,ch in zip(calls,film['cases'],strict=True):
                steps=[s for s in film['steps'] if s.get(field)==r['id']]
                require(len(steps)>=2 and 0<=steps[0]['ms']<=ch['ms']<steps[-1]['still']<ch['end']<=film['durationMs'],
                        '回执未对应完整操作 '+r['id'])
                if key=='LOG01':
                    require(steps[0]['ref']==r['ref'] and steps[0]['billMatched'] and steps[1]['exact'],
                            '后台录像与回执不一致')
            continue
        if key=='MODEL01':
            sample,=film['cases']
            require(sample['id']=='ZDR11' and len(film['steps'])==4 and
                    all(s['page']=='/models/'+run['catalog']['model'] for s in film['steps']) and
                    [n['name'] for n in sample['rows']]==['Azure','OpenAI'], '缺少模型页复核步骤')
            continue
        require(key.startswith('DOC') and film['cases'], '无匹配用例的录像 '+key)
        for j,item in enumerate(film['cases']):
            k=item['id']
            require(k not in chapters and k in cases, '重复或无对应文档用例 '+k)
            c=cases[k]
            doc=item['doc']
            path=guides['docs'][doc]['path']
            pair=film['steps'][2*j:2*j+2]
            expected=DOC_ROUTES.get(path,'/docs/'+path)
            require(doc in c['refs'] and item['hits']==c['hits'] and item['keyword']==c['query'] and
                    len(pair)==2 and pair[0]['ms']==(item['ms'] if j else 0) and
                    0<=item['ms']<=pair[0]['ready']<pair[1]['ms']<pair[1]['still']<item['end']<=film['durationMs']
                    and all(s['case']==k and s['page']==expected and s['clicks'] for s in pair)
                    and item['count']>=0 and item['otherCount']>=0 and
                    (not j or film['cases'][j-1]['end']<=item['ms']), '检索章节与用例不符 '+k)
            chapters[k]=dict(item,film=key,first=2*j+1)
        require(len(film['steps'])==len(film['cases'])*2, '未归属的检索步骤')
    for k,r in faq.items():
        film=r.get('recording') or films.get(k) or data['explorations'].get(k)
        require(film and film.get('steps') and r['checks'], '缺少核验步骤或回放 '+k)
        kind='review' if r.get('recording') else 'walk' if k in films else 'previous'
        rows[k]=dict(id=k,question=r['question'],area='faq',kind=kind,status=r['status'],link=r['link'],
                     began=film['began'],movie=film['movie'],record=film['record'],steps=len(film['steps']),
                     ms=0,end=film.get('durationMs') or film['duration'],reviewedAt=r['reviewedAt'])
    require(chapters.keys()==cases.keys() and not cases.keys() & rows.keys(), '文档录像未全部对齐')
    for k,c in cases.items():
        g=groups[c['group']]
        ch=chapters[k]
        film=films[ch['film']]
        labels=ERROR_LABELS if g['area']=='errors' else LABELS
        rows[k]=dict(id=k,area=g['area'],question=c['question'],kind='document',status=labels[c['status']],
                     link='#scenes/'+g['area']+'/'+k,began=film['began'],movie=film['movie'],record=film['record'],
                     steps=2,ms=ch['ms'],end=ch['end'],chapter=ch,task=c['task'])
    require(not rows.keys() & reviews.keys(), '文档检查编号重复')
    rows.update(reviews)
    return rows


def include(data,assets,folder=FOLDER):
    if 'faqRun' not in data or not folder.is_dir():
        return
    from .build import safe
    run=safe(json.loads((folder/'index.json').read_text()))
    from .doc_review import attach
    attach(run,assets,folder)
    for key,film in run['films'].items():
        assets.update(check_film(key,film,folder))
    run['rows']=index(data,run)
    require((set(run.get('related',{})) | set(run.get('probes',{}))) <=
            {c['id'] for c in data['guides']['cases']}, '实测证据未对应功能项')
    data['coverageRun']=run
    assets[NAME]=json.dumps(run,ensure_ascii=False,indent=2)+'\n'

