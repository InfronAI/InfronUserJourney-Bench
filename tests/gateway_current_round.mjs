// Exercise the current-only site with network disabled.
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
import {readFileSync,existsSync} from 'node:fs';
import {Script} from 'node:vm';
import assert from 'node:assert/strict';
const {JSDOM,VirtualConsole}=createRequire(resolve('work/dom-lib/fixture.js'))('jsdom');
const root=resolve(process.argv[2]||'work/live_infron/report');
const html=readFileSync(resolve(root,'index.html'),'utf8');
const script=new Script(html.match(/<script>([\s\S]+)<\/script>/)[1]);
for(const url of ['file:///index.html','http://127.0.0.1:8788/']){
 const errors=[],vc=new VirtualConsole();
 vc.on('jsdomError',e=>errors.push(e.message));
 const dom=new JSDOM(html,{url,runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:vc});
 const w=dom.window,d=w.document;
 w.scrollTo=()=>{};
 w.HTMLElement.prototype.scrollIntoView=()=>{};
 w.HTMLMediaElement.prototype.load=w.HTMLMediaElement.prototype.pause=()=>{};
 w.fetch=async()=>({ok:true,json:async()=>({revision:'expired',round:'previous',fullRegression:true})});
 const data=JSON.parse(d.getElementById('bench-data').textContent);
 const q=data.faq.items,results=data.faqRun.rows;
 assert(data.currentRound&&!data.blackbox&&!data.regression&&!Object.keys(data.runs).length);
 assert.equal(Object.keys(q).length,153);
 assert.equal(Object.keys(data.explorations).length,0);
 assert.equal(data.guides.cases.length,183);
 for(const [k,row] of Object.entries(results)){
   assert.equal(row.round,data.currentRound.id);
   assert(Date.parse(row.reviewedAt)>=Date.parse(data.currentRound.start));
   assert.equal(row.assertions.length,q[k].criteria.length);
 }
 script.runInContext(dom.getInternalVMContext());
 async function visit(hash){
   dom.reconfigure({url:url+'#'+hash});w.dispatchEvent(new w.Event('hashchange'));
   await new Promise(r=>w.setTimeout(r,0));
   assert.deepEqual(errors,[],hash);
   assert.equal(d.title,'JourneyBench');
   assert.equal(d.querySelectorAll('h1').length,1,hash);
   assert.doesNotMatch(d.querySelector('main').textContent,/undefined|NaN|\[object Object\]/,hash);
   assert(!d.querySelector('[data-full-run]'));
   for(const a of d.querySelectorAll('[href^="gw/"],[src^="gw/"]')){
      const path=(a.getAttribute('href')||a.getAttribute('src')).split('#')[0];
      assert(existsSync(resolve(root,path)),hash+' '+path);
   }
 }
 for(const hash of ['scenes','scenes/roles','records/faq','records/requests','records/blackbox','scenes/dashboard','scenes/errors','scenes/features','scenes/consistency','scenes/consistency/C03','compare','method','connect']){
   await visit(hash);
   if(hash==='records/faq'){
     assert.equal(d.querySelectorAll('[data-run-id]').length,Object.keys(results).length);
     const sample=Object.values(results).flatMap(r=>r.receipts||[]).at(0);
     if(sample){
       const input=d.getElementById('run-search');
       input.value=sample.ref;
       input.dispatchEvent(new w.Event('input'));
       const hits=Object.values(results).filter(row=>row.receipts.some(e=>e.ref===sample.ref));
       assert.deepEqual([...d.querySelectorAll('[data-run-id]')].map(el=>el.dataset.runId).sort(),hits.map(e=>e.id).sort());
     }
   }
 }
 await visit('records/faq/issues');
 assert.equal(d.querySelectorAll('[data-run-id]').length,Object.values(results).filter(r=>r.status==='有问题').length);
 const ledger=data.currentRound.requests;
 assert.equal(new Set(ledger.map(e=>e.id)).size,ledger.length);
 const byRef=new Map(ledger.map(e=>[e.ref,e]));
 assert.equal(byRef.size,ledger.length);
 for(const k of Object.keys(q)){
   await visit('task/'+k+'/check');
   const result=results[k],pane=d.querySelector('[data-run-panel]');
   if(!result)continue;
   assert.equal(pane?.getAttribute('data-run-panel'),k);
   for(const entry of result.receipts){
     const req=byRef.get(entry.ref);
     assert.equal(req?.id,entry.id);
     assert(req.tasks.includes(k));
     assert.equal(req.meteredUsd,entry.meteredUsd);
   }
   const preview=result.observations?.requestPreview;
   if(preview){
     const select=pane.querySelector('[data-preview-pick]');
     assert.equal(select.options.length,preview.samples.length);
     assert.equal(pane.querySelector('.request-preview').open,true);
     assert.match(pane.textContent,/debug_info\.request\.http\.body/);
     for(const sample of preview.samples){
       select.value=sample.id;
       select.dispatchEvent(new w.Event('change',{bubbles:true}));
       const table=pane.querySelector('[data-preview-fields]');
       assert(table.textContent.includes(sample.ref));
       assert(table.textContent.includes(sample.output));
       if(sample.step){
         assert.equal(table.querySelector('[data-frame-seq]').dataset.frameSeq,String(sample.step));
         assert(result.recording.steps[sample.step-1].label.includes(sample.id));
       }
       const rows=[...table.querySelectorAll('tbody tr')].map(row=>[...row.cells].map(c=>c.textContent));
       assert(!rows.some(r=>r[0]==='messages'||r[0]==='headers'));
       if(sample.id==='PV06')assert.deepEqual(rows.find(r=>r[0]==='stream'),['stream','false','未出现','预览省略']);
       if(sample.id==='PV08')assert.deepEqual(rows.find(r=>r[0]==='stop'),['stop','null','未出现','预览省略']);
       if(sample.id==='PV19')assert.deepEqual(rows.find(r=>r[0]==='stream'),['stream','true','true','一致']);
       if(!sample.hasRequest)assert.match(table.textContent,/无预览/);
       if(sample.hasRequest&&!sample.path)assert.match(table.textContent,/未提取/);
     }
   }
   if(result.observations?.dashboard?.length)assert.match(pane.textContent,/Dashboard 日志核对/);
   if(result.observations?.decisionDetails?.length)assert.match(pane.textContent,/Dashboard 路由决策/);
   if(result.receipts?.length)assert.match(pane.textContent,/录制(前|期间|后)发起/);
 }
 console.log(url,Object.keys(q).length,Object.keys(results).length);
 w.close();
}
