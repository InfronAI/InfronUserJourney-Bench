// Optional DOM regression checks. Only execute the project's local bundle in memory.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {Script} from 'node:vm';
const {JSDOM,VirtualConsole}=createRequire(resolve(process.argv[2]||'.','fixture.js'))('jsdom');
const file=resolve(process.argv[3]||'work/live_infron/report','index.html');
const html=readFileSync(file,'utf8');
const js=new Script(html.match(/<script>([\s\S]+)<\/script>/)[1],{filename:'local-benchmark.js'});
// JSDOM does not implement layout or video. Exercise hash routing, DOM events and state only.
async function run(url,section){
  const errors=[];
  const virtualConsole=new VirtualConsole();
  virtualConsole.on('jsdomError',err=>errors.push(err.message));
  const dom=new JSDOM(html,{url,virtualConsole,runScripts:'outside-only',pretendToBeVisual:true});
  const w=dom.window,d=w.document;
  assert.equal(d.title,'JourneyBench');
  w.scrollTo=()=>{};
  w.HTMLDialogElement.prototype.showModal??=function(){this.open=true};
  w.HTMLDialogElement.prototype.close??=function(){this.open=false};
  w.HTMLMediaElement.prototype.pause=w.HTMLMediaElement.prototype.load=()=>{};
  w.HTMLElement.prototype.scrollIntoView=()=>{};
  w.fetch=()=>{throw new Error('Unexpected network access')};
  const one=sel=>{const node=d.querySelector(sel);assert.ok(node,sel+' @ '+w.location.hash);return node};
  const all=sel=>[...d.querySelectorAll(sel)];
  const data=JSON.parse(one('#bench-data').textContent);
  const choose=(sel,value,kind='change')=>{
    const el=one(sel);el.value=String(value);assert.equal(el.value,String(value));
    el.dispatchEvent(new w.Event(kind,{bubbles:true}));
  };
  // Match real browser event-loop turns so a suite does not retain hundreds of
  // detached video trees through queued toggle events and fetch continuations.
  const drain=()=>new Promise(done=>w.setTimeout(done,0));
  const visit=hash=>{
    dom.reconfigure({url:new URL('#'+hash,url).href});
    w.dispatchEvent(new w.Event('hashchange'));
    assert.equal(d.title,'JourneyBench',hash);
    assert.deepEqual(errors,[],hash);
    assert.equal(all('main h1').length,1,hash);
    assert.equal(all('#mast [aria-current=page]').length,1,hash);
    assert.ok(!/undefined|\[object Object\]|NaN/.test(one('main').textContent),hash);
  };
  try{
    js.runInContext(dom.getInternalVMContext(),{timeout:15000});
    assert.equal(all('.taskrow').length,153);
    const catalog=data.faq.items;
    const runIds=()=>all('[data-run-id]').map(a=>a.dataset.runId).sort();
    const {rows:current,events}=data.faqRun;
    assert.equal(Object.keys(data.policyTests).length,13);
    assert.ok(Object.keys(data.policyTests).every(k=>!current[k]));
    const ids=Object.keys(current);
    const issues=ids.filter(id=>current[id].status==='有问题').sort();
    if(section==='catalog'){
      const viewTabs='.scene-views nav a';
      const verifyView=(roles,source='')=>{
        assert.deepEqual(all(viewTabs).map(a=>a.textContent),['场景分类','角色分类']);
        assert.equal(one(viewTabs+'[aria-current]').textContent,roles?'角色分类':'场景分类');
        assert.equal(one('#scene-source').value,source);
        assert.equal(all('#scene-source option').length,5);
        assert.equal(all('[data-full-run]').length,0);
      };
      const switchView=()=>visit(one(viewTabs+':not([aria-current])').hash.slice(1));
      const questions=()=>all('[data-question]').map(a=>a.dataset.question).sort();
      verifyView(false);
      switchView();
      verifyView(true);
      assert.equal(all('[data-role-group]').length,new Set(Object.values(catalog).map(row=>row.role)).size);
      assert.deepEqual(questions(),Object.keys(catalog).sort());
      for(const card of all('[data-role-group]')){
        const rows=[...card.querySelectorAll('[data-question]')];
        assert.equal(card.querySelector('header span').textContent,rows.length+' 个用例');
        for(const row of rows){
          assert.equal(card.querySelector('h2').textContent,catalog[row.dataset.question].role);
          assert.equal(row.hash,catalog[row.dataset.question].link);
        }
      }
      one('[data-role="backend"]').click();
      const backend=Object.values(catalog).filter(q=>q.roleId==='backend').map(q=>q.id).sort();
      assert.deepEqual(questions(),backend);
      assert.equal(one('#role-picker').value,'backend');
      switchView();
      verifyView(false);
      assert.equal(one('#role').value,'backend');
      assert.deepEqual(questions(),backend);
      switchView();
      choose('#q','不会命中的角色名','input');
      assert.equal(questions().length,0);
      one('.empty [data-act=reset]').click();
      verifyView(true);
      assert.equal(questions().length,153);
      choose('#role-picker','配音导演');
      assert.deepEqual(questions(),Object.values(catalog).filter(q=>q.role==='配音导演').map(q=>q.id));
      if(w.location.protocol==='http:'){
        const target=w.location.hash;
        visit('scenes');
        visit(target.slice(1));
        assert.equal(one('[data-role][aria-pressed=true]').dataset.role,'配音导演');
      }
      one('[data-industry="comics"]').click();
      assert.equal(one('#role-picker').value,'配音导演');
      assert.equal(questions().length,1);
      choose('#role-picker','');
      assert.equal(questions().length,5);
      choose('#model-choice','Veo 3.1');
      assert.deepEqual(questions(),['COM04','COM05']);
      switchView();
      verifyView(false);
      assert.equal(one('#model-choice').value,'Veo 3.1');
      assert.equal(one('.industry-tabs [aria-pressed=true]').dataset.industry,'comics');
      assert.deepEqual(questions(),['COM04','COM05']);
      for(const source of ['dashboard','features','errors','consistency']){
        visit('scenes/'+source);
        verifyView(false,source);
        switchView();
        verifyView(true,source);
        const roles=Object.fromEntries(data.guides.groups.map(g=>[g.id,g]));
        const rows=source==='consistency'?data.coverageRun.audit.cases:data.guides.cases.filter(c=>roles[c.group].area===source);
        const links=all('[data-role-case]');
        assert.deepEqual(links.map(a=>a.dataset.roleCase).sort(),rows.map(c=>c.id).sort());
        for(const a of links){
          const c=rows.find(row=>row.id===a.dataset.roleCase);
          assert.equal(a.hash,'#scenes/'+source+'/'+c.id);
          assert.equal(a.closest('section').querySelector('h2').textContent,c.role||roles[c.group].role);
        }
        switchView();
        verifyView(false,source);
      }
      visit('scenes');
      choose('#q','PROVIDER_OPTIONS_FILTERED_ALL','input');
      assert.equal(one('[data-question="ZDR03"]').hash,'#task/ZDR03');
      one('.filterbar [data-act=reset]').click();
      assert.equal(all('[data-scene]').length,14);
      assert.deepEqual(all('[data-question]').map(a=>a.dataset.question),Object.keys(catalog));
      for(const group of data.faq.groups){
        one('[data-track="'+group.id+'"]').click();
        assert.deepEqual(all('[data-question]').map(a=>a.dataset.question),group.tasks);
      }
      visit('scenes');
      one('.filterbar [data-act=reset]').click();
      choose('#status','faq-issues');
      assert.deepEqual(all('[data-question]').map(a=>a.dataset.question).sort(),issues);
      choose('#status','');
      choose('#area','预算');
      assert.equal(all('.taskrow').length,Object.values(data.journeys).filter(p=>p.area==='预算').length);
      one('.filterbar [data-act=reset]').click();
      assert.equal(all('.run-state').length,ids.length+Object.keys(data.blackbox.rows).length);
      assert.equal(all('.industry-tabs button').length,4);
      for(const [industry,prefix] of [['comics','COM'],['coding','DEV'],['research','RES']]){
        one('[data-industry="'+industry+'"]').click();
        if(w.location.protocol==='http:')assert.equal(w.location.hash,'#scenes/industry/'+industry);
        assert.equal(one('.industry-tabs [aria-pressed=true]').dataset.industry,industry);
        assert.deepEqual(all('[data-question]').map(el=>el.dataset.question).sort(),[1,2,3,4,5].map(n=>prefix+'0'+n));
        const example=prefix+'01';
        one('[data-track="'+catalog[example].group+'"]').click();
        const expected=Object.values(catalog).filter(q=>q.industry===industry&&q.group===catalog[example].group);
        assert.deepEqual(all('[data-question]').map(el=>el.dataset.question),expected.map(q=>q.id));
        visit('task/'+example);
        assert(one('.mission-card').textContent.includes(catalog[example].models));
        assert(!d.querySelector('[data-run-panel],[data-blackbox]'));
        visit('scenes/industry/'+industry);
        assert.equal(all('[data-question]').length,5);
      }
      visit('scenes/industry/comics');
      choose('#model-kind','图生视频');
      assert.deepEqual(all('[data-question]').map(el=>el.dataset.question),['COM04','COM05']);
      choose('#model-choice','Veo 3.1');
      assert.equal(all('#model-choice option').length,3);
      assert.ok(one('[data-question="COM05"] .model-hint').textContent.includes('Veo 3.1'));
      const filterPath=w.location.hash.slice(1);
      visit('task/COM05');
      assert.equal(all('[data-model-stage]').length,4);
      assert.equal(all('[data-model-stage="镜头转动画"] a').length,2);
      assert.ok(one('[data-model-stage="镜头转动画"]').textContent.includes('全部 2 款'));
      one('.model-ids summary').click();
      assert.equal(all('.model-ids[open] code').length,7);
      assert.ok(one('.model-ids').textContent.includes('google/veo3.1/image-to-video'));
      visit(one('.model-ids a[aria-label="Veo 3.1 相关用例"]').hash.slice(1));
      assert.equal(one('#model-choice').value,'Veo 3.1');
      assert.equal(one('#model-kind').value,'');
      assert.deepEqual(all('[data-question]').map(el=>el.dataset.question).sort(),['COM04','COM05']);
      one('.filterbar [data-act=reset]').click();
      assert.equal(all('[data-question]').length,153);
      if(w.location.protocol==='http:'){
        visit(filterPath);
        assert.equal(one('#model-choice').value,'Veo 3.1');
        assert.equal(one('#model-kind').value,'图生视频');
      }else visit('scenes/industry/comics');
      choose('#model-kind','语音识别');
      assert.equal(one('#model-choice').value,'');
      assert.deepEqual(all('[data-question]').map(el=>el.dataset.question),['COM03','COM05']);
      one('[data-reset-model]').click();
      assert.equal(all('[data-question]').length,5);
      visit(filterPath.startsWith('scenes/industry/comics?')?filterPath:'scenes/industry/comics?model=Veo+3.1');
      assert.equal(all('[data-question]').length,2);
      one('.filterbar [data-act=reset]').click();
      assert.equal(all('[data-question]').length,153);
      visit('scenes/industry/research');
      choose('#model-kind','嵌入');
      assert.equal(all('#model-choice option').some(el=>el.value.includes('Reranker')),false);
      visit('scenes');
      choose('#q','google/veo3.1/image-to-video','input');
      assert.ok(one('[data-question="COM05"]'));
      one('.filterbar [data-act=reset]').click();
      choose('#q','Coding','input');
      assert.ok(d.querySelector('[data-question="DEV02"]'));
      visit('records/blackbox');
      assert.equal(all('[data-review-id]').length,28);
      choose('#review-source','receipts');
      assert.equal(all('[data-review-id]').length,19);
      choose('#review-source','site');
      assert.equal(all('[data-review-id]').length,9);
      choose('#review-search','ZDR09','input');
      assert.equal(all('[data-review-id]').length,1);
      visit('task/ZDR09/check');
      assert.equal(one('[data-blackbox] .run-state').textContent,'验收失败');
      one('[data-review-time]').click();
      assert.equal(one('[data-review-film]').currentTime,+one('[data-review-time]').dataset.reviewTime/1000);
      visit('task/F04/check');
      assert.equal(one('[data-blackbox] .run-state').textContent,'未通过');
      assert(!d.querySelector('[data-review-film]'));
      visit('task/CMP02');
      assert.equal(all('.clause-sources a').length,5);
      assert.equal(one('.clause-sources a:nth-of-type(2)').href,'https://infron.ai/privacy-policy');
      assert.equal(all('[data-run-panel]').length,0);
      assert.equal(all('[data-qa-index]').length,7);
      visit('task/API02/check');
      assert.equal(all('[data-seek-seq]').length,current.API02.recording.steps.length);
      assert.equal(all('.preset-setting').length,5);
    }
    if(section==='journal'){
      for(const route of ['records/','records/faq','records/all','records/faq/partial','records/explore','records/coverage']){
        visit(route);
        assert.deepEqual(runIds(),ids.slice().sort());
        assert(!/部分核验|仅隔离|待核实|受限|客户端差异/.test(one('main').textContent));
        assert.equal(all('#run-filter option').length,3);
      }
      choose('#run-filter','issues');
      assert.deepEqual(runIds(),issues);
      choose('#run-filter','verified');
      assert.deepEqual(runIds(),ids.filter(id=>!issues.includes(id)).sort());
      choose('#run-filter','');
      choose('#run-count','1');
      assert.deepEqual(runIds(),ids.filter(id=>current[id].assertions.filter(c=>!c.met).length===1).sort());
      choose('#run-count','');
      choose('#run-search','PS9','input');
      assert.deepEqual(runIds(),['API02']);
      visit('records/faq/issues');
      assert.deepEqual(runIds(),issues);
    }
    if(section==='detail'){
      for(const [id,c] of Object.entries(catalog)){
        visit('task/'+id+'/check');
        assert.equal(one('[data-retest]').dataset.retest,id);
        assert.equal(all('.task-history').length,0);
        const policy=data.policyTests[id];
        assert.equal(all('[data-policy-result]').length,policy?1:0);
        if(policy){
          assert.equal(one('[data-policy-result]').dataset.policyResult,id);
          assert.equal(all('[data-policy-result] .accept-line').length,c.criteria.length);
          assert.deepEqual(policy.assertions.map(a=>a.expected),c.criteria);
        }
        const row=current[id];
        assert.equal(all('[data-run-panel]').length,row?1:0);
        if(!row){assert.equal(all('#run-movie').length,0);await drain();continue}
        assert.equal(one('.run-state').textContent,row.status);
        assert.equal(all('.accept-line').length,3);
        for(const [i,a] of row.assertions.entries()){
          assert.equal(a.expected,c.criteria[i]);
          assert(all('.accept-line')[i].textContent.includes(a.actual));
        }
        assert.equal(row.status,row.assertions.every(a=>a.met)?'没问题':'有问题');
        const tx=row.observations?.transactions||{};
        assert.equal(all('[data-bill]').length,Object.keys(tx).length);
        for(const [id,entry] of Object.entries(tx)){
          const bill=one('[data-bill="'+id+'"]');
          assert(bill.textContent.includes(entry.ref)&&bill.textContent.includes(entry.charged));
          const film=data.faqRun.films[row.films[0]];
          const step=film.steps.find(s=>s.sample===id);
          assert.equal(bill.querySelector('button').dataset.frameSeq,String(step.seq));
          assert(film.steps.every(s=>Object.hasOwn(tx,s.sample)));
        }
        const movies=row.films.map(code=>data.faqRun.films[code]).concat(row.recording);
        for(const [n,film] of movies.entries()){
          if(n)one('[data-clip="'+n+'"]').click();
          const video=one('#run-movie');
          assert.equal(video.getAttribute('src'),'gw/'+film.movie);
          assert.equal(all('[data-seek-seq]').length,film.steps.length);
          const idx=film.steps.length-1;
          video.currentTime=(film.steps[idx].ms+1)/1000;
          video.dispatchEvent(new w.Event('timeupdate'));
          assert.equal(one('[data-seek-seq][aria-current="step"]').dataset.seekSeq,String(idx+1));
          video.currentTime=0;
          video.dispatchEvent(new w.Event('seeked'));
          assert.equal(one('[data-seek-seq][aria-current="step"]').dataset.seekSeq,'1');
        }
        await drain();
      }
      visit('task/T08/check');
      assert.equal(all('a[href*="/docs/support/contact-us#technical-support"]').length>0,true);
      assert.equal(one('[data-run-panel]').dataset.runPanel,'T08');
      visit('task/ZDR11/check');
      one('[data-clip="1"]').click();
      one('[data-frame-seq]').click();
      assert.equal(one('[data-clip="0"]').getAttribute('aria-pressed'),'true');
      assert.equal(all('.run-nodes tbody tr').length,6);
      visit('compare');
      assert.ok(all('#compare-task option').length>1);
      choose('#compare-task','G03');
      assert.equal(one('#compare-task').value,'G03');
      assert.ok(one('[data-act="generate"]').disabled);
      visit('method');
      assert.equal(all('.method-grid>section').length,4);
      visit('connect/mail/test');
      await drain();
      assert(one('.settings-offline'));
    }
    if(section==='explore'){
      visit('scenes/dashboard/presets');
      assert.equal(all('[data-guide-case]').length,data.guides.cases.filter(c=>c.group==='presets').length);
      choose('#guide-filter','gap');
      assert(all('[data-guide-case]').length>0);
      assert.equal(all('[data-guide-case] .doc-grade[data-grade="guide"]').length,0);
      visit('scenes/errors');
      choose('#guide-search','PROVIDER_OPTIONS_FILTERED_ALL','input');
      assert(one('[data-guide-case="X22"]').textContent.includes('DataPolicyFilter'));
      one('#guide-reset').click();
      assert.equal(all('[data-guide-case]').length,61);
      choose('#guide-search','realtime_session_limit_reached','input');
      assert.equal(one('[data-guide-case]').dataset.guideCase,'X46');
      visit('scenes/dashboard/P20');
      assert(one('[data-guide-case="P20"]').open);
      assert(one('[data-guide-case="P20"] a[href="#task/API02/check"]'));
      const chapter=data.coverageRun.rows.P20;
      assert.equal(one('[data-chapter="P20"] video').getAttribute('src'),'gw/'+chapter.movie);
      assert.equal(one('[data-chapter="P20"] video').currentTime,chapter.ms/1000);
      assert.equal(all('[data-chapter="P20"] [data-chapter-step]').length,2);
      visit('scenes/consistency');
      const audit=data.coverageRun.audit;
      assert.equal(all('[data-finding]').length,audit.findings.length);
      choose('#dr-grade','error');
      assert.equal(all('[data-finding]').length,audit.stats.results.error);
      choose('#dr-search','min_completion_price','input');
      assert.equal(all('[data-finding]').length,1);
      one('#dr-clear').click();
      assert.equal(all('[data-finding]').length,audit.findings.length);
      visit('scenes/consistency/pages');
      assert.equal(all('[data-review-page]').length,audit.pages.length);
      choose('#dr-scope','broken');
      assert.equal(all('[data-review-page]').length,6);
      for(const c of audit.cases){
        visit('scenes/consistency/'+c.id);
        assert.equal(one('#run-movie').getAttribute('src'),'gw/'+data.coverageRun.films[c.id].movie);
        assert.equal(all('[data-seek-seq]').length,data.coverageRun.films[c.id].steps.length);
        assert.equal(one('[data-seek-seq][aria-current="step"]').dataset.seekSeq,'1');
        one('[data-frame-seq]').click();
        assert.equal(one('[data-seek-seq][aria-current="step"]').dataset.seekSeq,one('[data-frame-seq]').dataset.frameSeq);
      }
      visit('records/requests');
      const ledger=data.faqRun.ledger;
      assert.equal(all('[data-ledger-row]').length,ledger.activity.calls);
      assert.equal(new Set(all('[data-ledger-row]').map(el=>el.dataset.ledgerRow)).size,ledger.activity.calls);
      for(const [k,codes] of Object.entries(ledger.cases)){
        for(const code of codes)assert(one('[data-ledger-row="'+k+'"] a[href="#task/'+code+'/check"]'));
      }
      visit('records/requests/JB06');
      assert.equal(one('[data-live-sample][aria-current=true]').dataset.liveSample,'JB06');
      assert.equal(one('#live-video').getAttribute('src'),'gw/supplement/LIVE01/LIVE01.mp4');
      one('[data-live-source=LOG01]').click();
      assert.equal(one('#live-video').getAttribute('src'),'gw/supplement/LOG01/LOG01.mp4');
      assert.equal(one('#live-video').currentTime,data.coverageRun.films.LOG01.cases[5].ms/1000);
    }
    await drain();
    assert.deepEqual(errors,[]);
    console.log({protocol:w.location.protocol,section,questions:Object.keys(catalog).length,recordings:ids.length});
  }finally{w.close()}
}
for(const section of ['catalog','explore','journal','detail']){
  if(process.argv[5]&&process.argv[5]!==section)continue;
  if(process.argv[4]!=='http')await run(pathToFileURL(file).href,section);
  if(process.argv[4]!=='file')await run('http://127.0.0.1:8788/',section);
}
