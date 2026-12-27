// Record only the empty new-preset editor. Stop before saving or displaying any key.
import {record} from './stream.mjs'
import {pointer} from './pointer.mjs'
import {writeFile} from 'node:fs/promises'
import {fileURLToPath} from 'node:url'
import {size,dims} from '../sequence/film.mjs'

async function take(p,fn){
 const home=new URL('./raw/form/',import.meta.url)
 const observe=()=>p.snapshot({scope:'full_page'})
 const guard=url=>{
  const u=new URL(url)
  if(u.origin!=='https://infron.ai'||u.pathname!=='/dashboard/presets/new')throw Error('form')
 }
 guard(await p.url())
 await size(p)
 await observe()
 await p.evaluate(()=>{
  const style=document.createElement('style')
  style.textContent='body,body *{visibility:hidden!important}main,main *,[role=dialog],[role=dialog] *,[role=listbox],[role=listbox] *,[data-sonner-toast],[data-sonner-toast] *,.jb-real-pointer{visibility:visible!important}'
  document.head.append(style)
 })
 await p.evaluate(pointer)
 const rec=await record(p,fileURLToPath(home),guard,dims)
 const steps=[],now=()=>Date.now()-rec.start
 const step=async(label,action,delay,kind='config')=>{
  const ms=now(),clicks=[]
  const click=async selector=>{await observe();clicks.push(now());await p.click(selector)}
  const data=await action(click)
  const ready=now()
  await new Promise(r=>setTimeout(r,delay))
  rec.check()
  steps.push({ms,ready,still:now()-200,clicks,label,kind,page:'/dashboard/presets/new',...data})
 }
 try{
  await fn(step,p,observe)
  const cap=await rec.finish()
  await writeFile(new URL('take.json',home),JSON.stringify({cap,steps}))
  return steps
 }catch(e){await rec.stop();throw e}
}
export const preview=async p=>p.evaluate(()=>{
 const json=JSON.parse(document.querySelector('main pre').innerText)
 const fields=[...document.querySelectorAll('main [role=switch]')].map(e=>[e.id,e.getAttribute('aria-checked')==='true',e.disabled])
 return {json,fields:fields.map(e=>e.slice(1)),model:document.querySelector('button[aria-label=Model]')?.innerText}
})
export const capture=async (page,name)=>take(page,async(step,p,snap)=>{
 const sw='main [role=switch] >> nth=',combo='main [role=combobox] >> nth='
 const esc=async()=>{if(await p.evaluate(()=>!!document.querySelector('[role=dialog]')))await p.keyboard.press('Escape')}
 await step('新建独立预设，核对名称生成的调用标识',async c=>{
  await p.waitForSelector('#include-models')
  await snap()
  await p.fill('main input >> nth=0',name)
  await p.fill('main textarea','JourneyBench • isolated routing check')
  return {initial:await p.evaluate(()=>[...document.querySelectorAll('main [role=switch]')].map(e=>e.getAttribute('aria-checked')==='true'))}
 },1800,'new')
 await step('按模型名搜索并指定 GPT-4.1 mini',async c=>{
  await c('#include-models');await c('button[aria-label=Model]');await snap()
  await p.fill('[role=dialog] input[placeholder="Search models..."]','gpt-4.1-mini')
  await p.waitForFunction(()=>document.querySelectorAll('[role=option]').length===1&&document.querySelector('[role=option]').innerText.trim()==='openai/gpt-4.1-mini',null,{timeout:5000})
  await c('[role=option]');await esc()
 },1800,'model')
 await step('打开服务等级，检查 Flex 的回退选项',async c=>{
  await c('#include-service-tier');await c(combo+1);await c('loc=role:option[name="Flex"]')
  return preview(p)
 },2000,'tier')
 await step('切换到 Standard，按延迟排序',async c=>{
  await c(combo+1);await c('loc=role:option[name="Standard"]');await c('#include-provider-routing')
  await c(combo+2);await c('loc=role:option[name="Latency"]')
  return preview(p)
 },1600)
 await step('将供应商限定为 Azure',async c=>{
  await c('button[aria-label="Providers only"]');await c('[role=option][data-value="azure"]');await esc()
  return preview(p)
 },1650,'only')
 await step('再选排除项，检查互斥提示与原值',async c=>{
  await p.waitForFunction(()=>!document.querySelector('[role=dialog]'))
  await c('button[aria-label="Providers ignore"]');await c('[role=option][data-value="azure"]')
  const warning=await p.evaluate(()=>[...document.querySelectorAll('[data-sonner-toast]')].some(e=>e.innerText.includes('Clear Providers only')))
  return {warning,...await preview(p)}
 },1650,'conflict')
 await step('关闭供应商回退，按价格排序',async c=>{
  await esc();await c(sw+3);await c(combo+2);await c('loc=role:option[name="Price"]')
  return preview(p)
 },1600)
 await step('高级选项试填延迟 P90 和 fp16 量化',async c=>{
  await c('#include-advanced-settings');await snap()
  await p.fill('input[aria-label="Max latency P90"]','8')
  await c('loc=role:button[name="fp16"]')
  return preview(p)
 },2000,'advanced')
 await step('取消量化限制，保留延迟偏好',async c=>{
  await c('loc=role:button[name="fp16"]')
  return preview(p)
 },1250)
 await step('启用 ZDR，核对不用于训练是否联动并锁定',async c=>{
  await c('#include-compliance');await c(sw+6)
  return preview(p)
 },2200,'privacy')
 await step('核对编译后 JSON，确认仅允许 Azure 且关闭回退',async()=>{
  await p.evaluate(()=>document.querySelector('main pre').scrollIntoView({block:'center'}))
  return preview(p)
 },2400,'review')
})
