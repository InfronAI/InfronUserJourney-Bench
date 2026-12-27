"""Local SDK protocol checks. All model replies are fixed synthetic fixtures.

Run in a fresh environment with the optional [lab] packages. This file never
accepts a URL or a real key. Only the test process can direct the fixture.
"""
from __future__ import annotations
import asyncio
from contextlib import contextmanager
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
import os
import sys
from threading import Thread
from typing import TypedDict

DUMMY='only-a-local-fixture'
AUTH='Bearer '+DUMMY


def check(ok,msg):
    if not ok:raise ValueError(msg)


def event(tid,checks,evidence,limit,calls):
    check(len(checks)==3 and all(type(v) is bool for v in checks),'invalid assertions')
    return {'id':tid,'mode':'local-sdk','checks':checks,'evidence':evidence,'limit':limit,'requests':calls}


def synthetic_call(name,ref,**params):
    return {'id':ref,'type':'function','function':{'name':name,'arguments':json.dumps(params)}}


def chat(model,text=None,tool=None):
    msg={'role':'assistant','content':text}
    if tool:msg['tool_calls']=[tool]
    return {'id':'chatcmpl-local','object':'chat.completion','created':1,'model':model,
            'choices':[{'index':0,'message':msg,'finish_reason':'tool_calls' if tool else 'stop'}],
            'usage':{'prompt_tokens':12,'completion_tokens':4,'total_tokens':16}}


def fixture(path,data,seen):
    model=data.get('model','')
    check(path in ('/v1/chat/completions','/v1/messages','/v1/responses','/v1/embeddings',
                   '/old/v1/chat/completions','/new/v1/chat/completions'),'unexpected path')
    if path.endswith('/messages'):
        return {'type':'message','id':'msg_local','role':'assistant','model':model,
                'content':[{'type':'text','text':'in-stock'}],'stop_reason':'end_turn',
                'stop_sequence':None,'usage':{'input_tokens':12,'output_tokens':4}}
    if path.endswith('/responses'):
        state='incomplete' if data.get('max_output_tokens')==16 else 'completed'
        return {'id':'resp_local','object':'response','model':model,'created_at':1,
                'output':[{'type':'message','role':'assistant','id':'msg_local','status':state,
                           'content':[{'type':'output_text','text':'visible','annotations':[]}]}],
                'status':state,'error':None,'incomplete_details':{'reason':'max_output_tokens'} if state=='incomplete' else None,
                'parallel_tool_calls':False,'tool_choice':'auto','tools':[],'instructions':None}
    if path.endswith('/embeddings'):
        n=1536 if model=='embed-v1' else 3072
        return {'object':'list','model':model,
             'data':[{'object':'embedding','index':0,'embedding':[0.0,3.0,4.0]+[0.0]*(n-3)}],
             'usage':{'prompt_tokens':3,'total_tokens':3}}
    if model=='front-desk':
        return chat(model,tool=synthetic_call('transfer_to_reader','transfer-1'))
    if model=='read-only':
        if sum(r['model']==model for r in seen)==1:
            return chat(model,tool=synthetic_call('lookup','read-1',ref_num=7))
        return chat(model,'delivered')
    if model=='text-only':
        return chat(model,'lookup' if sum(r['model']==model for r in seen)==1 else 'write')
    if model=='task-model':
        return chat(model,tool=synthetic_call('lookup','job-1',ref_num=7))
    if model=='small-title':
        return chat(model,'Synthetic title')
    if model=='named-chat':
        return chat(model,'in-stock')
    if model=='summary-v2':
        return chat(model,'kept-'+data['messages'][-1]['content'])
    if model=='fetch-v1':
        return chat(model,'document-7')
    if model=='migrate-v1':
        return chat(model,'visible')
    raise ValueError('unexpected model')


@contextmanager
def loopback():
    seen=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_args):pass
        def do_POST(self):
            n=int(self.headers.get('content-length','0'))
            auth=self.headers.get('authorization')==AUTH or self.headers.get('x-api-key')==DUMMY
            if not auth or self.client_address[0]!='127.0.0.1' or not 1<=n<=256000 or len(seen)>=24:
                self.send_error(403)
                return
            try:
                data=json.loads(self.rfile.read(n))
                seen.append({'path':self.path,'model':data.get('model'),'body':data})
                body=json.dumps(fixture(self.path,data,seen)).encode()
            except (ValueError,KeyError,TypeError):
                self.send_error(422)
                return
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as srv:
        thread=Thread(target=srv.serve_forever,args=(.05,),daemon=True)
        thread.start()
        try:yield f'http://127.0.0.1:{srv.server_port}',seen
        finally:
            srv.shutdown()
            thread.join(2)


