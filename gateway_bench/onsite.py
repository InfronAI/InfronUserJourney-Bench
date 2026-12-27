"""Validate isolated field notes independently of the baseline and of public recordings."""
from datetime import datetime
import json
import re

from . import ROOT
from .protocol import require, content, digest, SECRETS
from .retests import ROUNDS

TRACES={
    'T01':{'A-logs-status','A-logs','G03-detail','G11-detail','T01-key-preview','T01-security',
           'T03-preview','T03-cancel','T03-restored'},
    'T03':{'A-logs-status','A-logs','G03-detail','G11-detail','A-policy','T03-preview','T03-cancel',
           'A-policy-reloaded','T03-restored'},
    'T05':{'pair-before','member-invite','member-sent','member-identity','member-scope',
           'member-logs','member-exit','pair-cleanup'},
}


def validate(book,lock,tasks,events=None):
    """Record only visible evidence. An access limitation must not become a product-wide verdict."""
    from .trials import encoded
    require(set(book)=={'scope','revision','sha256','run','cases'} and
            book['scope']=='isolated-observations' and book['revision']=='2.1' and
            book['sha256']==lock['sha256'] and book['run']==ROUNDS[1][0],'现场记录与批次不符')
    require(not SECRETS.search(content(book)) and not re.search(r'@|://|/Users/|ticket=|(?:org|user|sess)_',content(book),re.I),
            '现场记录包含私人信息')
    rows=book['cases']
    require({'T01','T03'}<=rows.keys()<=TRACES.keys(),'现场任务范围不符')
    minimum=datetime.fromisoformat(lock['frozen_at'])
    projection={}
    for tid,r in rows.items():
        require(set(r)=={'id','site','workspace','marks','checks','summary','limits','related','receipts','at'}
                and r['id']==tid and r['site']=='requesty' and r['workspace']=='JB-20261220-R2-A'
                and tasks[tid]['access']==('pair' if tid=='T05' else 'change'),'现场任务或测试范围不符')
        require(re.fullmatch(r'[+~?]{3}',r['marks']) and len(r['checks'])==len(set(r['checks']))==3 and
                all(isinstance(v,str) and v.strip() for v in [*r['checks'],r['summary'],r['limits']]),
                '核验结论或限制缺失')
        require(1<=len(r['related'])<=6 and len(set(r['related']))==len(r['related']) and
                all(k in tasks or k in ('G03','G11','G23','G26','G27','X05') for k in r['related'])
                and tid not in r['related'],'现场记录题号无效')
        evidence=r['receipts']
        names={ref['name'] for ref in evidence}
        require(len(names)==len(evidence) and {'requesty-'+k for k in TRACES[tid]}<=names,
                '现场回执不完整或重复')
        times=[]
        for ref in evidence:
            require(set(ref)=={'name','sha256','at'} and re.fullmatch(r'requesty-[a-zA-Z0-9-]+',ref['name'])
                    and re.fullmatch(r'[a-f0-9]{64}',ref['sha256']),'现场回执格式无效')
            at=datetime.fromisoformat(ref['at'])
            require(at.utcoffset() is not None and at>=minimum,'现场回执早于冻结或缺少时区')
            times.append(at)
            if events is not None:
                key='workspaces/'+ref['name']+'.json'
                record=events.get(key,{})
                fact=record.get('fields',{})
                require(record.get('name')==key and record.get('sha256')==ref['sha256']
                        and fact.get('id')==ref['name'] and fact.get('at')==ref['at']
                        and fact.get('workspace',r['workspace'])==r['workspace'],
                        '现场回执与双站记录不符')
        require(times==sorted(times) and r['at']==evidence[-1]['at'],'现场回执顺序或时间不符')
        projection[tid]={**r,'source':book['run'],'material':encoded(tasks[tid])}
    return projection


def released_events(folder=None):
    """Work from the portable study alone, or require a matching R2 ledger when present."""
    if folder is None:
        folder=ROOT.parent/'work'/'private-evidence'/'JourneyBench-20261220-R2-Codex-GPT63-xhigh'
    if not folder.exists():return None
    ledger=folder/'receipts.json'
    manifest=folder/'manifest.sha256'
    require(ledger.is_file() and not ledger.is_symlink() and manifest.is_file() and not manifest.is_symlink(),
            '缺少双站回执或清单')
    raw=ledger.read_bytes()
    require([l for l in manifest.read_text().splitlines() if l.endswith('  receipts.json')]==
            [digest(raw)+'  receipts.json'],'双站回执清单不匹配')
    return json.loads(raw)['events']
