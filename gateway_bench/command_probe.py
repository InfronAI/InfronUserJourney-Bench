"""Run two optional macOS clients with outbound IP traffic limited to loopback.

The fixtures have no remote model, editor, payment, publishing or real tool access.
The Aider test creates and discards an entirely new repository under a temporary path.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread

MARK='JB-local-readback'
DUMMY='local-example'
EDIT='''answer.py
```python
<<<<<<< SEARCH
    return a - b
=======
    return a + b
>>>>>>> REPLACE
```
'''
SUMMARY='fix: return the sum instead of the difference'


def check(ok,why):
    if not ok:raise ValueError(why)


def local_env(home):
    return {'HOME':str(home),'TMPDIR':str(home),'XDG_CONFIG_HOME':str(home/'config'),
            'XDG_DATA_HOME':str(home/'data'),'XDG_CACHE_HOME':str(home/'cache'),
            'XDG_STATE_HOME':str(home/'state'),'TERM':'dumb','NO_COLOR':'1','LANG':'en_US.UTF-8',
            'PATH':'/opt/homebrew/bin:/usr/bin:/bin','NO_PROXY':'127.0.0.1,localhost',
            'GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_TERMINAL_PROMPT':'0',
            'GIT_AUTHOR_NAME':'Fixture','GIT_COMMITTER_NAME':'Fixture',
            'GIT_AUTHOR_EMAIL':'fixture'+'@'+'example.invalid','GIT_COMMITTER_EMAIL':'fixture'+'@'+'example.invalid'}


def launch(cmd,project,env,seconds=45):
    # Refuse to run on machines without the outbound network restriction.
    check(Path('/usr/bin/sandbox-exec').is_file(),'macOS sandbox unavailable')
    check(project.parent==Path(env['HOME']) and project.name=='repo','temporary project required')
    quoted=json.dumps(str(Path.home().resolve()))
    profile='(version 1) (allow default) (deny network-outbound) (allow network-outbound (remote ip "localhost:*") (remote unix-socket)) (deny file-write* (subpath '+quoted+'))'
    private=Path(__file__).resolve().parents[1]/'work'/'private-mail'
    for f in ('.ssh','Library/Keychains','Library/Mail',private):
        profile+=' (deny file-read* (subpath '+json.dumps(str(Path.home().resolve()/f))+'))'
    return subprocess.run(['/usr/bin/sandbox-exec','-p',profile,*cmd],cwd=project,env=env,
                          capture_output=True,text=True,timeout=seconds)


@contextmanager
def server():
    history=[]
    class Serve(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_POST(self):
            path=self.path
            n=int(self.headers.get('Content-Length','0'))
            if (not 0<n<400000 or len(history)>=10 or self.client_address[0]!='127.0.0.1' or
                    not re.fullmatch('(/alpha|/beta)?/v1/chat/completions',path)):
                self.send_error(400)
                return
            data=json.loads(self.rfile.read(n))
            name=data['model']
            if name not in ['beta-v2','alpha-v1','helper','editor']:
                self.send_error(422)
                return
            messages=data['messages']
            auxiliary=name=='helper'
            text=(SUMMARY if auxiliary else EDIT if name=='editor' else MARK+'-'+name)
            history.append({'model':name,'path':path,'stream':bool(data.get('stream')),
                'hasTools':bool(data.get('tools')),'containsDiff':'-    return a - b' in str(messages)
                and '+    return a + b' in str(messages),'isTask':'bench-question' in str(messages),
                'input':12,'output':5})
            if data.get('stream'):
                parts=[]
                for piece,end in [({'role':'assistant','content':text},None),({},'stop')]:
                    payload={'id':'chatcmpl-demo','object':'chat.completion.chunk','created':123,'model':name,
                        'choices':[{'index':0,'delta':piece,'finish_reason':end}]}
                    if end:payload.update(usage={'prompt_tokens':12,'completion_tokens':5,'total_tokens':17})
                    parts.append('data: '+json.dumps(payload)+'\n\n')
                body=(''.join(parts)+'data: [DONE]\n\n').encode()
                mime='text/event-stream'
            else:
                body=json.dumps({'id':'chatcmpl-demo','object':'chat.completion','created':123,'model':name,
                        'choices':[{'index':0,'message':{'role':'assistant','content':text},'finish_reason':'stop'}],
                        'usage':{'prompt_tokens':12,'completion_tokens':5,'total_tokens':17}}).encode()
                mime='application/json'
            self.send_response(200)
            self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    with ThreadingHTTPServer(('127.0.0.1',0),Serve) as http:
        t=Thread(target=http.serve_forever,args=(.05,),daemon=True)
        t.start()
        try:yield 'http://127.0.0.1:'+str(http.server_port),history
        finally:
            http.shutdown()
            t.join(2)


def diagnostic(p):
    if p.returncode==0:return {'exit':0}
    out=p.stderr+p.stdout
    return {'exit':p.returncode,'signals':[k for k in ('Error','Invalid','Forbidden','ECONN','missing','unknown','timeout','provider','ModuleNotFound','Permission','Failed','denied','not found','schema','400','422') if k.lower() in out.lower()]}


def opencode(home,project,exe):
    env=local_env(home)
    env.update(OPENCODE_DISABLE_AUTOUPDATE='1',OPENCODE_DISABLE_DEFAULT_PLUGINS='1',
               OPENCODE_DISABLE_MODELS_FETCH='1',OPENCODE_DISABLE_AUTO_SHARE='1',
               OPENCODE_DISABLE_CLAUDE_CODE='1',OPENCODE_DISABLE_EXTERNAL_SKILLS='1',
               OPENCODE_DISABLE_LSP_DOWNLOAD='1',OPENCODE_DISABLE_EXPERIMENTAL='1',
               OPENCODE_DISABLE_PROJECT_CONFIG='1')
    ver=launch([exe,'--version'],project,env).stdout.strip()
    check(re.fullmatch(r'\d+\.\d+\.\d+',ver),'opencode version')
    with server() as (url,seen):
        def provider(pid,model):
            return {'name':pid,'npm':'@ai-sdk/openai-compatible',
                    'options':{'baseURL':url+'/'+pid+'/v1','apiKey':DUMMY},
                    'models':{model:{'name':'Bench shared name','limit':{'context':65536,'output':128}}}}
        cfg={'model':'alpha/alpha-v1','small_model':'alpha/alpha-v1',
             'enabled_providers':['alpha','beta'],'permission':'deny','share':'disabled',
             'provider':{'alpha':provider('alpha','alpha-v1'),'beta':provider('beta','beta-v2')}}
        env['OPENCODE_CONFIG_CONTENT']=json.dumps(cfg)
        attempts=[]
        for target,override in [('beta-v2',['--model','beta/beta-v2']),('alpha-v1',[])]:
            offset=len(seen)
            proc=launch([exe,'run','--format','json','--title','Local demo',*override,'bench-question. Only say OK.'],project,env)
            current=seen[offset:]
            attempts.append({**diagnostic(proc),'returned':MARK+'-'+target in proc.stdout,'requests':current})
            if not current or proc.returncode:break
        full=[event for row in attempts for event in row['requests'] if event['isTask']]
        checks=[bool(full) and full[0]['model']=='beta-v2',bool(full) and full[0]['path']=='/beta/v1/chat/completions'
                and attempts[0]['returned'],len(full)==2 and full[1]['model']=='alpha-v1' and
                full[1]['path']=='/alpha/v1/chat/completions' and attempts[1]['returned']]
        return {'id':'A03','mode':'local-cli','checks':checks,'version':ver,'client':'OpenCode','evidence':{'runs':attempts},
             'requests':len(seen),'limit':'两个本地提供方的展示名一致。分别核对当前覆盖和恢复默认后的实际路径，令牌数来自固定回执。'}


def aider(home,project,exe):
    env=local_env(home)
    env.update(LITELLM_LOCAL_MODEL_COST_MAP='True',AIDER_ANALYTICS='false',OPENAI_API_KEY=DUMMY,
               PYTHONNOUSERSITE='1',PYTHONDONTWRITEBYTECODE='1',TOKENIZERS_PARALLELISM='false')
    env['PATH']=str(Path(exe).parent)+':'+env['PATH']
    def git(*args):
        res=launch(['/usr/bin/git',*args],project,env)
        check(not res.returncode,'temp git failed')
        return res.stdout.strip()
    def exercise():
        return launch([str(Path(exe).parent/'python'),'-I','-B','check.py'],project,env).returncode
    git('init','-q')
    check(not git('remote'),'not isolated')
    (project/'answer.py').write_text('def add(a,b):\n    return a - b\n')
    (project/'check.py').write_text("import runpy\nassert runpy.run_path('answer.py')['add'](2,3)==5\n")
    git('add','answer.py','check.py')
    git('commit','-q','-m','initial sample')
    initial=git('rev-parse','HEAD')
    check(exercise()!=0,'expected a failing test')
    version=launch([exe,'--version'],project,env).stdout.strip()
    ver=re.search(r'\b\d+\.\d+\.\d+\b',version)
    check(ver,'missing aider version')
    with server() as (url,seen):
        env['OPENAI_API_BASE']=url+'/v1'
        cmd=[exe,'--model','openai/editor','--weak-model','openai/helper','--edit-format','diff','--map-tokens','0',
             '--no-check-update','--no-check-model-accepts-settings','--no-show-model-warnings','--no-analytics',
             '--no-auto-lint','--no-stream','--no-pretty','--no-gitignore','--auto-commits',
             '--message','Fix add in answer.py to return the sum. No other changes.','answer.py']
        proc=launch(cmd,project,env,85)
        diff=git('diff','--numstat',initial)
        summary=git('log','-1','--format=%s')
        patched=diff=='1\t1\tanswer.py' and exercise()==0
        helper=[e for e in seen if e['model']=='helper']
        reviewed=len(helper)==1 and helper[0]['containsDiff'] and not helper[0]['hasTools'] and SUMMARY in summary
        check(not git('remote'),'unexpected remote')
        # No branch is rewritten. Only the disposable fixture is checked out.
        git('switch','--detach',initial)
        restored=git('rev-parse','HEAD')==initial and exercise()!=0 and not git('diff',initial,'--','answer.py','check.py')
        return {'id':'A10','mode':'local-cli','checks':[patched,reviewed,restored],
            'version':ver.group(0),'client':'Aider','requests':len(seen),
            'evidence':{'history':seen,**diagnostic(proc),'patched':patched,'summaryMatches':SUMMARY in summary,
                        'restored':restored,'remote':False},
            'limit':'修改和提交只发生在新建的无远端临时仓库。编辑补丁与摘要均为本地模型固定回复。'}


def run(client,exe):
    check(client in ('aider','opencode') and os.path.isabs(exe) and Path(exe).is_file(),'specified CLI not found')
    with TemporaryDirectory(prefix='journeybench-routing-') as path:
        home=Path(path)
        project=home/'repo'
        project.mkdir()
        return (aider if client=='aider' else opencode)(home,project,exe)


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('client',choices=('aider','opencode'))
    cli.add_argument('--exe')
    args=cli.parse_args()
    row=run(args.client,args.exe or shutil.which(args.client) or '')
    print(json.dumps(row,ensure_ascii=False,indent=2))
    raise SystemExit(0 if all(row['checks']) else 2)

