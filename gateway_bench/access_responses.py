"""Check observed JSON-client behavior without importing either SDK at report time."""
from __future__ import annotations
import argparse
from datetime import datetime
import json
from pathlib import Path
from . import ROOT
from .access_probe import CASES,HERE,LABELS,REPORT,SOURCES,classify,headers
from .protocol import SECRETS,content,digest,require

VERSIONS={'2.20.0':'0.28.1','3.74.1':'0.29.0'}
OUTCOMES={403:'PermissionDeniedError',429:'RateLimitError',503:'InternalServerError'}
PUBLISHED=ROOT/REPORT


def checked(records):
    require(isinstance(records,list) and len(records)==len(VERSIONS)
            and not SECRETS.search(content(records)),'合成响应对照不完整')
    fingerprint=digest(HERE.read_bytes())
    for r,version in zip(records,VERSIONS,strict=True):
        require(set(r)=={'at','version','httpx','fingerprint','cases'} and r['version']==version and
                r['httpx']==VERSIONS[version] and r['fingerprint']==fingerprint and
                datetime.fromisoformat(r['at']).utcoffset() is not None and r['cases'].keys()==CASES.keys(),
                '版本或合成检查项已改变')
        for case,(status,mime,marked) in CASES.items():
            pair=r['cases'][case]
            require(set(pair)=={'default','guarded'},'缺少对照')
            for mode,entry in pair.items():
                direct=mode=='guarded'
                expected=OUTCOMES.get(status,'ChatCompletion' if mime=='application/json'
                                      else 'stopped-before-parse' if direct else 'str')
                require(set(entry)=={'calls','outcome','next','accepted'} and
                    type(entry['calls']) is int and entry['calls']==(3 if status in (429,503) and not direct else 1)
                    and entry['next']==classify(status,headers(mime,marked)) and entry['outcome']==expected and
                    entry['accepted'] is (case=='success'),'本地响应对照不一致 '+case)
    return {'scope':'synthetic-transport','live':0,'runs':records,
        'examples':{k:{'status':status,'mime':mime,'marked':marked}
                    for k,(status,mime,marked) in CASES.items()},
        'labels':LABELS,'sources':SOURCES}


def observations():
    require(PUBLISHED.is_file() and not PUBLISHED.is_symlink(),'缺少响应对照记录')
    saved=json.loads(PUBLISHED.read_text())
    report=checked(saved['runs'])
    require(saved==report and type(saved['live']) is int,'发布范围与合成记录不一致')
    return report


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--write',type=Path,nargs=2,metavar=('VERSION_2','VERSION_3'))
    args=cli.parse_args()
    if args.write:
        data=checked([json.loads(p.read_text()) for p in args.write])
        PUBLISHED.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    report=observations()
    for run in report['runs']:
        print(run['version'], {mode:sum(pair[mode]['calls'] for pair in run['cases'].values())
                               for mode in ('default','guarded')})
