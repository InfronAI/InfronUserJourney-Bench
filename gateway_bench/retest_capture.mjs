// Runs in an isolated directory beside the original batch adapters. The caller
// creates a new task space. Never claim a pre-existing tab or record a login.
import {readFile,writeFile,rename} from 'node:fs/promises';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {walk} from './capture.mjs';
import {walk as checkNodes} from './zmovie.mjs';
import {route,routes} from './routes.mjs';
const read=async file=>JSON.parse(await readFile(new URL(file,import.meta.url),'utf8'));
async function phase(key){
  const temp=new URL('phase.tmp',import.meta.url);
  await writeFile(temp,JSON.stringify({key}));
  await rename(temp,new URL('phase.json',import.meta.url));
}
async function login(page,address){
  const home=fileURLToPath(new URL('../../',import.meta.url));
  const path=fileURLToPath(new URL('./',import.meta.url));
  const {loginMethod}=await read('../private-mail/defaults.json');
  if(loginMethod!=='email_magic_link'||new URL(await page.url()).origin!=='https://infron.ai')throw Error('not eligible');
  await page.snapshot();
  await page.fill('input[placeholder="Email"]',address);
  await page.click('loc=role:button[name="Continue With Email"]');
  await page.snapshot();
  await writeFile(path+'at-test',String(Date.now()),{mode:0o600,flag:'wx'});
  await page.click('loc=role:button[name="Send me a magic link instead"]');
  await page.waitForFunction(()=>/magic link sent|check your email/i.test(document.body.innerText),undefined,{timeout:12000});
  // Only retry reading the matching inbox. No repeat send and no password fallback.
  for(let n=0;n<3;n++){
    let link;
    try{
      link=execFileSync(home+'work/faq-recheck/env/lab/bin/python',['-IB','-c',
        'import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_path(sys.argv.pop(1),run_name="__main__")',
        home,path+'mail.py','--pipe'],{cwd:home,stdio:['ignore','pipe','ignore'],timeout:31000,encoding:'utf8',
          env:{HOME:process.env.HOME,PATH:'/opt/homebrew/bin:/usr/bin:/bin'}}).trim();
    }catch{continue}
    if(!link)continue;
    if(new URL(link).origin!=='https://infron.ai')throw Error('wrong origin');
    await page.goto(link);
    await page.snapshot();
    if(new URL(await page.url()).origin!=='https://infron.ai')throw Error('wrong origin');
    if(await page.evaluate(()=>[...document.querySelectorAll('button')].some(e=>e.innerText==='Continue to sign in'))){
      await page.click('loc=role:button[name="Continue to sign in"]');
    }
    return;
  }
  throw Error('login unavailable');
}
async function identity(page,address){
  await page.waitForFunction(()=>!!document.querySelector('aside button,input[placeholder="Email"]'),undefined,{timeout:18000});
  if(await page.evaluate(()=>!!document.querySelector('input[placeholder="Email"]')))await login(page,address);
  await page.snapshot();
  await page.waitForFunction(()=>document.querySelector('aside button')?.title==='Infron_R&D Team',undefined,{timeout:15000});
  const compact=await page.evaluate(()=>document.querySelector('aside').offsetWidth<100);
  if(compact){
    await page.snapshot();
    await page.click('button[aria-label="Toggle sidebar"]');
  }
  await page.waitForFunction(a=>document.body.textContent.includes(a),address,{timeout:9000});
}
async function prepareDocs(page,plan){
  const first=plan.find(s=>s[0].startsWith('d:'))[0].slice(2);
  const initial=first==='overview/introduction'?'overview/faq':'overview/introduction';
  await page.goto('https://infron.ai/docs/'+initial);
  await page.snapshot();
  await page.waitForFunction(()=>document.querySelector('a.toclink'));
  for(const [title,path] of [['Quickstart','overview/quickstart/text'],['Teams','features/teams/team-budgets']]){
    if(!plan.some(x=>x[0]==='d:'+path))continue;
    const view=await page.snapshot({scope:'full_page'});
    if(view.includes('/docs/'+path))continue;
    const ref=view.split('\n').find(line=>line.includes('button "')&&line.includes(title+'"'))?.match(/ref=(\d+)/)?.[1];
    if(!ref)throw Error('missing docs section');
    await page.click('@'+ref);
    await page.waitForFunction(p=>[...document.querySelectorAll('a.toclink')].some(a=>a.pathname==='/docs/'+p),path);
  }
}
export async function capture(task){
  const {id}=await read('./plan.json');
  if(id==='API02')throw Error('Preset changes require a separate test workspace');
  if(!Object.hasOwn(routes,id))throw Error('unknown route');
  const p=task.page('p1');
  await phase('identity');
  const {roles:{test}}=await read('../private-mail/defaults.json');
  if(test!=='gettrust')throw Error('unknown identity');
  const {address}=await read('../private-mail/'+test+'.json');
  if(!address?.includes('@'))throw Error('missing address');
  await p.goto('https://infron.ai/dashboard');
  await identity(p,address);
  await phase('record');
  if(id==='ZDR11'){
    // The focused take captures the provider detail and protocol twice. API
    // receipts are matched separately by request id, outside the video.
    await checkNodes(p,id,id);
    return;
  }
  const plan=route(id,routes[id]);
  const docs=await task.newPage();
  await prepareDocs(docs,plan);
  await walk(p,docs,address,id,plan,{docsFirst:plan[0][0].startsWith('d:')});
  const take=await read('./raw/'+id+'/take.json');
  if(take.issue||take.steps.length<plan.length)throw Error('incomplete recording');
  await docs.close();

}
