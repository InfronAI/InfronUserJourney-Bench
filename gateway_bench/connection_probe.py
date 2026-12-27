"""Reproduce the twelve client path checks on macOS. Never accepts a live URL or credential."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit

from .client_probe import DUMMY, message_events, response_events
from .command_probe import launch, local_env
from .connections import CLIENTS, SITES, MODEL, fingerprints, pattern, sample, validate
from .protocol import digest, require


@contextmanager
def endpoint(expected,mode,selected=MODEL):
    observations=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):pass

        def do_POST(self):
            value=int(self.headers.get('content-length','0'))
            route=urlsplit(self.path).path
            if not 0<value<=2**20 or len(observations)>3:
                return self.send_error(413)
            data=json.loads(self.rfile.read(value))
            ok=self.headers.get('authorization')=='Bearer '+DUMMY
            observations.append((route,data.get('model')==selected,ok))
            if route!=expected:return self.send_error(404)
            if not ok:return self.send_error(401)
            if data.get('model')!=selected:return self.send_error(400)
            if mode=='responses':
                item={'id':'msg_demo','type':'message','role':'assistant','status':'completed',
                      'content':[{'type':'output_text','text':'JB-OK','annotations':[]}]}
                stream=response_events(1,item)
            elif mode=='messages':
                stream=message_events(1,{'type':'text','text':'JB-OK'},selected)
            else:
                chat={'id':'chatcmpl-fixture','created':100,'model':selected}
                usage={'prompt_tokens':3,'completion_tokens':1,'total_tokens':4}
            if data.get('stream'):
                frames=[]
                if mode=='chat':
                    for delta,end in [({'role':'assistant','content':'JB-OK'},None),({},'stop')]:
                        frame=dict(chat,object='chat.completion.chunk',choices=[{'index':0,'delta':delta,'finish_reason':end}])
                        if end:frame['usage']=usage
                        frames.append('data: '+json.dumps(frame)+'\n\n')
                    frames.append('data: [DONE]\n\n')
                else:
                    for n,(label,body) in enumerate(stream):
                        event=dict(body,type=label)
                        if mode=='responses':
                            event['sequence_number']=n
                            if 'response' in event:event['response']['model']=selected
                        frames.append(f'event: {label}\ndata: '+json.dumps(event)+'\n\n')
                out=''.join(frames).encode()
                mime='text/event-stream'
            elif mode=='chat':
                out=json.dumps(dict(chat,object='chat.completion',usage=usage,
                    choices=[{'index':0,'message':{'role':'assistant','content':'JB-OK'},'finish_reason':'stop'}])).encode()
                mime='application/json'
            elif mode=='messages':
                out=json.dumps({'id':'msg_demo','type':'message','role':'assistant','model':selected,
                     'content':[{'type':'text','text':'JB-OK'}],'stop_reason':'end_turn','stop_sequence':None,
                     'usage':{'input_tokens':3,'output_tokens':1}}).encode()
                mime='application/json'
            else:return self.send_error(400)
            self.send_response(200)
            self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(out)))
            self.end_headers()
            self.wfile.write(out)
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as http:
        thread=Thread(target=http.serve_forever,args=(.05,),daemon=True)
        thread.start()
        try:yield 'http://127.0.0.1:'+str(http.server_port),observations
        finally:http.shutdown();thread.join(2)


def command(home,project,client,app,txt):
    env=local_env(home)
    env['PATH']=str(app.parent)+':'+env['PATH']
    env['BENCH_API_KEY']=DUMMY
    env['CI']='1'
    ask='Reply OK.'
    if client=='codex':
        folder=home/'codex'
        folder.mkdir()
        (folder/'config.toml').write_text(txt)
        env.update(CODEX_HOME=str(folder))
        cmd=[app,'exec','--skip-git-repo-check','--ephemeral','--sandbox','read-only','--no-subagents',
              '-c','web_search="disabled"','-c','features.apps=false','-c','features.plugins=false',
              '-c','features.shell_snapshot=false','-c','features.hooks=false',ask]
    elif client=='claude':
        folder=home/'claude'
        folder.mkdir()
        env.update(CLAUDE_CONFIG_DIR=str(folder),DISABLE_AUTOUPDATER='1',CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1',
                   ANTHROPIC_AUTH_TOKEN=env.pop('BENCH_API_KEY'))
        env.update(dict(line.split('=',1) for line in txt.splitlines()))
        cmd=[app,'-p',ask,'--bare','--no-session-persistence','--strict-mcp-config','--tools','','--system-prompt',ask]
    elif client=='opencode':
        env.update(OPENCODE_DISABLE_AUTOUPDATE='1',OPENCODE_DISABLE_DEFAULT_PLUGINS='1',
               OPENCODE_DISABLE_MODELS_FETCH='1',OPENCODE_DISABLE_AUTO_SHARE='1',OPENCODE_DISABLE_CLAUDE_CODE='1',
               OPENCODE_DISABLE_EXTERNAL_SKILLS='1',OPENCODE_DISABLE_LSP_DOWNLOAD='1',
               OPENCODE_DISABLE_EXPERIMENTAL='1',OPENCODE_DISABLE_PROJECT_CONFIG='1')
        path=home/'opencode.json'
        path.write_text(txt)
        env['OPENCODE_CONFIG']=str(path)
        cmd=[app,'run','--format','json','--title','Local demo',ask]
    elif client=='python':
        path=project/'run.py'
        path.write_text(txt)
        cmd=[app,'-IB',path]
    else:raise ValueError('unknown client')
    arg=['-IB','-c','import openai;print(openai.__version__)'] if client=='python' else ['--version']
    version=launch([app,*arg],project,env)
    require(version.returncode==0 and re.search(r'\d+\.\d+\.\d+',version.stdout),'无法读取本机版本')
    return version.stdout.strip()[:60],launch(cmd,project,env)


def check_route(client,site,app,selected=MODEL):
    require(selected==MODEL or (client=='claude' and selected=='claude-sonnet-4-6'),'仅允许固定的合成模型名')
    require(client in CLIENTS and site in SITES and app.is_file(),'需要本机客户端')
    base=pattern(client,site)
    path=urlsplit(base).path
    suffix=CLIENTS[client]['suffix']
    expected=path+suffix
    with TemporaryDirectory(prefix='jb-path-') as folder, endpoint(expected,CLIENTS[client]['protocol'],selected) as (origin,rows):
        home=Path(folder)
        project=home/'repo'
        project.mkdir()
        text=sample(client,origin+path).replace(MODEL,selected)
        require(base not in text and 'https://' not in text and origin.startswith('http://127.0.0.1:') and
                text.replace(origin+path,base)==sample(client,base).replace(MODEL,selected),'仅运行本机配置，配置模板必须一致')
        version,process=command(home,project,client,app,text)
        seen=MODEL+' stop' in process.stdout if client=='python' else 'JB-OK' in process.stdout
        return {'client':client,'site':site,'version':version,'recipe':digest(sample(client,base).replace(MODEL,selected).encode()),
                'endpoint':expected if rows and all(p==expected for p,_,_ in rows) else None,
                'model':bool(rows) and all(v for _,v,_ in rows),'bearer':bool(rows) and all(v for _,_,v in rows),
                'requests':len(rows),'exit':process.returncode,'readback':seen}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--opencode',type=Path)
    p.add_argument('--python',type=Path,help='isolated Python environment with openai installed')
    p.add_argument('--client',choices=list(CLIENTS))
    p.add_argument('--site',choices=list(SITES))
    args=p.parse_args()
    records=[]
    for client in ([args.client] if args.client else CLIENTS):
        name=getattr(args,client,None) or shutil.which(client)
        require(name,'缺少本地程序 '+client)
        for site in ([args.site] if args.site else SITES):
            records.append(check_route(client,site,Path(name).absolute()))
    doc={'scope':'loopback-only','when':datetime.now(timezone.utc).isoformat(timespec='seconds'),
         'code':fingerprints(),'results':records}
    print(json.dumps(doc,ensure_ascii=False,indent=2))
    if not args.site and not args.client:validate(doc)


if __name__=='__main__':main()
