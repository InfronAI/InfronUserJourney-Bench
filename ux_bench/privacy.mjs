// Installed only on the evaluation tab. Never retain the DOM, user input, or clipboard.
// Keep keyboard navigation and pointer hit testing unchanged. An isolated layer shows
// the actual pointer events and non-text keyboard shortcuts in the compositor frames.
export function instrument(origin) {
  if (location.origin !== origin || window.__uxBench) return;
  const events = [];
  const clean = () => {
    if (!document.documentElement) return;
    const privateText = /(?:\S+@\S+\.\w+|journey\s*bench|sk-(?:or-)?[a-z0-9_*.-]{4,}|(?:user|org|gen|sess|ws)_[a-z0-9-]{10,}|\.zheng|R&D Team|gettrust|[a-f0-9]{18,}|(?:rt|tr|req|chatcmpl)[_-][a-z0-9_-]{8,}|[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}|^INF$)/i;
    const css = document.createElement('style');
    css.id = 'bench-mask';
    css.textContent = `
     /* A sign-in overlay can appear between two navigation checks. Keep its
        fields and all transient verification digits out of compositor frames. */
     :is(input[type=email],input[type=password],input[name=identifier],input[name=emailAddress],
         input[autocomplete~=username],input[autocomplete~=email],input[autocomplete~=one-time-code],
         input[autocomplete^=cc-],input[aria-label="Enter verification code"]),
     [role=dialog]:has(input[type=password],input[name=identifier],input[autocomplete~=one-time-code]),
     [data-bench-or] [role=dialog]:has(input[placeholder="The email address on your account"])
       {opacity:0!important}
     [data-private-bench], [data-private-bench] *, div:has(> button[aria-label="Top up balance"]),
     button[aria-label="Account menu"], button[aria-label="Switch account"], button[aria-label="Switch workspace"], [data-bench-or] [role=tooltip]:has(img), img[src*="clerk"], img[src*=avatar], [data-bench-log] table td:first-child,
     [data-bench-log] table td:nth-child(n+7):nth-child(-n+11) {opacity:0!important}
     [data-bench-log] input[placeholder="ID"]::selection {color:transparent!important}
     [data-bench-log] table td:nth-child(14) {opacity:0!important}
     [data-bench-log] input[placeholder="ID"] {color:transparent!important;caret-color:transparent!important;text-shadow:none!important}
    `;
    document.documentElement.append(css);
    const hide = el => el?.setAttribute('data-private-bench','');
    function scan(n) {
      if (n.nodeType === 3) {
        const e = n.parentElement;
        if (e && !/^(SCRIPT|STYLE|NOSCRIPT)$/.test(e.tagName) && privateText.test(n.nodeValue.trim())) hide(e);
        return;
      }
      if (n.nodeType !== 1 || /^(SCRIPT|STYLE|NOSCRIPT)$/.test(n.tagName)) return;
      const walker = document.createTreeWalker(n, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) scan(walker.currentNode);
    }
    const mask = () => {
      if (!css.isConnected) (document.head || document.documentElement).append(css);
      document.documentElement.toggleAttribute('data-bench-or',location.origin==='https://openrouter.ai');
      if(location.origin==='https://openrouter.ai'){
        for(const menu of document.querySelectorAll('[role=menu]')){
          if([...menu.querySelectorAll('[role=menuitem]')].some(item=>item.textContent.trim()==='Sign out'))hide(menu);
        }
      }
      const logs = location.pathname === '/dashboard/logs';
      document.documentElement.toggleAttribute('data-bench-log',logs);
      if (logs) {
        for(const el of document.querySelectorAll('tbody tr')){
          if(el.cells?.length===17 && !(/gpt-4o-mini/.test(el.innerText)&&el.innerText.includes('$0.00000700')||
             /gpt-4\.1-nano/.test(el.innerText)&&el.innerText.includes('$0.00000100')))hide(el);
        }
        for (const el of document.querySelectorAll('[role=dialog] span')) {
          if (!/^(Request ID|API Key|User ID|Session ID|App ID|Tag|Payload Hash|Output|Input Text)$/.test(el.textContent.trim())) continue;
          const block = el.parentElement;
          if (block.childElementCount === 2 && block.lastElementChild !== el) hide(block.lastElementChild);
        }
      }
    };
    scan(document.documentElement);
    mask();
    const obs = new MutationObserver(changes => {
      for (const m of changes) {
        if (m.type==='characterData') scan(m.target);
        for (const n of m.addedNodes) scan(n);
      }
      mask();
    });
    obs.observe(document.documentElement, {subtree:true,childList:true,characterData:true});
    const el = document.createElement('div');
    el.setAttribute('aria-hidden','true');
    el.setAttribute('inert','');
    el.id='bench-pointer';
    el.style.cssText='position:fixed;inset:0;overflow:hidden;z-index:2147483647;pointer-events:none!important;contain:strict;';
    const shadow = el.attachShadow({mode:'closed'});
    shadow.innerHTML = `<style>
      *{pointer-events:none!important;position:absolute;left:0;top:0;box-sizing:border-box}
      #tip{filter:drop-shadow(0 2px 3px #15234577);transform:translate(-60px,-60px)}
      #ring{width:44px;height:44px;border-radius:50%;background:#1457ff2a;border:2.5px solid #235bf2;opacity:0}
      #key{left:50%;top:auto;bottom:22px;transform:translateX(-50%);padding:9px 19px;opacity:0;color:white;background:#132447ee;border-radius:10px;border:1px solid #fff8;box-shadow:0 2px 6px #0003;font:600 16px -apple-system,sans-serif}
    </style>
    <div id="ring"></div><svg id="tip" width="27" height="33" viewBox="0 0 27 33"><path d="M2 2L23 17 13 18 9 28Z" fill="#2052db" stroke="white" stroke-width="2.2" stroke-linejoin="round"/></svg>
    <div id="key"></div>`;
    const attach = () => { if (!el.isConnected) (document.body || document.documentElement).append(el); };
    const tip = shadow.querySelector('#tip'), ring = shadow.querySelector('#ring'), key = shadow.querySelector('#key');
    const move = e => {
      attach();
      tip.style.transform = 'translate('+(e.clientX-2)+'px,'+(e.clientY-2)+'px)';
    };
    window.addEventListener('pointermove', move, true);
    window.addEventListener('pointerdown', e => {
      if (!e.isTrusted) return;
      move(e);
      events.push({at:Date.now(),kind:'pointerdown',x:Math.round(e.clientX),y:Math.round(e.clientY)});
      ring.style.left=(e.clientX-22)+'px';
      ring.style.top=(e.clientY-22)+'px';
      ring.animate([{opacity:.95,transform:'scale(.35)'},{opacity:.75,offset:.4},{opacity:0,transform:'scale(1.5)'}],{duration:660});
    },true);
    window.addEventListener('keydown', e=>{
      if (!e.isTrusted || !/^(Enter|Tab|Escape|ArrowDown|ArrowUp|ArrowLeft|ArrowRight|PageDown|PageUp|Home|End| )$/.test(e.key)) return;
      attach();
      const msg=(e.shiftKey?'Shift + ':'')+(e.key===' '?'Space':e.key);
      events.push({at:Date.now(),kind:'key',key:msg});
      key.textContent=msg;
      key.getAnimations().forEach(a=>a.cancel());
      key.animate([{opacity:1},{opacity:1,offset:.70},{opacity:0}],{duration:840});
      tip.style.transform='translate(-60px,-60px)';
    },true);
    window.__uxBench = {
      drain:()=>events.splice(0),
      stop:()=>{obs.disconnect();el.remove();css.remove();document.querySelectorAll('[data-private-bench]').forEach(n=>n.removeAttribute('data-private-bench'));},
      ready:()=>!!css.isConnected
    };
  };
  if(document.documentElement) clean();
  else {
    const observer=new MutationObserver(()=>{if(document.documentElement){observer.disconnect();clean();}});
    observer.observe(document,{childList:true});
  }
}