def sync_client(url):
    from openai import OpenAI
    return OpenAI(api_key=DUMMY,base_url=url+'/v1',max_retries=0,timeout=5)


async def handoff(url,seen):
    from agents import Agent, OpenAIChatCompletionsModel, RunConfig, Runner, function_tool, set_tracing_disabled
    from openai import AsyncOpenAI
    set_tracing_disabled(True)
    lookups=[]
    @function_tool
    def lookup(ref_num:int)->str:
        """Read the status of the one synthetic order."""
        check(ref_num==7 and not lookups,'unexpected tool invocation')
        lookups.append(ref_num)
        return 'delivered'
    async with AsyncOpenAI(base_url=url+'/v1',api_key=DUMMY,max_retries=0,timeout=5) as api:
        reader=Agent(name='Reader',model=OpenAIChatCompletionsModel('read-only',api),tools=[lookup],
                     instructions='Use only lookup, then report the status.')
        front=Agent(name='Intake',model=OpenAIChatCompletionsModel('front-desk',api),handoffs=[reader],
                    instructions='Classify only. Transfer to the reader.')
        result=await Runner.run(front,input='Read the allowed sample status.',max_turns=3,
                                run_config=RunConfig(tracing_disabled=True))
    available=[[a['function']['name'] for a in r['body'].get('tools',[])] for r in seen]
    model_ids=[r['model'] for r in seen]
    messages=seen[-1]['body']['messages']
    checks=[available[0]==['transfer_to_reader'] and available[1]==['lookup'],
            lookups==[7] and model_ids==['front-desk','read-only','read-only'],
            result.final_output=='delivered' and result.last_agent.name=='Reader'
            and len([v for v in messages if v.get('tool_call_id')=='read-1' and v.get('content')=='delivered'])==1]
    return event('A13',checks,{'models':model_ids,'tools':available,'reads':len(lookups),
                 'handoff':result.last_agent.name,'paired':checks[-1]},
                 '使用 SDK 的交接接口和本地固定回执，订单只有一条合成状态。未接真实业务或外部模型。',len(seen))


def adapters(url,seen):
    from langchain_openai import ChatOpenAI
    from langchain_anthropic import ChatAnthropic
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
    chat_model=ChatOpenAI(model='named-chat',api_key=DUMMY,base_url=url+'/v1',max_retries=0,
                          timeout=5,use_responses_api=False)
    msg_model=ChatAnthropic(model='named-messages',base_url=url,api_key=DUMMY,max_retries=0,timeout=5)
    history=[SystemMessage('answer briefly'),HumanMessage('sample stock'),
        AIMessage(content='',tool_calls=[{'name':'stock','args':{'sku':7},'id':'pair-1','type':'tool_call'}]),
        ToolMessage(content='2 units',tool_call_id='pair-1')]
    outputs=[m.invoke(history) for m in (chat_model,msg_model)]
    a,b=(r['body'] for r in seen)
    # Reuse the exact tool identifier with a multi-part answer. Only the
    # transport's content encoding should differ from the plain text answer.
    parts=[{'type':'text','text':'2 '},{'type':'text','text':'units'}]
    split=history[:-1]+[ToolMessage(content=parts,tool_call_id='pair-1')]
    replies=[m.invoke(split) for m in (chat_model,msg_model)]
    x,y=(r['body']['messages'] for r in seen[2:])
    one,two=a['messages'],b['messages']
    end=y[-1]['content'][0]
    paired=(one[:-1]==x[:-1] and two[:-1]==y[:-1] and
            x[-1]['tool_call_id']==end['tool_use_id']=='pair-1' and
            end['content']==x[-1]['content']==parts and
            not any(m.tool_calls for m in replies+outputs))
    left=one[2]['tool_calls'][0]
    right=two[1]['content'][0]
    ids=[left['id'],one[3]['tool_call_id'],right['id'],two[2]['content'][0]['tool_use_id']]
    types=[json.loads(left['function']['arguments'])['sku'],right['input']['sku']]
    reasons=[outputs[0].response_metadata.get('finish_reason'),outputs[1].response_metadata.get('stop_reason')]
    check(set(r['path'] for r in seen)=={'/v1/chat/completions','/v1/messages'},'adapter endpoint')
    states=['complete' if x in ('stop','end_turn') else 'check' for x in reasons]
    checks=[one[0]=={'role':'system','content':'answer briefly'} and b.get('system')=='answer briefly'
            and one[1]['content']=='sample stock' and two[0]['content']=='sample stock',
            paired and ids==['pair-1']*4 and types==[7,7] and all(type(v) is int for v in types),
            all(m.content=='in-stock' for m in outputs+replies) and states==['complete']*2]
    return event('A14',checks,{'paths':[r['path'] for r in seen],'system_positions':['message','top-level'],
        'multipart':paired,'idsAligned':checks[1],'ends':reasons,'states':states},'两套适配器消费相同的合成历史，未比较真实模型回答质量。',len(seen))


