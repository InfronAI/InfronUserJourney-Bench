"""Compare two synthetic 404 messages and a manual path correction on isolated clients."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from threading import Thread
import time
from urllib.parse import urlsplit

from .client_probe import DUMMY
from .connection_probe import command,check_route
from .connections import CLIENTS,MODEL,pattern,sample,fingerprints
from . import ROOT
from .protocol import content,digest,require,SECRETS

REPORT='path-recovery.json'
REF='test-receipt-26'
HINT='Remove the duplicate version in base_url'
CONTROL_SITE='openrouter'
CONTROL_NAME='claude-sonnet-4-6'
TAGS=('status','reason','bad_path','good_path','receipt','model_hint','unknown_warning')


def copy_of_settings(client):
    target=urlsplit(pattern(client,CONTROL_SITE)).path
    expected=target+CLIENTS[client]['suffix']
    return target,expected,expected.replace('/v1/','/v1/v1/')


def visible(text,bad,good):
    # The /api prefix keeps the expected path distinct from the repeated version.
    text=re.sub(r'\x1b\[[0-9;?]*[ -/]*[@-~]','',text)
    return dict(model_hint='issue with the selected model' in text and '--model' in text,
                unknown_warning="doesn't recognize the model" in text,status=bool(re.search(r'(?<![0-9])404(?![0-9])',text)),reason=HINT in text,
                bad_path=bad in text,good_path=good in text,receipt=REF in text)


def fault(client,app,detail,selected=MODEL):
    require(selected==MODEL or (client=='claude' and selected==CONTROL_NAME),'仅使用已声明的本地对照模型名')
    base,good,bad=copy_of_settings(client)
    rows=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass

        def do_POST(self):
            route=urlsplit(self.path).path
            size=int(self.headers.get('content-length','0'))
            if not 0<size<=2**20 or len(rows)>=12:
                return self.send_error(413)
            body=json.loads(self.rfile.read(size))
            if route!=bad or self.headers.get('authorization')!='Bearer '+DUMMY or body.get('model')!=selected:
                rows.append((time.monotonic(),False))
                return self.send_error(400)
            rows.append((time.monotonic(),True))
            message=f'{HINT}. Expected POST {good}.' if detail else 'Not found.'
            info={'type':'not_found_error','message':message}
            if detail:info.update(code='missing_route',param='base_url')
            out=json.dumps({'type':'error','error':info}).encode()
            self.send_response(404)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(out)))
            self.send_header('x-request-id',REF)
            self.end_headers()
            self.wfile.write(out)
    with TemporaryDirectory(prefix='jb-recover-') as folder, ThreadingHTTPServer(('127.0.0.1',0),Handler) as http:
        thread=Thread(target=http.serve_forever,args=(.05,),daemon=True)
        thread.start()
        home=Path(folder)
        project=home/'repo'
        project.mkdir()
        config=sample(client,'http://127.0.0.1:'+str(http.server_port)+base+'/v1').replace(MODEL,selected)
        v=None
        began=time.monotonic()
        try:
            v,proc=command(home,project,client,app,config)
            flags=visible(proc.stdout+'\n'+proc.stderr,bad,good)
            state='returned'
            rc=proc.returncode
        except TimeoutExpired:
            state='timeout'
            rc=None
            flags={tag:None for tag in TAGS}
        finally:
            elapsed=round((time.monotonic()-began)*1000)
            http.shutdown()
            thread.join(2)
    require(rows and all(valid for _,valid in rows),'没有收到预期的双版本前缀、授权或模型标识')
    offsets=[round(1000*(t-rows[0][0])) for t,_ in rows]
    return {'version':v,'state':state,'exit':rc,'at_ms':offsets,'visible':flags,'elapsed_ms':elapsed}


def code():
    return {**fingerprints(),'route_recovery.py':digest((ROOT/'route_recovery.py').read_bytes())}


def validate(doc):
    require(isinstance(doc,dict) and not SECRETS.search(content(doc)) and
            set(doc)=={'scope','when','code','clients','control'} and doc['scope']=='local-path-correction'
            and datetime.fromisoformat(doc['when']).utcoffset() is not None
            and doc['code']==code() and doc['clients'].keys()==CLIENTS.keys(),'路由纠错记录不完整')
    require(doc['control']['name']==CONTROL_NAME and set(doc['control'])=={'name','trial'},'缺少对照模型名')
    for k,case in [*doc['clients'].items(),('claude',doc['control']['trial'])]:
        selected=CONTROL_NAME if case is doc['control']['trial'] else MODEL
        _,good,bad=copy_of_settings(k)
        require(set(case)=={'terse','detail','corrected','bad'} and case['bad']==bad,'错误路径不一致')
        fixed=case['corrected']
        require(set(fixed)=={'client','site','version','recipe','endpoint','model','bearer','requests','exit','readback'}
                and fixed['client']==k and fixed['site']==CONTROL_SITE and fixed['endpoint']==good
                and fixed['exit']==0 and fixed['requests']==1 and
                fixed['recipe']==digest(sample(k,pattern(k,CONTROL_SITE)).replace(MODEL,selected).encode())
                and all(fixed[f] is True for f in ('model','bearer','readback')),'纠错后的本地回执不足')
        for run in ('terse','detail'):
            row=case[run]
            require(set(row)=={'version','state','exit','at_ms','visible','elapsed_ms'} and
                    1<=len(row['at_ms'])<=12 and row['at_ms'][0]==0 and row['at_ms']==sorted(row['at_ms'])
                    and all(type(n) is int and 0<=n<=row['elapsed_ms'] for n in row['at_ms']) and
                    row['state'] in ('returned','timeout') and set(row['visible'])==set(TAGS),'故障注入记录不全')
            if row['state']=='timeout':
                require(row['exit'] is None and all(x is None for x in row['visible'].values()),'超时后终端输出未知')
            else:
                require(type(row['exit']) is int and row['version']==fixed['version'] and
                        all(type(x) is bool for x in row['visible'].values()),'对照客户端版本或提示不匹配')
    return doc


def observations():
    return validate(json.loads((ROOT/REPORT).read_text()))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--opencode',type=Path)
    p.add_argument('--python',type=Path)
    p.add_argument('--client',choices=list(CLIENTS))
    args=p.parse_args()
    items={}
    for k in ([args.client] if args.client else CLIENTS):
        name=getattr(args,k,None) or shutil.which(k)
        require(name,'缺少客户端 '+k)
        app=Path(name).absolute()
        def run(selected):
            return {'bad':copy_of_settings(k)[2],'terse':fault(k,app,False,selected),
                    'detail':fault(k,app,True,selected),'corrected':check_route(k,CONTROL_SITE,app,selected)}
        items[k]=run(MODEL)
        if k=='claude':control={'name':CONTROL_NAME,'trial':run(CONTROL_NAME)}
    out={'scope':'local-path-correction','when':datetime.now(timezone.utc).isoformat(timespec='seconds'),
         'code':code(),'clients':items}
    if 'claude' in items:out['control']=control
    if not args.client:validate(out)
    print(json.dumps(out,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
