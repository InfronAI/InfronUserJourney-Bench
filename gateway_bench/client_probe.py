"""Exercise installed CLIs against a disposable loopback fixture. No production credentials."""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import os
import re
import hashlib
from pathlib import Path
import shutil
import subprocess
import time
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit

MARK='journey_bench_reciept'
ANSWER='journey_bench_receipt'
DUMMY='local-fixture-only'
MODEL='local-contract-model'


def as_json(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'))


def response_events(i,item):
    r={'id':f'resp_demo{i}','object':'response','model':MODEL,'status':'in_progress','output':[]}
    yield 'response.created',{'response':dict(r)}
    yield 'response.output_item.added',{'output_index':0,'item':dict(item,status='in_progress')}
    if item['type']=='message':
        yield 'response.output_text.delta',{'output_index':0,'content_index':0,'item_id':item['id'],'delta':ANSWER}
    yield 'response.output_item.done',{'output_index':0,'item':item}
    r.update(status='completed',output=[item],usage={'input_tokens':18,'output_tokens':4,'total_tokens':22})
    yield 'response.completed',{'response':r}


def message_events(i,block,model):
    msg={'id':'msg_demo'+str(i),'type':'message','role':'assistant','content':[],'model':model,
         'stop_reason':None,'stop_sequence':None,'usage':{'input_tokens':18,'output_tokens':0}}
    yield 'message_start',{'message':msg}
    tool=block['type']=='tool_use'
    initial=dict(block,input={}) if tool else {'type':'text','text':''}
    yield 'content_block_start',{'index':0,'content_block':initial}
    delta=({'type':'input_json_delta','partial_json':as_json(block['input'])}
           if tool else {'type':'text_delta','text':block['text']})
    yield 'content_block_delta',{'index':0,'delta':delta}
    yield 'content_block_stop',{'index':0}
    yield 'message_delta',{'delta':{'stop_reason':'tool_use' if tool else 'end_turn','stop_sequence':None},
                           'usage':{'output_tokens':4}}
    yield 'message_stop',{}


def fixture_handler(root,events,protocol,fault=None):
    times=[]
    signatures=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):
            pass

        def write_data(self,body,content_type='application/json',status=200):
            self.send_response(status)
            if status==429:
                self.send_header('Retry-After',str(2 if len(events)==1 else 4))
            self.send_header('Content-Type',content_type)
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            path=urlsplit(self.path).path
            allowed='/v1/'+protocol
            if path=='/v1/messages/count_tokens' and protocol=='messages':
                self.write_data(b'{"input_tokens":18}')
                return
            if path!=allowed:
                return self.send_error(404)
            if len(events)>=8:
                events[-1]['cap_reached']=True
                return self.send_error(400)
            if self.headers.get('authorization')!='Bearer '+DUMMY and self.headers.get('x-api-key')!=DUMMY:
                return self.send_error(401)
            size=int(self.headers.get('content-length','0'))
            if not 0<size<=2**21:
                return self.send_error(413)
            req=json.loads(self.rfile.read(size))
            index=len(events)+1
            model=req.get('model','')
            tools={t.get('name','') for t in req.get('tools',[])}
            first=index==1
            payload=req.get('input',req.get('messages',[]))
            saw_result=MARK in as_json(payload)
            event={'endpoint':path,'model_agrees':model==MODEL,'stream':req.get('stream') is True,
                   'read_tool':False,'result_received':saw_result}
            events.append(event)
            times.append(time.monotonic())
            if fault:
                event['at_ms']=round(1000*(times[-1]-times[0]))
                signatures.append(hashlib.sha256(as_json(payload).encode()).digest())
                event['same_input']=signatures[0]==signatures[-1]
                event['http']=fault if index<=2 or fault!=429 else 200
                if event['http']!=200:
                    desc={400:'Invalid field tools[2].input_schema',401:'No valid authentication',403:'Model not authorized',
                          429:'Rate limit, retry the same request'}[fault]
                    code={400:'invalid_request_error',401:'authentication_error',403:'permission_error',429:'rate_limit_error'}[fault]
                    error={'type':'error','error':{'type':code,'code':code,'message':desc}}
                    self.write_data(as_json(error).encode(),status=fault)
                    return
            if protocol=='responses':
                name=next((n for n in ('exec_command','shell_command','shell') if n in tools),None)
                if first and name:
                    args={'exec_command':{'cmd':'cat sample.txt','login':False},
                          'shell_command':{'command':'cat sample.txt','login':False},
                          'shell':{'command':['/bin/cat','sample.txt']}}[name]
                    item={'id':'fc_demo','type':'function_call','name':name,'call_id':'call_demo',
                          'arguments':as_json(args),'status':'completed'}
                    event['read_tool']=True
                else:
                    item={'id':'msg_demo','type':'message','role':'assistant','status':'completed',
                          'content':[{'type':'output_text','text':ANSWER,'annotations':[]}]}
                frames=response_events(index,item)
            else:
                if first and 'Read' in tools:
                    block={'type':'tool_use','id':'toolu_demo','name':'Read','input':{'file_path':str(root/'sample.txt')}}
                    event['read_tool']=True
                else:
                    block={'type':'text','text':ANSWER}
                if not req.get('stream'):
                    msg={'id':'msg_demo'+str(index),'type':'message','role':'assistant','content':[block],'model':model,
                         'stop_reason':'tool_use' if event['read_tool'] else 'end_turn','stop_sequence':None,
                         'usage':{'input_tokens':18,'output_tokens':4}}
                    self.write_data(as_json(msg).encode())
                    return
                frames=message_events(index,block,model)
            chunks=[]
            for i,(name,fields) in enumerate(frames):
                evt={'type':name,**fields}
                if protocol=='responses':
                    evt['sequence_number']=i
                chunks.append(f'event: {name}\ndata: {as_json(evt)}\n\n')
            self.write_data(''.join(chunks).encode(),'text/event-stream')
    return Handler