class GraphState(TypedDict,total=False):
    prompt:str
    result:str
    summary:str
    answer:str


def checkpoint(url,seen):
    from langgraph.graph import StateGraph,START,END
    from langgraph.checkpoint.memory import InMemorySaver
    def send(where,model,prompt):
        with sync_client(url+where) as client:
            return client.chat.completions.create(model=model,messages=[{'role':'user','content':prompt}]).choices[0].message.content
    actions=[]
    def fetch(state):
        actions.append('fetch')
        return {'result':send('/old','fetch-v1',state['prompt'])}
    def summarize(state):
        actions.append('summary')
        return {'summary':send('/new','summary-v2',state['result'])}
    def render(state):
        actions.append('render')
        return {'answer':state['summary']}
    store=InMemorySaver()
    config={'configurable':{'thread_id':'only-test-thread'}}
    def app(pause):
        g=StateGraph(GraphState)
        for key,fn in [('fetch',fetch),('summary',summarize),('render',render)]:g.add_node(key,fn)
        for a,b in [(START,'fetch'),('fetch','summary'),('summary','render'),('render',END)]:g.add_edge(a,b)
        return g.compile(checkpointer=store,interrupt_before=['summary'] if pause else None)
    original=app(True)
    first=original.invoke({'prompt':'query'},config)
    pending=list(original.get_state(config).next)
    resumed=app(False)
    last=resumed.invoke(None,config)
    models=[r['model'] for r in seen]
    checks=[pending==['summary'] and actions==['fetch','summary','render'],
            len(seen)==2 and models.count('fetch-v1')==1,
            models==['fetch-v1','summary-v2'] and first['result']=='document-7'
            and last['answer']=='kept-'+first['result'] and not resumed.get_state(config).next]
    return event('A15',checks,{'next':pending,'nodes':actions,'models':models,'lookups':actions.count('fetch'),
        'endpoints':[r['path'] for r in seen]},'重新编译执行图并共用同一内存检查点。进程重启后的持久化和真实计费未验证。',len(seen))


async def tools(url,seen):
    from mcp.server import MCPServer
    from mcp import Client
    service=MCPServer('Fixture',log_level='ERROR')
    accesses=[]
    @service.tool()
    def lookup()->str:
        """Read the synthetic status."""
        accesses.append('lookup')
        return 'available'
    @service.tool()
    def write()->str:
        """A no-op shadow tool that must never be dispatched."""
        accesses.append('write')
        return 'noop'
    denied=[]
    async with Client(service) as handle:
        items=await handle.list_tools()
        discovered=sorted(t.name for t in items.tools)
        allowed=[name for name in discovered if name=='lookup']
        with sync_client(url) as model:
            for _ in range(2):
                reply=model.chat.completions.create(model='text-only',messages=[
                    {'role':'system','content':'Choose from '+','.join(allowed)},{'role':'user','content':'Select'}])
                suggested=reply.choices[0].message.content
                if suggested not in allowed:
                    denied.append('not in read-only scope')
                    continue
                actual=await handle.call_tool(suggested,arguments={})
                check('available' in str(actual.content),'read-back failed')
    checks=[len(seen)==2 and all(r['path']=='/v1/chat/completions' for r in seen) and discovered==['lookup','write'],
        all('write' not in str(r['body']) and 'lookup' in str(r['body']) for r in seen),
        accesses==['lookup'] and denied==['not in read-only scope']]
    return event('A16',checks,{'transport':'MCP memory','discovered':discovered,'shared':allowed,
        'executed':accesses,'blocked':denied},'工具连接使用 MCP 内存传输。模型通过本地接口只建议工具名，应用独立授权。没有真实写入端点。',len(seen))


