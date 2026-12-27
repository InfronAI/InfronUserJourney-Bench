/** A09, A12, A18. Local API adapter and offline component checks in fresh state.
 * Run only in a clean temporary directory. The adapter reads .env at import.
 */
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {createServer} from 'node:http';
import {once} from 'node:events';
import {readFileSync,existsSync} from 'node:fs';
import {resolve,join} from 'node:path';

const [adapters,libraries]=process.argv.slice(2).map(p=>resolve(p));
assert.ok(!existsSync('.env') && !existsSync('node_modules'),'Use an empty temporary directory');
const req=createRequire(join(adapters,'fixture.js'));
const modules=createRequire(join(libraries,'fixture.js'));
const version=(folder,name)=>JSON.parse(readFileSync(join(folder,'node_modules',name,'package.json'),'utf8')).version;
const yaml=req('yaml');
const ts=req('typescript');
const {configYamlSchema,modelSchema,convertJsonToYamlConfig}=await import(req.resolve('@continuedev/config-yaml'));
const {constructLlmApi}=await import(req.resolve('@continuedev/openai-adapters'));
const {Workflow,NodeOperationError}=modules('n8n-workflow');
const versions={
  'Continue Adapter':version(adapters,'@continuedev/openai-adapters'),
  'Continue Config':version(adapters,'@continuedev/config-yaml'),
  'n8n Workflow':version(libraries,'n8n-workflow'),
  'TypeScript':ts.version,
  'Node.js':process.versions.node,
  'yaml':version(adapters,'yaml')
};


const prefix='export function triple(n: number): number {\n  return ';
const suffix=';\n}\nconst sample: number = triple(3);\n';
const span='n * 3';
const explanation='Returns three times its input.';
function diagnostics(source){
  // Check semantics as well as parsing. Keep the file and compiler output in memory.
  const file=resolve('fixture.ts');
  const opts={strict:true,noEmit:true,noResolve:true,types:[],target:ts.ScriptTarget.ES2022,skipLibCheck:true};
  const host=ts.createCompilerHost(opts);
  const load=host.getSourceFile.bind(host);
  host.getSourceFile=(p,...args)=>p===file?ts.createSourceFile(p,source,opts.target,true):load(p,...args);
  const program=ts.createProgram([file],opts,host);
  const item=program.getSourceFile(file);
  assert.ok(item);
  return [...program.getSyntacticDiagnostics(item),...program.getSemanticDiagnostics(item)].map(d=>d.code);
}

