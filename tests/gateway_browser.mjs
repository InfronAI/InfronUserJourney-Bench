// Live smoke and evidence checks for the local report using an existing ego-browser Page.
// The report itself is read-only. Never navigate an external product via this test.
import assert from 'node:assert/strict';
const defaultRoot='http://127.0.0.1:8788/';
const root=url=>{
  assert(['127.0.0.1','localhost'].includes(new URL(url).hostname)&&url.endsWith('/'));
  return url;
};
const ready=(page,fn,arg,timeout=14000)=>page.waitForFunction(fn,arg,{timeout});
async function visit(page,base,hash,selector){
  await page.goto(root(base)+'#'+hash);
  await ready(page,([h,s])=>location.hash==='#'+h&&!!document.querySelector(s),[hash,selector]);
}
async function resize(page,width,height){
  await page.cdp('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
}
async function clear(page){await page.cdp('Emulation.clearDeviceMetricsOverride');}
async function assertWidth(page,label){
  const info=await page.evaluate(()=>[document.documentElement.scrollWidth,innerWidth,document.querySelectorAll('h1').length]);
  assert(info[0]<=info[1]+1&&info[2]===1,'Layout '+label+' '+info.join(','));
  if(label.includes('records/explore/G07')){
    const height=await page.evaluate(()=>document.querySelector('#caption p>span').getBoundingClientRect().height);
    assert(height>0&&height<50,'Model label wraps vertically '+label);
  }
}

export async function layouts(page,base=defaultRoot,widths=[320,390,768,1024,1440]){
  const routes={'scenes':'.catalog','records':'.run-row','records/G01':'#movie',
    'records/M12':'#movie','compare':'#compare-task','compare/G01':'[data-act=generate]',
    'records/isolated':'[data-experiment]','records/filmed':'[data-experiment]',
    'records/filmed/all/G03/infron-chain-20261222/infron':'.qa-jumps',
    'records/retest':'[data-experiment]','records/explore':'[data-experiment]',
    'records/explore/G07':'.exploration-detail','records/explore/G32':'.exploration-detail',
    'task/ZDR11/check':'#run-movie','task/ZDR05':'.voice-matrix','task/B02':'.run-panel','records/faq/issues':'.run-row','task/API01':'.qa-plan',
    'task/G32':'.mission-card','task/G01/flow':'.checks-fold[open]',
    'records/retest/all/G03/infron-chain-20261222/infron':'.journal-verification',
    'method':'.method-grid','connect/openrouter':'input[name=apiKey]',
    'connect/portkey':'input[name=endpoint]','connect/mail/test':'input[name=server]',
    'task/G01':'.record-chart','task/G01/records':'.record-table','task/M12':'[data-example]',
    'task/G03':'.task-overview','focus/agent':'.scene-card',
    'task/T01':'.review-form','task/R03/demo':'.recovery-demo','task/F04':'.review-form',
    'watch/infron/T08/5':'video','task/G35':'.material-table','watch/infron/G13/9':'video'};
  try{
    for(const w of widths){
      await resize(page,w,880);
      for(const [hash,selector] of Object.entries(routes)){
        await visit(page,base,hash,selector);
        await assertWidth(page,w+' '+hash);
      }
    }
    return {routes:Object.keys(routes).length,widths};
  }finally{await clear(page)}
}

export async function cards(page,base=defaultRoot){
  await visit(page,base,'scenes','.catalog');
  const tasks=await page.evaluate(()=>{
    const d=JSON.parse(document.querySelector('#bench-data').textContent);
    return [...d.suite.tasks,...d.extension.tasks];
  });
  assert.equal(tasks.length,110);
  let rows=0;
  try{
    for(const w of [320,1280]){
      await resize(page,w,860);
      for(const task of tasks){
        await page.goto(base+'gw/cards/'+task.id+'.html');
        await ready(page,id=>document.querySelector('header span')?.textContent===id&&document.querySelector('footer'),task.id);
        assert.equal(await page.title(),'JourneyBench');
        await assertWidth(page,w+' '+task.id);
        const ok=await page.evaluate(t=>{
          const text=document.body.innerText;
          return !document.querySelector('a,script,input,iframe')&&
            document.querySelector('header').innerText.includes('自由探索')&&
            text.includes(t.goal)&&!text.includes('题卡的关键词')&&
            !t.criteria.some(c=>text.includes(c))&&
            (t.actions?text.includes(t.stop)&&!t.actions.some(a=>text.includes(a)):text.includes('自己选择用词')===(t.access==='public'))&&
            (!!document.querySelector('table')===(t.actions?/^(?:[FT]|M(?:02|08|10|15|17|18)$)/.test(t.id):t.lane!=='public'))&&
            Array.from(document.querySelectorAll('table')).every(e=>e.closest('.scroll[tabindex="0"]'));
        },task);
        assert.ok(ok,task.id+' participant card at '+w);
        rows++;
      }
    }
    return {pages:rows};
  }finally{await clear(page)}
}

export async function journalPlayback(page,base=defaultRoot){
  try{
    await resize(page,1366,880);
    await visit(page,base,'records/explore','[data-experiment]');
    const cases=await page.evaluate(()=>{
      const d=JSON.parse(document.querySelector('#bench-data').textContent);
      return Object.entries(d.runs).flatMap(([id,subjects])=>Object.entries(subjects).flatMap(([site,r])=>{
        const last=r.steps.at(-1),batch=r.actor?.id||(r.supplement?d.supplementActor.id:d.actor.id);
        const cases=[{hash:'#records/'+id+'/'+id+'/'+batch+'/'+site+'/'+last.seq,
          source:'gw/'+r.movie,site,step:last.seq,at:last.still??last.ms}];
        return cases;
      })).concat(Object.values(d.explorations).map(v=>{
        const end=v.steps.at(-1);
        return {hash:v.link+'/'+end.seq,source:'gw/'+v.movie,site:v.product,step:end.seq,at:end.still};
      }));
    });
    assert(cases.length>0);
    for(const entry of cases){
      await page.evaluate(hash=>{location.hash=hash},entry.hash);
      await ready(page,({source,site,at,step})=>{
        const v=document.querySelector('video');
        return v?.getAttribute('src')===source&&!v.error&&v.videoWidth>0&&v.readyState>=2&&!v.seeking&&
          Math.abs(v.currentTime-at/1000)<.12&&v.paused&&document.querySelectorAll('video').length===1&&
          (document.querySelector('.subjects [aria-pressed=true]')?.dataset.subject||document.querySelector('[data-single-subject]')?.dataset.singleSubject)===site&&document.querySelector('.journal-advice')?.open&&
          Number(document.querySelector('.timeline [aria-current]')?.dataset.seek)===step;
      },entry);
    }
    return {movies:cases.length,unique:new Set(cases.map(c=>c.source)).size};
  }finally{await clear(page)}
}

