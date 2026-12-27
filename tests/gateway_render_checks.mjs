// Exercise the shipped HTML-generating functions without a browser, network or disk writes.
import assert from 'node:assert/strict';
import {existsSync,readFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import vm from 'node:vm';
const root=resolve(process.argv[2]||'work/live_infron/report');
const html=readFileSync(join(root,'index.html'),'utf8');
const body=html.match(/<script type="application\/json" id="bench-data">(.+)<\/script>/)[1];
const js=html.match(/<script>([\s\S]+)<\/script>/)[1];
new vm.Script(js);
const safeData=JSON.parse(body);
const render=js.slice(0,js.indexOf('let playOnOpen=false;'));
assert.ok(render.length>4000);
function run(rootUrl){
  const results={};
  const state={URL,URLSearchParams,location:new URL(rootUrl),
    document:{querySelector(s){return s==='#bench-data'?{textContent:body}:null}},
    collect(label,markup){assert.equal(typeof markup,'string');results[label]=markup;}};
  vm.runInNewContext(render+`
    collect('home',home());
    collect('records/faq',runDirectory(''));
    for(const q of Object.values(faq))collect('task/'+q.id,tasks[q.id]?taskPage(tasks[q.id]):plannedPage(q));
    for(const t of C.tasks){
      const pool=comparisonRows(t);
      collect('compare/'+t.id,comparePage(t));
      if(pool.length>1)collect('result/'+t.id,comparePage(t,pool.map(sourceKey).join(',')));
    }
    collect('export',JSON.stringify(Object.keys(D.faqRun.rows)));
    // Generate a second subject only inside the renderer test. No fixture is published.
    const g=journal[0], item=g.rows[0];
    const second={...item,site:'openrouter',name:'OpenRouter',media:{...item.media,actions:4}};
    const first={...item,media:{...item.media,actions:2}};
    collect('result/fixture',comparisonResults(g.t,[first,second]));
    collect('method',methodPage());
    for(const platform of platformList)collect('connect/'+platform.id,connectionPage(platform.id));
    for(const role of mailboxRoles)collect('mail/'+role.id,connectionPage('mail',role.id));
  `,state);
  const list=JSON.parse(results.export);
  const files=JSON.parse(readFileSync(join(root,'gw/records.json'),'utf8'));
  assert.deepEqual(list,files.map(f=>f.taskId));
  assert.equal(list.length,new Set(list).size);
  assert.equal((results.home.match(/class="taskrow"/g)||[]).length,153);
  assert.equal(Object.keys(results).filter(k=>k.startsWith('task/')).length,153);
  for(const [name,markup] of Object.entries(results)){
    if(name==='export')continue;
    assert.doesNotMatch(markup,/undefined|\[object Object\]|NaN/,name);
    for(const [,path] of markup.matchAll(/(?:src|href|poster)="(gw\/[^"]+)"/g))assert(existsSync(join(root,path.split('#')[0])),path);
    if(name.startsWith('task/')){
      const id=name.slice(5),complete=list.includes(id);
      assert(markup.includes('角色与条件')&&markup.includes('验收条件'));
      assert.equal(markup.includes('data-run-panel='),complete,name);
      assert.equal(markup.includes('data-blackbox='),Object.hasOwn(safeData.blackbox.rows,id),name);
      assert.equal(markup.includes('data-review-film'),!!safeData.blackbox.rows[id]?.steps.length,name);
      assert.equal(markup.includes('data-policy-result='),!!safeData.policyTests[id],name);
      assert.equal((markup.match(/data-retest="/g)||[]).length,1);
      assert.doesNotMatch(markup,/原有覆盖与验证缺口|反馈与待核实说明|部分核验|仅隔离/);
      const parts=['class="mission-card"','验收条件','测试流程 ·'];
      if(complete)parts.push('data-run-panel=','id="run-movie"','class="accept-checks"');
      const order=parts.map(s=>markup.indexOf(s));
      assert(order.every((v,i)=>v>=0&&(!i||v>order[i-1])),name);
    }
    if(name.startsWith('result/')){
      assert(markup.includes('data-metric="actions"')&&markup.includes('data-metric="duration"'));
    }
  }
  assert(Object.keys(results).filter(k=>k.startsWith('result/')).length>0);
  assert.deepEqual(Object.keys(safeData.faqRun.rows),list);
  console.log({protocol:state.location.protocol,views:Object.keys(results).length,records:list.length});
}
run('http://127.0.0.1:8788/');
run('file:///offline/index.html');
