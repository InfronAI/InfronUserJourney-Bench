// Read only. Never operate a verification widget, submit a form, reload or open another tab.
// No page text, address, session data or screenshot is returned to the caller.
export function observeVerification(mode=false){
  const scoped=typeof mode==='object'&&mode!==null;
  const waiting=mode===true||scoped&&mode.waiting;
  if(scoped&&location.origin!==mode.origin)return waiting?true:'unresolved';
  const title=document.title||'';
  const body=document.body?.innerText||'';
  const visible=el=>{
    const style=getComputedStyle(el);
    return el.getClientRects().length>0&&el.clientWidth>0&&el.clientHeight>0&&
      style.visibility!=='hidden'&&style.display!=='none'&&style.opacity!=='0';
  };
  const prompt=/verify (?:that )?you are (?:a )?human|verify (?:you|that you)['’]re (?:a )?human|are you (?:a )?human|human verification|not a robot|complete the captcha|请完成人机验证|请(?:验证|确认|证明)您是(?:真人|人类)/i;
  const manual=/two.factor authentication|two.step verification|authenticator app|双重认证|两步验证/i;
  const passive=/checking your browser|verifying (?:your|the) (?:browser|connection)|performing security verification|verifying (?:that )?you are human|正在检查您的浏览器|正在验证您的连接|正在进行安全检查/i;
  const interactive=[...document.querySelectorAll('input[type="checkbox"],[role="checkbox"],[role="dialog"],button,label')].some(el=>
    visible(el)&&prompt.test([el.getAttribute('aria-label'),el.title,el.innerText].join(' ')));
  const widget=[...document.querySelectorAll('iframe')].some(el=>
    visible(el)&&/challenge|turnstile|captcha|verify.+human|人机验证/i.test(el.title+' '+el.getAttribute('src')));
  const lines=body.split('\n').map(t=>t.trim()).filter(t=>t&&t.length<125);
  const instruction=lines.some(line=>/^(?:please\s+)?(?:verify (?:that )?you are (?:a )?human(?: by completing the action below)?|verify (?:you|that you)['’]re (?:a )?human|are you (?:a )?human|human verification|i(?: am|['’]m) not a robot|complete the captcha|请完成人机验证|请(?:验证|确认|证明)您是(?:真人|人类))[.!?。…]*$/i.test(line));
  let state='clear';
  if(interactive||instruction||prompt.test(title)||manual.test(title)||lines.some(t=>manual.test(t))&&body.length<3500){
    state='manual';
  }else if(/just a moment|请稍候.*验证/i.test(title)||body.length<1500&&(passive.test(title)||lines.slice(0,4).some(t=>passive.test(t)))){
    state='checking';
  }else if(widget){
    // A foreign frame may contain an actionable control hidden from the parent page.
    state='unresolved';
  }
  // A blank replacement document is not a completed check.
  if(scoped&&mode.settled&&state==='clear'&&(document.readyState==='loading'||!body.trim()))return 'unresolved';
  return waiting?state!=='checking':state;
}

export async function waitForAutomaticCheck(page,timeout=12000){
  if(!Number.isInteger(timeout)||timeout<1||timeout>30000)throw new RangeError('invalid bounded wait');
  // Only an explicitly automatic phase permits waiting. An unresolved frame remains a stop.
  try{
    const {origin,protocol}=new URL(await page.url());
    if(protocol!=='https:')return 'unresolved';
    const first=await page.evaluate(observeVerification,{origin});
    if(first!=='checking')return first;
    const end=Date.now()+timeout;
    try{
      await page.waitForFunction(observeVerification,{origin,waiting:true},{timeout});
    }catch(error){
      // Automatic navigation can destroy the previous document. Read the replacement
      // once, on the original origin only. No retry for timeouts or a disconnected browser.
      const message=String(error?.message);
      if(!/execution context (?:was )?destroyed|cannot find context with specified id/i.test(message)
          ||/timeout|disconnect/i.test(message)||Date.now()>=end)return 'unresolved';
    }
    if(new URL(await page.url()).origin!==origin)return 'unresolved';
    const next=await page.evaluate(observeVerification,{origin,settled:true});
    return next==='checking'?'unresolved':next;
  }catch{
    return 'unresolved';
  }
}
