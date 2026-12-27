// Tab only. Chromium compositor frames + periodic real captures while the page is idle.
// No authentication views or account data should enter a public scenario archive.
import {mkdir, writeFile, appendFile} from 'node:fs/promises';
import {join} from 'node:path';

export async function guard(page) {
  const state = await page.evaluate(() => {
    if (location.href === 'about:blank') return '';
    if (location.origin !== 'https://infron.ai' ||
        /^\/(?:login|signup|register|auth|console|dashboard|billing|account|settings)(?:\/|$)/i.test(location.pathname) ||
        /(?:^|[?&])(?:token|key|code|email|access_token)=/i.test(location.search))
      return '非公开入口';
    const visible = el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
    if (/just a moment|verify you are human|captcha|人机验证/i.test(document.title) ||
        [...document.querySelectorAll('.cf-turnstile,.g-recaptcha,.h-captcha,iframe[src*="challenges.cloudflare.com"],iframe[src*="captcha"]')].some(visible))
      return '出现人机验证';
    if ([...document.querySelectorAll('input[type=password],input[autocomplete=one-time-code],[data-authenticated=true],a[href*="/logout"],[aria-label="Top up balance"],[aria-label="Account menu"]')].some(visible) ||
        [...document.querySelectorAll('button,[role=menuitem]')].some(b=>visible(b) && /^(sign out|log out|退出登录)$/i.test(b.innerText.trim())))
      return '出现登录表单或个人会话';
    return '';
  });
  if (state) throw new Error('PRIVATE_STOP ' + state);
}

// Establish a logged-out session before starting CDP, without loading any
// dashboard or authentication form. Never record if the state is ambiguous.
export async function requireVisitor(page) {
  try {
    await page.goto('https://infron.ai/models');
    await guard(page);
    await page.waitForFunction(() => [...document.querySelectorAll('a[href]')].some(a=>{
      const href=new URL(a.href,location.href);
      return href.origin===location.origin && href.pathname==='/login' &&
        a.getClientRects().length && getComputedStyle(a).visibility!=='hidden';
    }),undefined,{timeout:10000});
    await guard(page);
  } catch {
    throw new Error('PRIVATE_STOP 无法确认未登录的公开访客会话');
  }
}

// Fail closed on a changed destination before recording another interaction.
export function guarded(page, capture) {
  const before = async () => {
    if (capture?.unsafe) throw new Error('PRIVATE_STOP 录制期间检测到非公开页面');
    await guard(page);
  };
  const protect = target => new Proxy(target, {
    get(obj, key) {
      if (key === 'keyboard' || key === 'mouse') return protect(obj[key]);
      const fn = obj[key];
      if (typeof fn !== 'function') return fn;
      if (['fill','click','press','type','selectOption','goto','evaluate'].includes(key))
        return async (...args) => {
          await before();
          const result = await fn.apply(obj, args);
          if (key === 'goto') await before();
          return result;
        };
      return fn.bind(obj);
    }
  });
  return protect(page);
}

export async function recordTab(page, folder) {
  await mkdir(folder, {recursive:true, mode:0o700});
  const meta = {frames:0, streamed:0, unsafe:false, closed:false, anchors:[]};
  const save = async (at, data, kind) => {
    const index = meta.frames++;
    const raw = Buffer.from(data,'base64');
    await writeFile(join(folder,String(index).padStart(6,'0')+'.jpg'),raw,{mode:0o600});
    await appendFile(join(folder,'frames.jsonl'),at+'\n',{mode:0o600});
    if (kind) meta.anchors.push({kind,at,index});
    return raw;
  };
  const shot = async () => (await page.cdp('Page.captureScreenshot',
    {format:'jpeg',quality:88,captureBeyondViewport:false})).data;
  const drain = async () => {
    for (const e of await page.events()) {
      if (e.method==='Page.frameNavigated' && !e.params.frame.parentId) {
        const url = e.params.frame.url;
        if (url!=='about:blank' && (!url.startsWith('https://infron.ai/') ||
            /[?&](?:token|key|code|email|access_token)=/i.test(url) ||
            /^https:\/\/infron\.ai\/(?:login|auth|register|signup|account|dashboard|billing|settings|console)(?:[/?#]|$)/i.test(url))) meta.unsafe=true;
      }
      if (e.method!=='Page.screencastFrame') continue;
      const {sessionId, data, metadata} = e.params;
      await page.cdp('Page.screencastFrameAck',{sessionId});
      const at = Math.round(metadata.timestamp*1000);
      if (at >= meta.start && Number.isSafeInteger(at)) {
        await save(at, data);
        meta.streamed++;
      }
    }
  };
  await page.cdp('Page.enable');
  await page.events();
  const first = await shot();
  meta.start = Date.now();
  await save(meta.start,first,'present');
  await page.cdp('Page.startScreencast',{format:'jpeg', quality:88, everyNthFrame:1,
    maxWidth:1920, maxHeight:1920});
  let closing = false;
  const poll = (async () => {
    let next = meta.start + 450;
    while (!closing && !meta.unsafe) {
      await drain();
      if (Date.now() >= next) {
        const data = await shot();
        await save(Date.now(),data);
        next = Date.now()+450;
      }
      await new Promise(resolve=>setTimeout(resolve,40));
    }
  })().catch(()=>{ meta.interrupted = true; });
  return {
    get unsafe(){return meta.unsafe;},
    start:meta.start,
    async finish(dest) {
      closing = true;
      try {
        await poll;
        await drain();
        if (meta.unsafe) throw new Error('PRIVATE_STOP 非公开页面');
        await guard(page);
        const final = await shot();
        await guard(page);
        const raw = await save(Date.now(),final,'end');
        await writeFile(dest,raw,{mode:0o600});
        // Keep recording the result, including any late compositor updates.
        await new Promise(resolve=>setTimeout(resolve,520));
        await drain();
        const last = await shot();
        await guard(page);
        meta.end = Date.now();
        await save(meta.end,last);
        if (meta.unsafe) throw new Error('PRIVATE_STOP 非公开页面');
        meta.closed = true;
        return meta;
      } finally {
        await page.cdp('Page.stopScreencast');
      }
    }
  };
}