async function splitModels(){
  const seen=[];
  const http=createServer(async (request,response)=>{
    if(request.method!=='POST'||request.socket.remoteAddress!=='127.0.0.1'||seen.length>=3){
      response.writeHead(405).end();
      return;
    }
    const chunks=[];
    let bytes=0;
    for await(const b of request){
      bytes+=b.length;
      if(bytes>32768){response.writeHead(413).end();return}
      chunks.push(b);
    }
    const req=JSON.parse(Buffer.concat(chunks).toString('utf8'));
    const path=request.url;
    const {model}=req;
    const fill=path==='/code/v1/fim/completions' && model==='code-local' && req.stream===true
      && req.prompt===prefix && req.suffix===suffix && !('messages' in req);
    const chat=path==='/chat/v1/chat/completions' && model==='chat-local' && !req.stream &&
      req.messages?.[0]?.content==='Explain triple.' && !('suffix' in req) && !('prompt' in req);
    const valid=fill||chat;
    const usage={prompt_tokens:fill?20:8,completion_tokens:fill?3:6,total_tokens:fill?23:14};
    seen.push({model,path,promptAndSuffix:!!fill,chatOnly:!!chat,status:valid?200:404,
      tokens:valid?usage.total_tokens:0});
    if(!valid){
      response.writeHead(404,{'Content-Type':'application/json'});
      response.end(JSON.stringify({error:{message:'No FIM route here',code:'missing_route'}}));
      return;
    }
    const base={id:'chatcmpl-local',model,created:123,usage};
    if(fill){
      const frame={...base,object:'chat.completion.chunk',
        choices:[{index:0,delta:{content:span},finish_reason:'stop'}]};
      response.writeHead(200,{'Content-Type':'text/event-stream'});
      response.end('data: '+JSON.stringify(frame)+'\n\ndata: [DONE]\n\n');
    }else{
      response.writeHead(200,{'Content-Type':'application/json'});
      response.end(JSON.stringify({...base,object:'chat.completion',
        choices:[{index:0,finish_reason:'stop',message:{role:'assistant',content:explanation}}]}));
    }
  });
  http.listen(0,'127.0.0.1');
  await once(http,'listening');
  try{
    const url=`http://127.0.0.1:${http.address().port}`;
    const legacy={models:[{title:'Talk',model:'chat-local',apiBase:url+'/chat/v1/',provider:'openai'}],
      tabAutocompleteModel:{title:'Type',model:'code-local',apiBase:url+'/code/v1/',provider:'openai'}};
    const {models}=configYamlSchema.parse(yaml.parse(yaml.stringify(convertJsonToYamlConfig(legacy))));
    const role=key=>models.find(m=>m.roles.length===1 && m.roles[0]===key);
    const code=role('autocomplete'),talk=role('chat');
    assert.equal(code.apiBase,url+'/code/v1/');
    assert.equal(talk.apiBase,url+'/chat/v1/');
    const client=cfg=>constructLlmApi({...cfg,apiKey:'local-example'});
    async function complete(apiBase){
      const api=client({...code,apiBase});
      let result='';
      for await(const c of api.fimStream({model:code.model,prompt:prefix,suffix,stream:true},AbortSignal.timeout(4500))){
        result+=c.choices[0].delta.content;
      }
      return result;
    }
    let rejected=false;
    try{rejected=(await complete(code.apiBase.slice(0,-1)))!==span}
    catch{rejected=true}
    const inserted=await complete(code.apiBase);
    const reply=await client(talk).chatCompletionNonStream({model:talk.model,
      messages:[{role:'user',content:'Explain triple.'}],stream:false},AbortSignal.timeout(4500));
    const errors=diagnostics(prefix+inserted+suffix);
    const negative=diagnostics(prefix+'"not a number"'+suffix);
    const checks=[rejected && seen.length===3 && seen[0].status===404 && seen[0].path==='/code/fim/completions'
      && seen[1].promptAndSuffix && seen[2].chatOnly,inserted===span && !inserted.includes(suffix) &&
      errors.length===0 && negative.includes(2322),reply.choices[0].message.content===explanation &&
      reply.usage.total_tokens===14 && seen[1].tokens===23];
    return {id:'A09',mode:'local-sdk',client:'Continue Adapter',version:versions['Continue Adapter'],
      requests:seen.length,checks,evidence:{requests:seen,insertedCharacters:inserted.length,
        typeErrors:errors,negativeTypeErrors:negative,roles:models.map(m=>m.roles[0])},
      summary:'补全地址少了末尾斜杠，实际请求少了一层 v1，样本端返回 404。补齐后前缀和后缀分开传送，插入 5 个字符，通过 TypeScript 类型检查。聊天模型单独返回解释，两次成功回执分别为 23、14 个令牌。',
      limit:'实际运行 Continue 的配置库和 OpenAI 适配器，由本地程序按角色分发请求。没有运行编辑器或线上补全模型。路径差异只针对这版适配器。'};
  }finally{
    http.closeAllConnections();
    http.close();
  }
}
function fieldIssue(schemaError,path){
  return schemaError.issues.some(e=>
    e.code==='invalid_type'&&e.path.join('.')===path&&e.received==='undefined'||
    (e.unionErrors||[]).some(inner=>fieldIssue(inner,path)));
}
function upgrade(){
  const before=yaml.stringify({name:'Fixture',version:'1.0.0',models:[
    {name:'Helper',model:'help-v1',providerName:'openai',roles:['chat']}]});
  function legacy(body){
    const cfg=yaml.parse(body);
    assert.equal(cfg.version,'1.0.0');
    assert.equal(cfg.models.length,1);
    const m=cfg.models[0];
    assert.equal(m.providerName,'openai');
    assert.equal(m.provider,undefined);
    return m.model;
  }
  const first=legacy(before);
  const copy=yaml.parse(before);
  const broken=modelSchema.safeParse(copy.models[0]);
  assert.ok(!broken.success);
  const required=fieldIssue(broken.error,'provider');
  const {providerName,...rest}=copy.models[0];
  copy.models[0]={...rest,provider:providerName};
  const reloaded=configYamlSchema.parse(yaml.parse(yaml.stringify(copy))).models;
  const healthy=reloaded.length===1 && reloaded[0].provider===providerName && reloaded[0].model===first;
  const rollback=legacy(before);
  const unchanged=yaml.parse(before).models[0].providerName===providerName;
  return {id:'A12',mode:'local-contract',client:'Continue Config',version:versions['Continue Config'],
    requests:0,checks:[required,healthy,unchanged && first===rollback],
    evidence:{legacy:'fixture 1.0.0',error:required?'models[0].provider':null,
      migrated:'providerName → provider',original:first,reloaded:reloaded.map(m=>m.model),rollback,unchanged},
    summary:'新版配置校验提示缺少 provider。只在内存副本迁移一个字段，重新加载后能从列表找到 help-v1，原副本仍通过旧格式检查。',
    limit:'旧格式和字段改名是合成故障。新版使用真实配置库，未安装两代编辑器插件，不能据此推断 Continue 曾发生这次升级问题。'};
}
function queue(){
  // In-memory graph and error metadata only. No n8n instance, trigger or external sink.
  const sample={id:'fixture',name:'Review',active:false,
    nodes:['Check','Sink','Retry'].map((name,i)=>({id:String(i),name,type:'fixture.noop',
      typeVersion:1,parameters:{},position:[250*i,100]})),
    connections:{Check:{main:[[{node:'Sink',type:'main',index:0}],[{node:'Retry',type:'main',index:0}]]}}};
  const copy=JSON.parse(JSON.stringify(sample));
  assert.equal(copy.active,false);
  assert.ok(copy.nodes.every(n=>n.type==='fixture.noop' && !n.credentials));
  const flow=new Workflow({...copy,nodeTypes:{getByNameAndVersion(type){
    assert.equal(type,'fixture.noop');
    return {description:{properties:[]}};
  }}});
  assert.deepEqual(flow.getChildNodes('Check').sort(),['Retry','Sink']);
  assert.deepEqual(flow.getParentNodes('Retry'),['Check']);
  const tickets=[{id:'J1',category:'shipping'},{id:'J2',category:5}];
  const pending=new Map(),writes=[],errors=[],attempts=[];
  const record=(row,index)=>{
    const branch=typeof row.category==='string'?0:1;
    const edge=flow.connectionsBySourceNode.Check.main[branch][0].node;
    attempts.push({id:row.id,to:edge});
    if(edge==='Retry'){
      const e=new NodeOperationError(flow.getNode('Check'),'Expected a string',
        {itemIndex:index,description:'category'});
      const item={id:row.id,node:e.node.name,field:e.description,item:e.context.itemIndex};
      pending.set(row.id,item);
      errors.push(item);
    }else if(edge==='Sink'){
      if(writes.includes(row.id))return;
      writes.push(row.id);
      pending.delete(row.id);
    }else throw new Error('Unexpected branch');
  };
  tickets.forEach(record);
  const pre=[...writes],replay=[...pending.values()];
  for(const row of replay){
    assert.equal(tickets[row.item].id,row.id);
    const corrected={...tickets[row.item],category:'billing'};
    record(corrected,row.item);
    record(corrected,row.item); // explicitly exercise duplicate delivery
  }
  return {id:'A18',mode:'local-contract',client:'n8n Workflow',version:versions['n8n Workflow'],requests:0,
    checks:[pre.length===1&&pre[0]==='J1',replay.length===1&&replay[0].id==='J2'&&replay[0].node==='Check'&&
      replay[0].field==='category'&&replay[0].item===1,writes.join(',')==='J1,J2'&&pending.size===0&&
      attempts.filter(a=>a.id==='J1').length===1],
    evidence:{active:flow.active,before:pre,errors,attempts,writes,remaining:pending.size},
    summary:'第一张工单只入箱一次。第二张的 category 为数字，错误队列保留节点、字段和序号。修正后仅重放第二张，再模拟一次重复投递，最终只有两条记录。',
    limit:'使用 n8n 的工作流图和节点异常类。分支判定、队列和去重在本地代码执行。未启动服务、启用工作流或验证 Error Trigger 自动触发。'};
}
const cases=[await splitModels(),upgrade(),queue()];
console.log(JSON.stringify({versions,cases},null,2));
if(cases.some(r=>r.checks.some(v=>v!==true)))process.exitCode=1;
