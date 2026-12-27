"""Join the documentation review with the independent browser and API evidence."""
from collections import Counter
from datetime import datetime
import json
import re

from .protocol import require

NAME = 'Infron-doc-audit.json'
VERDICTS = {'error':'确认不一致','stale':'内容过时','review':'待核实','match':'本项一致'}


def metrics(audit):
    pages=audit['pages']
    blocks=[b for p in pages for b in p['code']]
    pictures=[f for p in pages for f in p['images']]
    payloads=[d for b in blocks for d in b.get('payloads',[])]
    models={s['value'] for p in pages for s in p['models'] if not s['listed']}
    return dict(pages=len(pages), blocks=len(blocks), languages=dict(Counter(b['lang'] for b in blocks)),
                specs=sum(len(p['specs']) for p in pages), endpoints=len({s for p in pages for s in p['specs']}),
                references=sum(len(p['targets']) for p in pages),
                links=sum(len(p['broken']) for p in pages), brand=sum(f['brand'] for f in pictures),
                images=len(pictures), uniqueImages=len({f['id'] for f in pictures}),
                raster=len({f['id'] for f in pictures if f['ocr']}),
                dashboard=sum(len(p['dashboard']) for p in pages),
                pythonErrors=sum(b['check']=='syntax-error' for b in blocks),
                tsParsed=sum(b.get('parses',False) for b in blocks if b['lang'] in ('ts','typescript')),
                shellParsed=sum(b.get('parses',False) for b in blocks if b['lang'] in ('sh','bash','shellscript')),
                bodies=len(payloads),parsed=sum(d['parsed'] for d in payloads),
                jsonParsed=sum(b['check']=='json' for b in blocks),
                pendingModels=sorted(models),results=dict(Counter(r['status'] for r in audit['findings'])))


def review_rows(data, run):
    if 'audit' not in run:
        return {}
    a=run['audit']
    docs=data['guides']['docs']
    require(a['stats']==metrics(a) and len(a['pages'])==len(docs) and a['schema']['models']>0
            and datetime.fromisoformat(a['observedAt'])>datetime.fromisoformat(a['previousAt']),
            '文档检查汇总与原始测量不符')
    for i,(p,d) in enumerate(zip(a['pages'],docs,strict=True)):
        require(p['id']==i and p['path']==d['path'] and p['title']==d['title'] and
                re.fullmatch('[0-9a-f]{64}',p['sourceSha256']) and
                p['receivedAt']==run['links'][i]['at'], '文档来源不一致 '+str(i))
        for f in p['images']:
            require(f['format'] in ('svg','png','jpeg') and f['line']>0 and
                    re.fullmatch('[0-9a-f]{64}',f['sha256']) and (f['format']=='svg' or
                    f['ocr'] and f['width']>0 and f['height']>0), '缺少图片检查记录')
    cases={c['id']:c for c in a['cases']}
    require(len(cases)==len(a['cases']) and set(cases)=={'C01','C02','C03'} and
            cases.keys()=={k for k in run['films'] if re.fullmatch('C[0-9]+',k)},'文档用例与录制范围不符')
    seen=set()
    for f in a['findings']:
        require(f['key'] not in seen and f['case'] in cases and f['status'] in VERDICTS
                and f['refs'] and all(0<=n<len(docs) for n in f['refs']) and
                all(f.get(k) for k in ('title','actual','expected','fix','proof')),
                '文档检查证据不全')
        seen.add(f['key'])
        film=run['films'][f['case']]
        require(1<=f['step']<=len(film['steps']),'文档步骤不存在')
        if 'target' in f:
            require(0<=f['target']<len(docs),'替代链接无效')
    rows={}
    for k,c in cases.items():
        film=run['films'][k]
        require(film['pages']>=20 and film['clicks']>=20 and 60000<=film['durationMs']<=180000
                and film['task']==k and [x['id'] for x in film['cases']]==[k]
                and all(c.get(f) for f in ('question','role','scenario','accept','process','scope')),
                '文档实测录像或验收信息不完整 '+k)
        for s in film['steps']:
            x=s['obs']
            if 'doc' in x:
                require(x['query']==x['term'].lower() and 0<=x['doc']<len(docs) and
                        s['page'] in ('/docs/'+docs[x['doc']]['path'],
                            {'overview/quickstart':'/docs','llm-apis/api-guides/streaming':'/docs/llm-apis'}.get(docs[x['doc']]['path'])),
                        '文档录像页不匹配 '+s['page'])
            else:
                require(k=='C02' and x['masked'] and s['page'] in x['menu'],'后台检查与录制路径不符')
        results=[f['status'] for f in a['findings'] if f['case']==k]
        require(results,'文档用例缺少结论 '+k)
        status=next(label for status,label in VERDICTS.items() if status in results)
        rows[k]=dict(id=k,area='consistency',question=c['question'],kind='audit',status=status,
                     link='#scenes/consistency/'+k,began=film['began'],movie=film['movie'],record=film['record'],
                     steps=len(film['steps']),ms=0,end=film['durationMs'])
    return rows


def attach(run,assets,folder):
    from .build import safe
    if not (folder/'review.json').is_file():
        return
    extra=safe(json.loads((folder/'review.json').read_text()))
    require(not run['films'].keys() & extra['films'].keys(),'录像重名')
    run['films'].update(extra['films'])
    run['audit']=extra['audit']
    assets[NAME]=json.dumps(run['audit'],ensure_ascii=False,indent=2)+'\n'