// Serialized into the current page. Only the boolean result leaves the tab.
export function captureEligible({account,identity,origin}){
  if (!window.__uxBench?.ready()||location.origin!==origin||
      /captcha|verify you are human|just a moment|人机验证/i.test(document.title))return false;
  // An inert one-pixel Stripe helper is present even on the usage log.
  // Keep every visible payment surface and all credential fields out of scope.
  const inertStripe=e=>e.tagName==='IFRAME' && new URL(e.src,location.href).hostname==='js.stripe.com'
    && e.clientHeight<=1 && e.getAttribute('aria-hidden')==='true' && getComputedStyle(e).visibility==='hidden';
  const credentials='input[type=password],input[name=identifier],input[name=emailAddress],input[autocomplete~=one-time-code],input[aria-label="Enter verification code"],input[autocomplete^=cc-]';
  if ([...document.querySelectorAll(credentials+',iframe[src*=captcha],iframe[src*="challenges.cloudflare"],iframe[src*="stripe.com"]')].some(e=>e.getClientRects().length&&!inertStripe(e)))return false;
  const body=document.body.innerText;
  if (/\bsk-[a-z0-9_-]{12,}|magic link|payment method details/i.test(body))return false;
  if (location.pathname.startsWith('/dashboard')&&(!account||!identity||!body.toLowerCase().includes(identity.toLowerCase())))return false;
  return true;
}

export const protect = async (page,origin='https://infron.ai') => {
  if(!['https://infron.ai','https://openrouter.ai','https://www.requesty.ai','https://docs.requesty.ai'].includes(origin))throw Error('No masking policy');
  const source='('+instrument.toString()+')('+JSON.stringify(origin)+')';
  const {identifier}=await page.cdp('Page.addScriptToEvaluateOnNewDocument',{source});
  return async () => {
    await page.cdp('Page.removeScriptToEvaluateOnNewDocument',{identifier}).catch(()=>{});
    // A full reload or leaving the page removes all volatile recording helpers.
  };
};
