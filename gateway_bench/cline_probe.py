"""A08. Two isolated runs of a plan, a fixed edit and rollback, with distinct finish signals.

No personal profiles, external model or automatic execution of a model-generated plan.
Only an exact, predetermined two-step plan can reach the synthetic editing phase.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Thread

from .command_probe import DUMMY,check,diagnostic,launch,local_env

PLAN='1. In guide.md replace "alpha" with "beta". 2. Verify that only guide.md changed.'
APPROVED='Approved for the fixture only. Follow this plan exactly:\n'+PLAN
START='alpha\n'
END='beta\n'


def packet(model,edit,text,finish,omit_verified):
    deltas=[({'role':'assistant'},None)]
    if edit:
        args={'path':'guide.md','old_text':START.strip(),'new_text':END.strip()}
        call={'index':0,'id':'call_guide','type':'function',
              'function':{'name':'editor','arguments':json.dumps(args)}}
        deltas.extend([({'tool_calls':[call]},None),({},'tool_calls')])
    else:
        if finish:
            args={'summary':text}
            if not omit_verified:args['verified']=True
            call={'index':0,'id':'call_finish','type':'function',
                  'function':{'name':'submit_and_exit','arguments':json.dumps(args)}}
            deltas.extend([({'tool_calls':[call]},None),({},'tool_calls')])
        else:deltas.extend([({'content':text},None),({},'stop')])
    events=[]
    for delta,end in deltas:
        item={'id':'chatcmpl-fixture','object':'chat.completion.chunk','created':123,'model':model,
              'choices':[{'index':0,'delta':delta,'finish_reason':end}]}
        if end:item['usage']={'prompt_tokens':15,'completion_tokens':7,'total_tokens':22}
        events.append('data: '+json.dumps(item)+'\n\n')
    return (''.join(events)+'data: [DONE]\n\n').encode()


@contextmanager
def endpoint(repo,omit_verified):
    history=[]
    class Serve(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_POST(self):
            n=int(self.headers.get('Content-Length','0'))
            if (self.path!='/v1/chat/completions' or self.client_address[0]!='127.0.0.1' or
                    not 0<n<400000 or len(history)>=3):
                self.send_error(400)
                return
            body=json.loads(self.rfile.read(n))
            model=body['model']
            plan=not history
            names=[f['function']['name'] for f in body.get('tools',[])]
            messages=body['messages']
            approved=any(m.get('role')=='user' and APPROVED in str(m['content']) for m in messages)
            ack=any(m.get('role')=='tool' and m.get('tool_call_id')=='call_guide' for m in messages)
            edit=len(history)==1 and approved and 'editor' in names
            history.append({'sequence':len(history)+1,'model':model,'hasEditor':'editor' in names,
                            'approvedPlan':approved,'editorRequested':edit,'toolResult':ack})
            if ack:
                if ('submit_and_exit' not in names or
                        files(repo)!={'guide.md':END.encode(),'keep.md':b'untouched\n'}):
                    self.send_error(409)
                    return
                history[-1]['verifiedBeforeFinish']=True
                tool=next(t['function'] for t in body['tools'] if t['function']['name']=='submit_and_exit')
                history[-1]['finishFields']=sorted(tool['parameters'].get('required',[]))
            if (not body.get('stream') or model!=('plan-fixture' if plan else 'edit-fixture') or
                    not plan and not approved):
                self.send_error(422)
                return
            data=packet(model,edit,PLAN if plan else 'fixture-finished',ack,omit_verified)
            self.send_response(200)
            self.send_header('Content-Type','text/event-stream')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)
    with ThreadingHTTPServer(('127.0.0.1',0),Serve) as http:
        background=Thread(target=http.serve_forever,args=(.05,),daemon=True)
        background.start()
        try:yield f'http://127.0.0.1:{http.server_port}/v1',history
        finally:
            http.shutdown()
            background.join(2)


def value(proc,key):
    for line in proc.stdout.splitlines():
        if line.startswith('{'):
            msg=json.loads(line)
            if msg.get('type')=='run_result':
                return msg.get(key)


def files(repo):
    return {f.name:f.read_bytes() for f in repo.iterdir() if f.is_file() and not f.is_symlink()}


def scenario(exe,omit_verified):
    with TemporaryDirectory(prefix='jb-plan-') as d,endpoint(Path(d).resolve()/'repo',omit_verified) as (url,history):
        home=Path(d).resolve()
        repo=home/'repo'
        repo.mkdir()
        target=repo/'guide.md'
        target.write_text(START)
        (repo/'keep.md').write_text('untouched\n')
        initial=files(repo)
        env=local_env(home)
        env.update(CLINE_TELEMETRY_DISABLED='1',DO_NOT_TRACK='1',CLINE_NO_UPDATE='true',
                   CI='true',CLINE_TRUST_WORKSPACE='1')
        options=['--config',str(home/'config'),'--data-dir',str(home/'data')]
        cmd=[exe,*options,'--json','--timeout','20','--retries','1','--provider','openai-compatible']
        version=launch([exe,'--version'],repo,env).stdout
        match=re.search(r'\b\d+\.\d+\.\d+\b',version)
        check(match,'unknown CLI version')
        cfg=launch([exe,'auth','-p','openai','-k',DUMMY,'-m','plan-fixture','-b',url,*options],repo,env)
        check(cfg.returncode==0,'test provider rejected')
        plan=launch([*cmd,'--plan','--auto-approve','false','--model','plan-fixture',
                     'Directory contains keep.md and guide.md. Plan changing guide.md only. No writes.'],repo,env)
        check(plan.returncode==0 and value(plan,'text')==PLAN and len(history)==1,'plan mismatch')
        untouched=files(repo)==initial and len(list(repo.iterdir()))==len(initial)
        check(untouched,'unexpected change before approval')
        # The loopback service can issue just one fixed editor command and no shell commands.
        act=launch([*cmd,'--model','edit-fixture',APPROVED],repo,env)
        reason=value(act,'finishReason')
        events=[json.loads(s).get('event',{}) for s in act.stdout.splitlines() if s.startswith('{')]
        error=any('verified' in str(e.get('error')) and 'boolean' in str(e.get('error')) for e in events)
        done=(reason=='aborted' and error if omit_verified else reason=='completed' and
              'fixture-finished' in str(value(act,'text')) and not error)
        names=sorted(f.name for f in repo.iterdir())
        diff=sorted(k for k,v in files(repo).items() if initial.get(k)!=v)
        changed=names==sorted(initial) and diff==['guide.md'] and target.read_text()==END
        check(not target.is_symlink() and target.is_file(),'unsafe target')
        target.write_bytes(initial[target.name])
        restored=files(repo)==initial
        checks=[untouched and not history[0]['hasEditor'] and not history[0]['editorRequested'],
                [r['model'] for r in history]==['plan-fixture','edit-fixture','edit-fixture']
                and history[1]['approvedPlan'] and history[1]['editorRequested'] and history[-1]['toolResult'],
                not act.returncode and done and changed and restored and history[-1].get('verifiedBeforeFinish') is True]
        return {'timeline':history,'version':match.group(),'checks':checks,
                'plan':diagnostic(plan),'execution':{'exit':act.returncode,'reason':reason,
                'missingVerifiedField':error,'sentVerified':not omit_verified},
                'unchangedBeforeApproval':untouched,'handoff':'explicit','diff':diff,
                'expectedChange':changed,'restored':restored}


def run(exe):
    failed=scenario(exe,True)
    fixed=scenario(exe,False)
    check(failed['version']==fixed['version'],'inconsistent version')
    checks=[a and b for a,b in zip(failed['checks'],fixed['checks'],strict=True)]
    return {'id':'A08','mode':'local-cli','client':'Cline CLI','version':fixed['version'],
            'checks':checks,'requests':len(failed['timeline'])+len(fixed['timeline']),
            'evidence':{'omittedField':failed,'corrected':fixed},
            'summary':'规划阶段没有编辑器工具。执行模型收到原计划，两轮都只改动 guide.md，均已撤回。第一次故意漏传完成工具要求的 verified 字段，进程退出码为 0，任务状态却是 aborted。在新副本核对文件、补齐字段后状态为 completed。',
            'limit':'命令行用独立进程显式传递计划。两轮均由本地接口返回固定指令。未验证编辑器自动交接。遇到任务中止，先检查是否已经写入文件，避免直接重放。'}


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--exe',type=Path,required=True)
    app=parser.parse_args().exe.resolve(strict=True)
    check(app.is_file() and app.name=='cline','select the Cline CLI')
    result=run(str(app))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if all(result['checks']) else 1)
