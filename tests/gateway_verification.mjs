// No browser. The only possible operations are reading a local fixture and waiting once.
import assert from 'node:assert/strict';
import {observeVerification,waitForAutomaticCheck} from '../gateway_bench/verification.mjs';
function element({tag,title='',aria='',src='',hidden=false}){
  return {tag,title,innerText:'',clientWidth:300,clientHeight:58,getClientRects:()=>hidden?[]:[{}],
    getAttribute:k=>k==='aria-label'?aria:k==='src'?src:null};
}
const frame=element({tag:'iframe',title:'Cloudflare Turnstile challenge'});
const passive={title:'Just a moment...',body:'Checking your browser…'};
const checkbox={body:'Verify you are human',elements:[frame]};
const expected={body:'Sign in\nEmail address'};
let count=0;
async function exercise(screens,truth,waits,navError=''){
  let index=0;
  const actions=[];
  function read(wait){
    const current=screens[index];
    globalThis.location={origin:current.origin||'https://sample.invalid'};
    globalThis.document={readyState:current.readyState||'complete',title:current.title||'',body:{innerText:current.body||''},
        querySelectorAll:q=>(current.elements||[]).filter(el=>q==='iframe'?el.tag==='iframe':el.tag!=='iframe')};
    globalThis.getComputedStyle=()=>({visibility:'visible',display:'block',opacity:'1'});
    try{return observeVerification(wait);}
    finally{delete globalThis.location;delete globalThis.document;delete globalThis.getComputedStyle;}
  }
  const controls={
    url:async()=>(screens[index].url||'https://sample.invalid/docs'),
    evaluate:async(fn,arg)=>{assert.equal(fn,observeVerification);actions.push('observe');return read(arg);},
    waitForFunction:async(fn,arg,{timeout})=>{
      assert.equal(fn,observeVerification);assert.deepEqual(arg,{origin:'https://sample.invalid',waiting:true});assert.equal(timeout,12000);
      actions.push('wait');
      if(navError){index++;throw Error(navError);}
      while(index+1<screens.length){index++;if(read(arg))return true;}
      throw Error('Timeout');
    }};
  assert.equal(await waitForAutomaticCheck(controls),truth);
  assert.equal(actions.filter(a=>a==='wait').length,waits);
  assert.equal(index,screens.length-1);
  assert.ok(actions.filter(a=>a==='observe').length<=1+waits);
  count++;
}
await exercise([expected],'clear',0);
await exercise([passive,expected],'clear',1);
await exercise([passive,passive,expected],'clear',1);
await exercise([passive,checkbox],'manual',1);
await exercise([passive],'unresolved',1);
await exercise([checkbox],'manual',0);
await exercise([{...passive,elements:[element({tag:'checkbox',aria:'Verify you are human'})]}],'manual',0);
await exercise([{body:'请完成人机验证'}],'manual',0);
await exercise([{body:'Two-step verification'}],'manual',0);
await exercise([{body:'Use your authenticator app'}],'manual',0);
await exercise([{body:'The words “Verify you are human” may appear on the login page.'}],'clear',0);
await exercise([{elements:[frame]}],'unresolved',0);
await exercise([{elements:[element({tag:'iframe',title:'Turnstile challenge',hidden:true})]}],'clear',0);
await exercise([{body:'Review configuration',elements:[element({tag:'checkbox',aria:'Save changes'})]}],'clear',0);
const nav='Execution context was destroyed, most likely because of a navigation.';
await exercise([passive,expected],'clear',1,nav);
await exercise([passive,checkbox],'manual',1,nav);
await exercise([passive,{body:'Two-factor authentication'}],'manual',1,nav);
await exercise([passive,passive],'unresolved',1,nav);
await exercise([passive,{body:''}],'unresolved',1,nav);
await exercise([passive,{...expected,readyState:'loading'}],'unresolved',1,nav);
await exercise([passive,{...expected,url:'https://other.invalid/'}],'unresolved',1,nav);
await exercise([passive,{...expected,origin:'https://other.invalid'}],'unresolved',1);
await exercise([passive,expected],'unresolved',1,'Browser disconnected');
await exercise([passive,expected],'unresolved',1,'Timeout: execution context was destroyed');
await exercise([{body:'Verifying you are human. This may take a few seconds.'},expected],'clear',1);
await exercise([{title:'Checking your browser...',body:'Checking'},checkbox],'manual',1);
await exercise([{body:'Verify you are human by completing the action below.'}],'manual',0);
await exercise([{body:'Please verify you are a human.'}],'manual',0);
await exercise([{body:'正在进行安全检查'},{body:'请确认您是真人'}],'manual',1);
await exercise([{...expected,url:'http://sample.invalid/'}],'unresolved',0);
await exercise([{body:'Please read the help article about human verification.'}],'clear',0);
await exercise([{body:'The status might say “Verify you are human”.'}],'clear',0);
await exercise([{...expected,origin:'https://other.invalid'}],'unresolved',0);
await exercise([passive,{body:'Signing in',elements:[frame]}],'unresolved',1,nav);
await exercise([passive,{body:'',elements:[frame]}],'unresolved',1);
await exercise([{body:'Verification',elements:[element({tag:'checkbox',aria:'请证明您是人类'})]}],'manual',0);
await assert.rejects(waitForAutomaticCheck({},Infinity),RangeError);
await assert.rejects(waitForAutomaticCheck({},0),RangeError);
console.log({observed:count,invalidLimits:2});
