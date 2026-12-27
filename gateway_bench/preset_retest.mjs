// Executed only after the per-run confirmation in JourneyBench. Never record key creation.
import {readFile,writeFile} from 'node:fs/promises'
import {fileURLToPath} from 'node:url'
import {spawn} from 'node:child_process'
import {capture,preview} from './preset_form.mjs'

const dir=fileURLToPath(new URL('./',import.meta.url))
const root=fileURLToPath(new URL('../../',import.meta.url))
const read=async f=>JSON.parse(await readFile(dir+f,'utf8'))
const check=ok=>{if(!ok)throw Error('preset scope or evidence mismatch')}
const origin='https://infron.ai'
const presets='/dashboard/presets'
const keys='/dashboard/apiKeys'
const model='openai/gpt-4.1-mini'

async function probes(batch,secret){
 const child=spawn(root+'work/faq-recheck/env/lab/bin/python',
  ['-IB',root+'gateway_bench/preset_calls.py',dir,batch],
  {cwd:root,stdio:['pipe','ignore','ignore'],timeout:145000})
 await new Promise((resolve,reject)=>{
  child.once('error',reject)
  child.once('close',code=>code===0?resolve():reject(Error('incomplete request batch')))
  child.stdin.on('error',reject)
  child.stdin.end(secret)
 })
}

