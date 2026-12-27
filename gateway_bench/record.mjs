// Public, browser-visible tasks only. Plans reference existing controls and passages.
// This module never takes credentials. URLs logged here contain no user-supplied query.
import {readFile,writeFile,mkdir,rename} from 'node:fs/promises';
import {resolve,join} from 'node:path';
import {createHash} from 'node:crypto';
import {instrument,protect,captureEligible} from '../ux_bench/privacy.mjs';
import {record} from '../ux_bench/recorder.mjs';
import {observeVerification,waitForAutomaticCheck} from './verification.mjs';
const json=async f=>JSON.parse(await readFile(new URL(f,import.meta.url),'utf8'));
const products=await json('products.json'), suite=await json('suite.json');
const lock=await json('../studies/gateway-v1/freeze.json');
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
if(sha(await readFile(new URL('suite.json',import.meta.url)))!==lock.sha256)throw Error('Suite changed');
const plans=await json('../studies/gateway-v1/routes.json');
const pause=ms=>new Promise(done=>setTimeout(done,ms)); // Matched time for reading, not used as a load signal.
const metric={width:1440,height:900,mobile:false,deviceScaleFactor:1};
export function address(site,raw){
  const url=new URL(raw);
  const path=url.pathname;
  if(!products[site]?.origins.includes(url.origin)||url.username||url.password||
    !/^\/[a-zA-Z0-9_.:/&~-]*$/.test(path)||
    /\/(?:dashboard|account|workspaces|auth|login|sign[-_]?(?:in|up)|settings|chat|activity|invite|credits|console|app|payment|billing-portal|org_[^/]*)(?:\/|$)/i.test(path)&&!path.startsWith('/docs/')||
    /(?:email|password|token|user_id|session|api_key|code|credential|invite|organization|workspace)=/i.test(url.search))throw Error('Outside public scope');
  return url.origin+path+(/^#[a-z0-9-]{1,65}$/i.test(url.hash)?url.hash:'');
}
// This routine is sent to the actual tab. Choose among visible controls only.
function inspect({op,ref,label,index=0,where='',scroll=false}){
  const norm=s=>String(s??'').replace(/[\u200b-\u200d\ufeff]/g,'').replace(/\s+/g,' ').trim().toLowerCase();
  const visible=e=>!!e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden'&&!e.closest('[hidden],[data-private-bench]');
  const list=q=>[...document.querySelectorAll(q)].filter(visible);
  let options=[];
  if(op==='link'){
    options=list('a[href]').filter(e=>{
      const dest=new URL(e.href,location.href);
      const target=ref.startsWith('https://')?dest.origin+dest.pathname:dest.pathname;
      return (target===ref||target+dest.hash===ref)&&(!where||norm(e.innerText).includes(norm(where)));
    });
  }else if(op==='press'){
    options=list('button,summary,[role=button],[role=tab],[role=option],label,article h3').filter(e=>norm(e.innerText||e.ariaLabel)===norm(ref));
  }else if(op==='query'){
    options=list('input[type=search],input[role=combobox],input[placeholder*="earch"]').filter(e=>!e.disabled);
  }else if(op==='read'){
    // Avoid navigation and table-of-contents duplicates when following the article.
    const query=norm(ref);
    options=[...document.querySelectorAll(where||'p,li,details[open],h1,h2,h3,h4,h5,h6,pre,code,td,th,tr,dd,dt,span,strong,blockquote,section,div,a')].filter(e=>
      e.textContent?.length<45000&&norm(e.textContent).includes(query)&&visible(e)&&norm(e.innerText).includes(query)&&!e.closest('nav,aside,header,[aria-label="Table of contents"]'));
    if(!options.length)options=list(where||'pre,code,p,tr,section,div').filter(e=>e.innerText?.length<30000&&norm(e.innerText).includes(query)&&!e.closest('nav,aside,header'));
    options.sort((a,b)=>a.innerText.length-b.innerText.length);
  }else if(op==='focus'){
    options=list(ref);
  }
  const e=options[index];
  if(!e)return null;
  if(scroll){
    const b=e.getBoundingClientRect();
    if(b.top<174||b.bottom>innerHeight-52||b.left<0||b.right>innerWidth)e.scrollIntoView({block:b.height>innerHeight-210?'start':'center',inline:'nearest',behavior:'smooth'});
  }
  const b=e.getBoundingClientRect();
  const x=Math.round(Math.max(5,Math.min(b.left+(e.tagName==='SUMMARY'?18:Math.min(170,b.width*.48)),innerWidth-5)));
  const y=Math.round(b.top+Math.min(b.height*.5,124));
  const top=document.elementFromPoint(x,y);
  if(op==='press'&&top?.closest('a[href]')&&e.tagName!=='A')return null;
  return {x,y,w:Math.round(b.width),h:Math.round(b.height),hit:e===top||e.contains(top)||!!top?.contains(e),
    href:op==='link'?e.href:null,tab:op==='link'?e.target:null,text:op==='read'?norm(e.innerText).includes(norm(ref)):null};
}
export async function run(task,first,root,site,id){
  const target=suite.tasks.find(t=>t.id===id),product=products[site],plan=plans[id]?.[site];
  if(!target||target.lane!=='public'||!product||!plan||!lock.orders[id]?.includes(site))throw Error('Public task required');
  const entry=product[target.entry], folder=join(resolve(root),site,id);
  await mkdir(join(resolve(root),site),{recursive:true,mode:0o700});
  await mkdir(folder,{mode:0o700});
  let page=first,cam,ok=false,position='entry',intentCount=0,queryCount=0;
  const popups=[],cleaners=[],steps=[],checks=[];
  const read=(fn,arg)=>arg===undefined?page.evaluate(fn):page.evaluate(fn,arg);
  const allow=url=>address(site,url);
  const wait=async(fn,limit=14000)=>{
    const stop=Date.now()+limit;
    do{
      cam?.check();
      try{const v=await fn();if(v)return v;}
      catch(e){if(!/context|navigation|destroyed|execution|document is not defined|detached/i.test(e.message))throw e;}
      await pause(85);
    }while(Date.now()<stop);
    throw Error('Did not see expected state at '+position);
  };
  const ready=async (match='')=>wait(async()=>await read(v=>document.readyState!=='loading'&&document.body?.innerText?.length>65&&
    (!v||document.body.innerText.replace(/\s+/g,' ').toLowerCase().includes(v.toLowerCase())),match),19000);
  let needsUser=false;
  const gate=async initial=>{
    allow(await page.url());
    const state=initial?await waitForAutomaticCheck(page):await read(observeVerification,false);
    if(state!=='clear'){
      needsUser=true;
      throw Error('Pending verification');
    }
  };
  const guard=async()=>{
    await gate(false);
    const url=allow(await page.url());
    if(!await read(captureEligible,{origin:new URL(url).origin,account:false,identity:''}))throw Error('Unauthorised surface');
    return url;
  };
  const decorate=async()=>{
    await page.cdp('Emulation.setDeviceMetricsOverride',metric);
    for(const u of product.origins)cleaners.push(await protect(page,u));
  };
  const hasAccount=()=>read(()=>!!document.querySelector('button[aria-label="Switch account"],button[aria-label="Account menu"]')||
    [...document.querySelectorAll('a[href],button')].some(e=>e.getClientRects().length&&e.innerText.trim()==='Dashboard'));
  const point=async action=>{
    if(action.op!=='read')await page.snapshot();
    const box=await wait(()=>read(inspect,{...action,scroll:false}),6500);
    if(action.op==='link')allow(box.href);
    await read(inspect,{...action,scroll:true});
    let last,seen=0;
    const current=await wait(async()=>{
      const b=await read(inspect,action);
      if(b&&b.y>4&&b.y<metric.height-4&&b.x>0&&b.w>1&&last===b.y&&(b.hit||['read','focus'].includes(action.op)))seen++;
      else seen=0;
      last=b?.y;
      return seen>=2&&b;
    },4700);
    await page.mouse.move(current.x,current.y,{steps:9,label:action.label});
    await pause(285);
    return current;
  };
  try{
    await decorate();
    const old=await read(()=>performance.timeOrigin);
    await read(url=>{location.assign(url);return true},entry).catch(e=>{if(!/navigation|context|destroyed/.test(e.message))throw e;});
    await wait(()=>read(t=>performance.timeOrigin!==t&&!!window.__uxBench?.ready(),old),20000);
    await gate(true);
    await ready(plan.ready);
    await read(()=>{window.scrollTo({top:0,left:0,behavior:'instant'});return true;});
    await page.snapshot({scope:'full_page'});
    const startUrl=await guard();
    const headerAccount=await hasAccount();
    await read(()=>window.__uxBench.drain());
    cam=await record(page,folder,allow,metric,new URL(startUrl).origin);
    const actions=[{op:'open',label:'打开'+suite.entries[target.entry],why:target.goal,result:plan.first},...plan.steps];
    for(const [idx,action] of actions.entries()){
      const {op,ref,label,why,result,expect}=action;
      position=(idx+1)+' '+label;
      cam.check();
      const before=await guard(),ms=Date.now()-cam.start;
      if(['link','press','back','query','key'].includes(op)&&++intentCount>suite.trial.budget)throw Error('Budget exceeded');
      if(op==='back'){
        await page.snapshot();
        await page.keyboard.press('Alt+ArrowLeft');
      }else if(op==='key'){
        if(!['Escape','Tab','Enter','ArrowDown','ArrowUp','PageDown','PageUp'].includes(ref))throw Error('Unapproved key');
        await page.snapshot();await page.keyboard.press(ref);
      }else if(op!=='open'){
        const box=await point(action);
        if(op==='link'||op==='press'){
          const beforeTabs=box.tab==='_blank'?(await task.tabs()).map(p=>p.label):[];
          await page.mouse.click(box.x,box.y,{label});
          if(box.tab==='_blank'){
            const t=await wait(async()=>(await task.tabs()).find(t=>!beforeTabs.includes(t.label)&&t.openedBy!=='unknown'),6500);
            page=task.page(t.label);popups.push(page);
            await wait(async()=>{const u=await page.url();return u&&u!=='about:blank'&&allow(u)});
            await decorate();await ready();
            await read(instrument,new URL(allow(await page.url())).origin);
            await page.snapshot();await guard();await cam.changeTab(page);
          }else if(op==='link'&&allow(box.href)!==before){
            await wait(async()=>{const u=await page.url();return u!=='about:blank'&&allow(u)!==before});
          }
        }else if(op==='query'){
          if(ref!==target.search?.[queryCount++]||queryCount>suite.trial.searches)throw Error('Unexpected query');
          await page.mouse.click(box.x,box.y,{label});
          const focused=await read(()=>document.activeElement?.matches('input:not([type=password]):not([type=email]),[role=combobox]'));
          if(!focused)throw Error('Search field not focused');
          await page.keyboard.press('ControlOrMeta+a');
          for(const ch of ref){await page.keyboard.type(ch);await pause(105);}
        }else if(!['read','focus'].includes(op))throw Error('Unknown action');
      }
      await ready(expect);
      const path=await guard();
      if(op==='read'){
        const b=await read(inspect,action);
        if(!b||!b.text||b.y<=0||b.y>=metric.height)throw Error('Reading anchor is off screen');
      }
      const visible=Date.now()-cam.start;
      await pause(Math.min(2100,1130+result.length*18));
      const inputs=(await read(()=>window.__uxBench.drain())).map(e=>({...e,at:e.at-cam.start})).filter(e=>e.at>=ms);
      steps.push({seq:idx+1,kind:op,label,why,ms,before,path,visible,until:Date.now()-cam.start,result,inputs});
      if(op==='read'||expect)checks.push({step:idx+1,label:op==='read'?'现场文字与定位区域已核对':'操作后目标页面可见',pass:true});
    }
    await guard();const capture=await cam.finish();await guard();
    const take={id,site,kind:'chromium-tab-screencast',redaction:'public-3',scope:'公开路径复走，未提交请求',entry:startUrl,
      suiteSha256:lock.sha256,routeSha256:sha(JSON.stringify(plan)),recorded:new Date(capture.start).toISOString(),
      steps,checks,capture,metrics:{actions:intentCount,queries:queryCount,readings:steps.filter(s=>['read','focus'].includes(s.kind)).length,headerAccount}};
    await writeFile(join(folder,'take.json'),JSON.stringify(take,null,2),{mode:0o600});
    ok=true;console.log(site,id,'recorded',steps.length,'steps',intentCount,'interactions',capture.end-capture.start,'ms','header',headerAccount);
  }catch(e){
    console.log(site,id,'interrupted',position,String(e.message).split('\n')[0].replace(/https?:\/\/\S+|[\w.+-]+@[\w.-]+/gi,'…').slice(0,155));
    if(cam)await cam.stop().catch(()=>{});
    await rename(folder,folder+'-incomplete-'+Date.now());
    if(!needsUser){
      const state=await read(observeVerification,false).catch(()=>null);
      if(state&&state!=='clear')needsUser=true;
    }
  }finally{
    for(const f of cleaners)await f().catch(()=>{});
    if(!needsUser)for(const p of popups.reverse())await p.close().catch(()=>{});
  }
  if(needsUser){
    console.log('MANUAL_CHECK_REQUIRED');
    await task.handOff();
    return false;
  }
  return ok;
}