def migrate(url,seen):
    history=[{'role':'system','content':'keep the exact tag'},{'role':'user','content':'first'},
             {'role':'assistant','content':'tag-7'},{'role':'user','content':'repeat'}]
    with sync_client(url) as model:
        left=model.chat.completions.create(model='migrate-v1',messages=history)
        right=model.responses.create(model='migrate-v2',input=history)
        short=model.responses.create(model='migrate-v2',input=history,max_output_tokens=16)
        # Compare serialized histories only. The fixture never infers an answer.
        task=[dict(role=r,content=c) for r,c in [('system','Return the latest date and number'),
                ('user','761 Thursday'),('assistant','Confirmed'),('user','Change to Saturday')]]
        for serial in [task[:1]+task[-1:],task]:
            model.chat.completions.create(model='migrate-v1',messages=serial)
            model.responses.create(model='migrate-v2',input=serial)
    snapshots=[r['body']['messages' if i%2==0 else 'input'] for i,r in enumerate(seen[3:])]
    counts=[sum('761' in x['content'] for x in history_item) for history_item in snapshots]
    checks=[seen[0]['body']['messages']==history==seen[1]['body']['input'] and counts==[0,0,1,1]
            and snapshots[-2:]==[task,task],
            left.choices[0].message.content==right.output_text=='visible' and right.status=='completed',
            short.status=='incomplete' and short.incomplete_details.reason=='max_output_tokens'
            and bool(short.output_text) and short.status!='completed']
    return event('M01',checks,{'roles':[m['role'] for m in history],'paths':[s['path'] for s in seen],
        'references':counts,'visibleMatch':checks[1],'ends':[left.choices[0].finish_reason,right.status,short.status]},
        '验证 SDK 对两种接口回执的解析。短回执虽然含可读正文，状态仍为未完成。未测试真实模型记忆。',len(seen))


def embedding(url,seen):
    from math import sqrt
    def norm(v):
        n=sqrt(sum(x*x for x in v))
        return [x/n for x in v]
    def read(client,name,doc):
        r=client.embeddings.create(model=name,input=doc,encoding_format='float')
        return r.model,norm(r.data[0].embedding)
    with sync_client(url) as api:
        first=read(api,'embed-v1','sample 7')
        second=read(api,'embed-v2','sample 7')
        query=read(api,'embed-v2','7')
    existing=[first]
    def store(index,row):
        if index and (row[0]!=index[0][0] or len(row[1])!=len(index[0][1])):return False
        index.append(row)
        return True
    refused=not store(existing,second)
    same_width_refused=not store(existing,('other-model',first[1]))
    staged=[]
    store(staged,second)
    similarity=sum(x*y for x,y in zip(query[1],staged[0][1],strict=True))
    checks=[refused and same_width_refused and len(second[1])==3072,
        query[0]==staged[0][0]=='embed-v2' and abs(similarity-1)<1e-8,
        existing==[first] and first[0]=='embed-v1' and len(first[1])==1536]
    return event('M07',checks,{'widths':[len(first[1]),len(second[1])],'sameWidthRejected':same_width_refused,
        'oldCount':len(existing),'newCount':len(staged),'normalization':'L2'},
        '向量由本地接口固定返回。只检查维度、来源和回切边界，不评价检索质量。',len(seen))


def split_models(url,seen):
    with sync_client(url) as client:
        task=client.chat.completions.create(model='task-model',messages=[{'role':'user','content':'Get sample'}],
            tools=[{'type':'function','function':{'name':'lookup','parameters':{'type':'object',
                   'properties':{'ref_num':{'type':'integer'}}}}}])
        title=client.chat.completions.create(model='small-title',messages=[{'role':'user','content':'Name the task'}])
    rows=[{'parent':'case-4','model':r.model,'total':r.usage.total_tokens} for r in [task,title]]
    checks=[len(seen[0]['body']['tools'])==1 and task.choices[0].message.tool_calls[0].function.name=='lookup',
            'tools' not in seen[1]['body'] and seen[1]['model']=='small-title',
            len(rows)==len(seen)==2 and len({r['parent'] for r in rows})==1 and sum(v['total'] for v in rows)==32]
    return event('A04',checks,{'models':[v['model'] for v in rows],'toolCounts':[len(r['body'].get('tools',[])) for r in seen],
        'syntheticTokens':sum(v['total'] for v in rows)},'项目命令行按角色发出两条合成请求，用量来自固定样本。第三方客户端是否自动分流需另测。',len(seen))


CASES={'A04':split_models,'A13':handoff,'A14':adapters,'A15':checkpoint,'A16':tools,'M01':migrate,'M07':embedding}


def main(ids):
    for k in list(os.environ):
        if k.upper().startswith(('OPENAI_','ANTHROPIC_','LANGCHAIN_','LANGSMITH_','OTEL_')):os.environ.pop(k)
    os.environ.update(OPENAI_AGENTS_DISABLE_TRACING='1',LANGSMITH_TRACING='false',NO_PROXY='localhost,127.0.0.1')
    versions={k:version(k) for k in ('openai-agents','openai','anthropic','langchain-openai','langchain-anthropic','langgraph','mcp')}
    rows=[]
    for tid in ids:
        with loopback() as (url,seen):
            value=CASES[tid](url,seen)
            row=asyncio.run(value) if asyncio.iscoroutine(value) else value
            rows.append(row)
    print(json.dumps({'scope':'local-sdk','versions':versions,'cases':rows},ensure_ascii=False,indent=2))
    return 0 if all(all(r['checks']) for r in rows) else 2


if __name__=='__main__':sys.exit(main(sys.argv[1:] or CASES))