export async function runPreset(p,address,phase){
 const plan=await read('plan.json')
 check(plan.id==='API02'&&plan.presetConsent===true&&/^[a-f0-9]{32}$/.test(plan.token))
 const suffix=plan.token.slice(0,10),name='JB Preset '+suffix,keyName='JB Key '+suffix
 const slug='custom-jb-preset-'+suffix
 const snap=()=>p.snapshot({scope:'full_page'})
 const wait=(f,arg)=>p.waitForFunction(f,arg,{timeout:14000})
 const guard=async()=>check(await p.evaluate(a=>location.origin==='https://infron.ai'&&
  document.querySelector('aside button')?.title==='Personal'&&document.body.textContent.includes(a),address))
 const go=async path=>{
  await p.goto(origin+path)
  await wait(a=>document.querySelector('aside button')?.title==='Personal'&&document.body.textContent.includes(a),address)
  await guard();await snap()
 }
 const click=async selector=>{await snap();await p.click(selector)}
 const button=text=>click('loc=role:button[name="'+text+'"]')
 const menu=text=>click('loc=role:menuitem[name="'+text+'"]')
 const option=text=>click('loc=role:option[name="'+text+'"]')
 const closePopup=async()=>{
  if(await p.evaluate(()=>!!document.querySelector('[role=dialog]:not([data-state="closed"])')))await p.keyboard.press('Escape')
  await wait(()=>!document.querySelector('[role=dialog]'))
 }
 // Locate only the row whose generated name and slug match this execution.
 const card=async (action,count)=>{
  await wait(s=>document.querySelector('main')?.innerText.includes(s),slug)
  await guard()
  const idx=await p.evaluate(({name,slug,action,count})=>{
   const all=[...document.querySelectorAll('main button')]
   const matches=all.filter(b=>b.innerText.split('\n')[0].trim()===name)
   if(matches.length!==1)return -1
   let box=matches[0]
   while(box&&!box.innerText.includes('Apply to API key'))box=box.parentElement
   if(!box||!box.innerText.includes(slug)||!box.innerText.includes('Applied to '+count+' API key')||
      box.innerText.split('Apply to API key').length!==2)return -1
   const b=action==='view'?matches[0]:[...box.querySelectorAll('button')].find(b=>
    action==='apply'?b.innerText==='Apply to API key':!!b.querySelector('svg.lucide-ellipsis'))
   return all.indexOf(b)
  },{name,slug,action,count})
  check(idx>=0)
  await click('main button >> nth='+idx)
 }
 const detail=async (count,only)=>{
  await go(presets);await card('view',count)
  await wait(n=>document.querySelector('main')?.innerText.includes(n)&&document.querySelector('main').innerText.includes('Adjust config'),slug)
  const state=await p.evaluate(()=>{const t=document.querySelector('main').innerText
   return {only:t.match(/Providers only\s+(openai|azure)/i)?.[1],model:t.includes('openai/gpt-4.1-mini'),
    standard:/Service tier\s+standard/i.test(t),price:/Sort\s+Price/i.test(t),fallback:/Allow fallbacks\s+Off/.test(t),
    latency:/Max latency\s+p90: 8s/.test(t),zdr:/ZDR providers only\s+On/.test(t),deny:/No data training providers only\s+On/.test(t)}
  })
  check(state.only===only&&Object.values(state).every(Boolean))
  return state
 }
 const edit=async()=>{
  await click('text=Adjust config')
  await wait(m=>document.querySelector('main pre')&&document.querySelector('button[aria-label=Model]')?.innerText===m,model)
  check(await p.evaluate(n=>document.querySelector('main input')?.value===n,name))
 }
 const change=async(from,to)=>{
  await detail(1,from);await edit()
  const before=await preview(p)
  check(before.json.provider.only.join(',')===from)
  for(const provider of [from,to]){
   await click('button[aria-label="Providers only"]')
   await click('[role=option][data-value="'+provider+'"]')
   await wait(value=>(JSON.parse(document.querySelector('main pre').innerText).provider.only||[]).join(',')===value,provider===from?'':to)
   await closePopup()
  }
  before.json.provider.only=[to]
  check(JSON.stringify(before)===JSON.stringify(await preview(p)))
  await guard();await button('Save')
  await wait(()=>document.body.innerText.includes('immediately affect 1 assigned API keys'))
  await button('Update preset')
  await wait(s=>!document.querySelector('main input')&&document.querySelector('main')?.innerText.includes(s),slug)
  if(await p.evaluate(()=>location.pathname==='/dashboard/presets'))await card('view',1)
  await wait(({s,v})=>{const t=document.querySelector('main')?.innerText||''
   return t.includes(s)&&t.match(/Providers only\s+(openai|azure)/i)?.[1]===v
  },{s:slug,v:to})
  return new Date().toISOString()
 }
 const bind=async()=>{
  await go(presets);await card('apply',0)
  await wait(k=>document.querySelector('[role=dialog]')?.innerText.includes(k),keyName)
  const index=await p.evaluate(({k,n})=>{
   const d=document.querySelector('[role=dialog]')
   const boxes=[...d.querySelectorAll('[role=combobox]')]
   if(!d.innerText.includes('Apply preset '+n+' to an API key'))return -1
   const matches=boxes.filter(b=>{
    let el=b
    while(el&&el!==d&&!el.innerText.includes(k))el=el.parentElement
    return el&&el!==d&&el.querySelectorAll('[role=combobox]').length===1&&b.innerText==='No preset'
   })
   return matches.length===1?boxes.indexOf(matches[0]):-1
  },{k:keyName,n:name})
  check(index>=0)
  await click('[role=dialog] [role=combobox] >> nth='+index)
  await option(name);await guard()
  await button('Save 1 changes')
  await wait(()=>!document.querySelector('[role=dialog]'))
  await detail(1,'azure')
 }
 const revoke=async()=>{
  await go(keys)
  await wait(k=>document.querySelector('main tbody')?.innerText.includes(k),keyName)
  const i=await p.evaluate(k=>{
   const rows=[...document.querySelectorAll('main tbody tr')].filter(r=>r.innerText.includes(k))
   if(rows.length!==1)return -1
   const b=rows[0].querySelector('button svg.lucide-ellipsis-vertical')?.closest('button')
   return [...document.querySelectorAll('main button')].indexOf(b)
  },keyName)
  check(i>=0)
  await click('main button >> nth='+i);await menu('Delete')
  await wait(()=>document.querySelector('[role=alertdialog],[role=dialog]')?.innerText.includes('delete this API key?'))
  await guard();await button('Delete')
  await wait(k=>!document.querySelector('main').innerText.includes(k)&&!document.querySelector('[role=dialog],[role=alertdialog]'),keyName)
 }
 const remove=async()=>{
  await go(presets);await card('remove',0);await menu('Delete')
  await wait(n=>document.querySelector('[role=alertdialog],[role=dialog]')?.innerText.includes('Delete “'+n+'”?'),name)
  await guard();await button('Delete')
  await wait(s=>!document.querySelector('main').innerText.includes(s),slug)
  await go(presets)
  await wait(()=>document.querySelector('main')?.innerText.includes('Prioritize lowest price'))
  check(await p.evaluate(s=>!document.querySelector('main').innerText.includes(s),slug))
 }
 let made=false,issued=false,secret,complete=false
 const evidence={}
 await phase('preset')
 try{
  await go(presets)
  await wait(()=>document.querySelector('main')?.innerText.includes('Prioritize lowest price'))
  check(await p.evaluate(s=>!document.querySelector('main').innerText.includes(s),slug))
  await click('a[href="/dashboard/presets/new"]');await p.waitForSelector('#include-models')
  const steps=await capture(p,name)
  const config=steps.at(-1)
  const policy=config.json.provider
  check(config.model===model&&policy.only.join(',')==='azure'&&policy.allow_fallbacks===false&&
      policy.zdr&&policy.data_collection==='deny'&&policy.preferred_max_latency.p90===8)
  evidence.conflict=steps.find(x=>x.kind==='conflict').warning
  evidence.locked=steps.find(x=>x.kind==='privacy').fields.at(-1).every(Boolean)
  check(await p.evaluate(s=>'custom-'+document.querySelectorAll('main input')[1]?.value===s,slug))
  await guard();await button('Save');made=true
  await wait(s=>location.pathname==='/dashboard/presets'&&document.querySelector('main')?.innerText.includes(s),slug)
  evidence.readback=await detail(0,'azure')
  await edit()
  check(JSON.stringify(await preview(p))===JSON.stringify({json:config.json,fields:config.fields,model:config.model}))
  await go(keys)
  await wait(()=>document.querySelector('main')?.innerText.includes('No API keys')||document.querySelector('main tbody tr'))
  check(await p.evaluate(k=>!document.querySelector('main').innerText.includes(k),keyName))
  await button('Add new key');await p.waitForSelector('[role=dialog] input')
  await p.fill('[role=dialog] input',keyName)
  await click('text=No expiration');await option('1 hour')
  await guard();check(await p.evaluate(k=>document.querySelector('[role=dialog] input').value===k&&
    document.querySelector('[role=dialog]').innerText.includes('1 hour'),keyName))
  await button('Create');issued=true
  await wait(()=>document.querySelector('[role=dialog]')?.innerText.includes('Copy'))
  const values=await p.evaluate(()=>[...document.querySelectorAll('[role=dialog] span')]
   .filter(x=>!x.children.length&&/^\S{30,160}$/.test(x.textContent.trim())).map(e=>e.textContent.trim()))
  check(values.length===1);secret=values.pop()
  await closePopup();await bind()
  await probes('baseline',secret)
  evidence.openai=await change('azure','openai')
  await probes('openai',secret)
  evidence.azure=await change('openai','azure')
  await probes('restore',secret)
  // Timed second sample, independent of the duration of the first response.
  const remaining=Date.parse(evidence.azure)+106000-Date.now()
  if(remaining>0)await new Promise(done=>setTimeout(done,remaining))
  await guard();await probes('later',secret)
  secret=undefined
  await go('/dashboard/logs')
  evidence.logs={}
  for(let i=2;i<=11;i++){
   const id='PS'+i
   const ref=await readFile(dir+'private/'+id+'.ref','utf8')
   const field='input[placeholder=ID]'
   await click(field);await p.fill(field,ref);await p.press(field,'Enter')
   await wait(r=>document.querySelector('tbody td')?.textContent.trim()===r,ref)
   const price=await p.evaluate(r=>{
    const rows=[...document.querySelectorAll('tbody tr')]
    if(!rows.length||!rows.every(x=>x.cells[0].textContent.trim()===r&&x.innerText.includes('openai/gpt-4.1-mini')))return null
    return rows[0].cells[5]?.innerText.match(/\$([.\d]+)/)?.[1]
   },ref)
   check(price!=null)
   await click('loc=role:button[name="Details"] >> nth=0')
   await wait(r=>document.querySelector('[role=dialog]')?.textContent.includes(r),ref)
   const result={price}
   if(i===5){
    result.rejected=await p.evaluate(()=>/does not currently serve model.*google-vertex|PROVIDER_OPTIONS_FILTERED_ALL/i.test(document.querySelector('[role=dialog]').innerText))
   }else{
    await click('loc=role:tab[name="Decision Details"]')
    await wait(()=>document.querySelector('[role=dialog]')?.innerText.includes('View Full Decision Flow'))
    result.provider=await p.evaluate(()=>document.querySelector('[role=dialog]').innerText.match(/Final Provider\s*(azure|openai)/i)?.[1]?.toLowerCase())
    await button('View Full Decision Flow')
    await wait(r=>document.querySelectorAll('[role=dialog]')[1]?.textContent.includes(r),ref)
    result.policy=await p.evaluate(()=>{
     const t=document.querySelectorAll('[role=dialog]')[1].innerText
     return /Allow Fallback\s*No/i.test(t)&&/Data Collection\s*deny/i.test(t)&&/\bZDR\s*Yes/i.test(t)
    })
    await p.keyboard.press('Escape')
    await wait(()=>document.querySelectorAll('[role=dialog]').length===1)
   }
   evidence.logs[id]=result
   await closePopup()
  }
  complete=true
 }finally{
  secret=undefined
  await phase('cleanup')
  try{if(issued)await revoke()}finally{if(made)await remove()}
  await phase('preset')
 }
 if(complete)await writeFile(dir+'checks/preset.json',JSON.stringify({...evidence,resourcesCleared:true}),{mode:0o600})
}
