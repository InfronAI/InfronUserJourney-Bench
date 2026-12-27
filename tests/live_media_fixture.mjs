// Synthetic CDP transport for the media integration test. Never contacts a site.
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {runLiveBatch} from '../live_scenarios/probes.mjs';
const dir=process.argv[2], stop=process.argv[3]==='stop';
const frames=['1','2','3','4'].map(i=>readFileSync(join(dir,i+'.jpg')).toString('base64'));
let frame=0, running=false,acks=0,loads=0;
const image=()=>frames[frame++%frames.length];
globalThis.document={title:'fixture',querySelectorAll:()=>[],
  querySelector:()=>({getAttribute:()=>'/login?redirect='+encodeURIComponent(location.pathname)})};
const page={
  goto: async url=>{globalThis.location=new URL(url);loads++;if(stop && loads===3)document.title='Just a moment';},
  waitForFunction:async()=>true,
  evaluate:async(f,a)=>f(a),url:async()=>location.href,waitForSelector:async()=>{},
  waitForTimeout:async()=>new Promise(r=>setTimeout(r,100)),
  cdp:async op=>{
    if(op==='Page.captureScreenshot')return {data:image()};
    if(op==='Page.startScreencast')running=true;
    if(op==='Page.stopScreencast')running=false;
    if(op==='Page.screencastFrameAck')acks++;
  },
  events:async()=>running?[{method:'Page.screencastFrame',params:{
    sessionId:frame,data:image(),metadata:{timestamp:Date.now()/1000}}}]:[]
};
const c={id:'L18',probe:'L18_auth_redirect_continuity'};
const data=await runLiveBatch(page,stop?[c,c]:[c],dir);
if (running || (!stop && !acks) || (stop && (loads!==3 || !data[0].blocked)))throw Error('bad capture lifecycle');