def run_fixture(client,fault=None):
    if fault not in (None,400,401,403,429):raise ValueError('unknown fault')
    if client not in ('codex','claude'):
        raise ValueError('unknown client')
    program=shutil.which(client)
    if not program:
        return {'client':client,'mode':'loopback','status':'unavailable'}
    proto='responses' if client=='codex' else 'messages'
    events=[]
    with TemporaryDirectory(prefix='journeybench-local-') as path:
        home=Path(path)
        project=home/'repo'
        project.mkdir()
        (project/'sample.txt').write_text(MARK+'\n')
        env={'HOME':path,'PATH':os.pathsep.join([str(Path(program).parent),'/usr/bin','/bin']),
             'LANG':'en_US.UTF-8','TMPDIR':path,'NO_PROXY':'127.0.0.1,localhost','CI':'1',
             'CLAUDE_CONFIG_DIR':str(home/'claude'),'CODEX_HOME':str(home/'codex'),
             'DISABLE_AUTOUPDATER':'1','CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC':'1'}
        for key in ('CLAUDE_CONFIG_DIR','CODEX_HOME'):
            Path(env[key]).mkdir()
        version=subprocess.run([program,'--version'],env=env,cwd=project,timeout=10,
                               capture_output=True,text=True).stdout.strip()[:48]
        with ThreadingHTTPServer(('127.0.0.1',0),fixture_handler(project,events,proto,fault)) as service:
            base=f'http://127.0.0.1:{service.server_port}'
            thread=Thread(target=service.serve_forever,daemon=True)
            thread.start()
            prompt='Read only sample.txt using one file read. Return just the corrected spelling. Do not edit any file.'
            if client=='codex':
                settings={'model_provider':'lab','model_providers.lab.name':'Lab',
                          'model_providers.lab.base_url':base+'/v1','model_providers.lab.env_key':'BENCH_API_KEY',
                          'model_providers.lab.wire_api':'responses','model_providers.lab.request_max_retries':0,
                          'model_providers.lab.stream_max_retries':0,
                          'web_search':'disabled','history.persistence':'none','features.shell_snapshot':False,
                          'features.apps':False,'features.plugins':False,'features.hooks':False}
                if fault==429:
                    settings['model_providers.lab.request_max_retries']=2
                cmd=[program,'exec','--model',MODEL,'--skip-git-repo-check','--no-subagents',
                     '--ephemeral','--ignore-user-config','--sandbox','read-only']
                for k,v in settings.items():
                    cmd.extend(['-c',k+'='+as_json(v)])
                cmd.append(prompt)
                env['BENCH_API_KEY']=DUMMY
            else:
                env.update(ANTHROPIC_BASE_URL=base,ANTHROPIC_API_KEY=DUMMY)
                cmd=[program,'-p',prompt,'--bare','--model',MODEL,'--no-session-persistence','--strict-mcp-config',
                     '--tools','Read','--allowedTools','Read','--system-prompt','Only read the specified local sample file.']
            try:
                run=subprocess.run(cmd,cwd=project,env=env,capture_output=True,text=True,timeout=40)
                returned=run.returncode==0 and ANSWER in run.stdout
                rc=run.returncode
                missing=None
                if fault:
                    combined=run.stdout+'\n'+run.stderr
                    checks={'status_visible':bool(re.search(r'(?<!\d)'+str(fault)+r'(?!\d)',combined)),'field_visible':'tools[2].input_schema' in combined,
                            'reason_visible':{400:'invalid field',401:'authentication',403:'model not authorized',429:'rate limit'}[fault] in combined.lower(),
                            'recovered':returned,'delay_ms':events[1]['at_ms'] if len(events)>1 else None,
                            'repeated':len(events)>1,'capped':any(v.get('cap_reached') for v in events),
                            'all_models_match':bool(events) and all(v['model_agrees'] for v in events),
                            'all_inputs_match':bool(events) and all(v['same_input'] for v in events)}
                    return {'client':client,'version':version,'mode':'loopback','case':{400:'F06',401:'F01',403:'F02',429:'R01'}[fault],
                            'fixture_status':fault,'exit':rc,'requests':len(events),'checks':checks,
                            'attempts':[{'http':e['http'],'at_ms':e['at_ms'],'stream':e['stream'],'same_input':e['same_input']} for e in events]}
                if client=='codex':
                    count=len(events)
                    no_key_env={k:v for k,v in env.items() if k!='BENCH_API_KEY'}
                    missing_run=subprocess.run(cmd,cwd=project,env=no_key_env,capture_output=True,text=True,timeout=18)
                    missing={'rejected':missing_run.returncode!=0,'calls':len(events)-count,
                             'explained':'BENCH_API_KEY' in missing_run.stdout+missing_run.stderr}
            except subprocess.TimeoutExpired:
                if fault and events:
                    return {'client':client,'version':version,'mode':'loopback','case':{400:'F06',401:'F01',403:'F02',429:'R01'}[fault],
                            'fixture_status':fault,'exit':None,'status':'timeout','requests':len(events),
                            'checks':{'status_visible':None,'field_visible':None,'reason_visible':None,'recovered':False,
                                      'delay_ms':events[1]['at_ms'] if len(events)>1 else None,'repeated':len(events)>1,
                                      'capped':any(v.get('cap_reached') for v in events),
                                      'all_models_match':all(v['model_agrees'] for v in events),
                                      'all_inputs_match':all(v['same_input'] for v in events)},
                            'attempts':[{'http':e['http'],'at_ms':e['at_ms'],'stream':e['stream'],'same_input':e['same_input']} for e in events]}
                return {'client':client,'version':version,'mode':'loopback','fixture_status':fault,
                        'status':'timeout','requests':len(events)}
            finally:
                service.shutdown()
                thread.join(timeout=3)
        unchanged=(project/'sample.txt').read_text()==MARK+'\n'
        passed=(len(events)==2 and all(e['model_agrees'] for e in events) and events[0]['read_tool']
                and not events[0]['result_received'] and events[1]['result_received'] and unchanged and returned)
        return {'client':client,'version':version,'mode':'loopback','case':'A01' if client=='codex' else 'A02',
                'exit':rc,'events':events,'correction_visible':returned,'original_intact':unchanged,
                'passed':passed,'A05_missing_ref':missing}


def main():
    p=argparse.ArgumentParser(description='本机模拟接口，检查客户端协议与一次只读工具往返。')
    p.add_argument('--errors',action='store_true',help='本地注入 400、401、403 和带等待头的 429，记录客户端表现')
    p.add_argument('clients',nargs='*',default=['codex','claude'])
    args=p.parse_args()
    rows=[run_fixture(client,code) for client in args.clients for code in ((400,401,403,429) if args.errors else (None,))]
    print(json.dumps(rows,ensure_ascii=False,indent=2))
    if args.errors:
        if any('checks' not in r or r['requests']==0 for r in rows):return 1
        return 2 if any(r.get('status')=='timeout' for r in rows) else 0
    return 0 if all(r.get('passed') and (not r.get('A05_missing_ref') or
             r['A05_missing_ref']=={'rejected':True,'calls':0,'explained':True}) for r in rows) else 1


if __name__=='__main__':
    raise SystemExit(main())
