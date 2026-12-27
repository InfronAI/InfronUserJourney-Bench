// A Chromium compositor recording, independent of the task adapter. No page or
// action is reconstructed from a screenshot. Still frames cover real idle time.
import {mkdir, writeFile} from 'node:fs/promises';
import {join} from 'node:path';

export async function record(page, folder, allow, dimensions, origin='https://infron.ai') {
  await mkdir(folder,{recursive:true,mode:0o700});
  const times=[], anchors=[], kinds=[];
  let running=true, failure, streamed=0;
  const save = async (data,at,kind) => {
    const index=times.length;
    times.push(at); kinds.push(kind);
    if(['present','end'].includes(kind)) anchors.push({kind,at,index});
    await writeFile(join(folder,String(index).padStart(6,'0')+'.jpg'),Buffer.from(data,'base64'),{mode:0o600});
  };
  const shot = () => page.cdp('Page.captureScreenshot',{format:'jpeg',quality:89,captureBeyondViewport:false});
  await page.cdp('Page.enable');
  await page.events();
  const first=await shot();
  const start=Date.now();
  await save(first.data,start,'present');
  const drain = async () => {
    const pending=await page.events();
    for(const event of pending) {
      const p=event.params;
      if(event.method==='Page.frameNavigated' && !p.frame.parentId) allow(p.frame.url);
      if(event.method==='Page.navigatedWithinDocument' && p.url?.startsWith(origin+'/')) allow(p.url);
      if(event.method!=='Page.screencastFrame') continue;
      await page.cdp('Page.screencastFrameAck',{sessionId:p.sessionId});
      const at=Math.round(p.metadata.timestamp*1000);
      if(Number.isSafeInteger(at) && at>=start) {
        await save(p.data,at,'stream');
        streamed++;
      }
    }
  };
  const begin=()=>page.cdp('Page.startScreencast',{format:'jpeg',quality:87,everyNthFrame:1,
    maxWidth:dimensions.width,maxHeight:dimensions.height});
  const readStream=()=>(async()=>{
    let next=start+380;
    while(running){
      await drain();
      if(Date.now()>=next){
        const image=await shot();
        await save(image.data,Date.now(),'idle');
        next=Date.now()+380;
      }
      // Drain the CDP queue independently of the decision/interaction loop.
      await new Promise(done=>setTimeout(done,24));
    }
  })().catch(e=>{failure=e;});
  const check=()=>{if(failure)throw failure;};
  await begin();
  let poll=readStream();
  const switches=[];
  const stop=async()=>{
    running=false;
    await poll;
    await page.cdp('Page.stopScreencast').catch(()=>{});
  };
  // The paired-tab task follows the active, pre-checked tab on the same
  // wall clock. No synthetic transition or scene reconstruction.
  const changeTab=async alternate=>{
    check();await stop();await drain();check();
    page=alternate;
    await page.cdp('Page.bringToFront');
    await page.cdp('Page.enable');await page.events();
    const frame=await shot();
    const at=Date.now();switches.push(at-start);
    await save(frame.data,at,'switch');
    await begin();running=true;poll=readStream();
  };
  return {start,check,stop,changeTab,async finish(){
    check();
    const frame=await shot();
    // Leave the observed result readable on screen for the end of the take.
    const mark=Date.now();
    await new Promise(done=>setTimeout(done,820));
    await stop();
    check();
    await drain();
    await save(frame.data,mark,'end');
    const tail=await shot();
    const end=Date.now();
    await save(tail.data,end,'tail');
    await writeFile(join(folder,'frames.jsonl'),times.join('\n')+'\n',{mode:0o600});
    const clock=times.map(t=>t-start);
    if(!streamed||clock.some(t=>t < 0 || t>end-start+50)) throw Error('Missing or invalid compositor stream');
    return {start,end,streamed,frames:times.length,anchors,clock,kinds,...(switches.length?{switches}:{} ),...dimensions};
  }};
}
