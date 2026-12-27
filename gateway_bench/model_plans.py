"""Stage-level model requirements. Keep selection targets separate from run evidence."""
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import unquote, urljoin, urlsplit

from . import ROOT
from .protocol import SECRETS, content, digest, load, require

MARKET='https://infron.ai/models'
SNAPSHOT=ROOT.parent/'studies/gateway-infron/model-listing.json'
MODES={'调用','目录','回执','无需模型','回放'}


def url(model_id):
    return MARKET+'/'+model_id.replace(':','%3A')


def snapshot(path):
    """Extract only the selected entries from a saved public directory, never user or account data."""
    class Links(HTMLParser):
        def __init__(self):
            super().__init__()
            self.found=set()
        def handle_starttag(self,tag,attrs):
            if tag!='a':return
            page=urlsplit(urljoin(MARKET,dict(attrs).get('href') or ''))
            if page.scheme=='https' and page.netloc=='infron.ai' and page.path.startswith('/models/'):
                self.found.add(unquote(page.path[len('/models/'):]).strip('/'))
    parser=Links()
    raw=path.read_bytes()
    parser.feed(raw.decode())
    parser.close()
    require(parser.found,'未找到公开模型目录')
    library=json.loads(load(ROOT/'model_requirements.json'))['library']
    return dict(source=MARKET,observedAt=datetime.fromtimestamp(path.stat().st_mtime,timezone.utc).isoformat(timespec='seconds'),
                sha256=digest(raw),entries=len(parser.found),
                listed={m['id']:m['id'] in parser.found for m in library.values()})


def requirements(spec=None):
    """A minimum applies to the models in one step, never to unrelated steps."""
    spec=json.loads(load(ROOT/'model_requirements.json')) if spec is None else spec
    require(not SECRETS.search(content(spec)),'模型需求含敏感字段')
    models=spec['library']
    ids={m['id'] for m in models.values()}
    require(len(ids)==len(models)==len({m['name'] for m in models.values()}) and
            all(m['name'] and re.fullmatch(r'[a-z0-9-]+/[a-z0-9][a-z0-9.-]*(?:/[a-z0-9-]+|:free)?',m['id'])
                for m in models.values()),'模型名称或目录标识无效')
    listing=json.loads(load(SNAPSHOT))
    require(listing['source']==MARKET and set(listing['listed'])==ids and
            re.fullmatch('[a-f0-9]{64}',listing['sha256']) and
            all(isinstance(v,bool) for v in listing['listed'].values()),'模型清单与目录快照不一致')
    plans={}
    used=set()
    for group in spec['groups']:
        aliases=group['models']
        minimum=group['minimum']
        mode=group['mode']
        require(group['cases'] and group['stage'] and group['check'] and group['kind'] and mode in MODES
                and len(set(aliases))==len(aliases) and set(aliases)<=models.keys()
                and type(minimum) is int and 0<=minimum<=len(aliases)
                and (not aliases)==(minimum==0)==(mode in ('回放','无需模型')),
                '模型选项、数量或验收说明无效 '+str(group['cases']))
        used.update(aliases)
        choices=[models[n] for n in aliases]
        step={k:group[k] for k in ('stage','kind','minimum','check')}
        step['options']=[m['name'] for m in choices]
        for key in group['cases']:
            p=plans.setdefault(key,dict(modelPlan=dict(mode=mode,steps=[]),candidates={}))
            stages=p['modelPlan']['steps']
            require(mode==p['modelPlan']['mode'] and not any(s['stage']==step['stage'] for s in stages),
                    '重复或冲突的模型需求 '+key)
            stages.append(step)
            p['candidates'].update({m['name']:url(m['id']) for m in choices})
    require(used==models.keys(),'存在未引用的模型')
    for item in plans.values():
        item['models']='、'.join(dict.fromkeys(s['kind'] for s in item['modelPlan']['steps']))
    return plans,dict(source=MARKET,observedAt=listing['observedAt'],entries=listing['entries'],
        sha256=listing['sha256'],models={m['name']:dict(id=m['id'],listed=listing['listed'][m['id']]) for m in models.values()})


def attach(items):
    plans,market=requirements()
    require(plans.keys()==items.keys(),'模型需求缺少或多出题号 '+str(plans.keys()^items.keys()))
    for key,row in items.items():
        if not row.get('industry'):
            row.update(plans[key])
    return market


def strip_for_archive(catalog):
    """Verify this entire, separately compiled layer before comparing original plan hashes."""
    plans,market=requirements()
    require(catalog.pop('market')==market and plans.keys()==catalog['items'].keys(),'模型范围不一致')
    for key,row in catalog['items'].items():
        if not row.get('industry'):
            require(all(row.pop(name,None)==value for name,value in plans[key].items()),'模型计划不一致 '+key)


def matrix(faq):
    """One line per candidate, with exact model identifiers for filtering in spreadsheets."""
    listing=faq['market']['models']
    topics={g['id']:g['name'] for g in faq['groups']}
    for key,row in faq['items'].items():
        industry=faq['industries'].get(row.get('industry'),{}).get('name','通用')
        plan=row['modelPlan']
        for step in plan['steps']:
            for label in step['options'] or [None]:
                obj=listing.get(label,{})
                yield [key,industry,topics[row['group']],row['question'],plan['mode'],step['stage'],step['kind'],
                       step['minimum'],len(step['options']),label,obj.get('id'),
                       ('已收录' if obj['listed'] else '未收录') if obj else None,step['check'],
                       row['candidates'].get(label),row['link']]


HEADERS=['题号','行业','功能分类','问题','核验方式','任务环节','模型能力','本环节最少数量','本环节候选数',
         '模型名称','目录标识','公开目录','本环节判据','模型页面','用例入口']
WIDTHS=[12,16,22,44,14,23,23,15,15,31,49,13,63,74,24]

if __name__=='__main__':
    import sys
    data=snapshot(Path(sys.argv[1]))
    SNAPSHOT.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
