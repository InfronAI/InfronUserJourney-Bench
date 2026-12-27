import {detail,open,pick} from './helpers.mjs';
const target='Use this endpoint directly';
export const flex={name:'DeepInfra',tier:'Flex',slug:'deepinfra/fp4/flex',id:'z-ai/glm-5.2'};
export async function locate(ctx,{name,tier}){
  await ctx.snapshot();
  const r=await ctx.read(({name,tier})=>{
    const label='Open '+name+' details';
    const buttons=Array.from(document.querySelectorAll('button[aria-label]')).filter(b=>b.getAttribute('aria-label')===label);
    const i=buttons.findIndex(b=>{
      const row=b.closest('tr');
      return b.getClientRects().length>0&&row?.cells.length>=7&&(!tier||row.innerText.split(/\s+/).includes(tier));
    });
    if(i<0)return null;
    const b=buttons[i], row=b.closest('tr');
    b.scrollIntoView({behavior:'smooth',block:'center',inline:'nearest'});
    const prices=[...row.cells].slice(1,3).map(c=>c.innerText.match(/\$[0-9.]+/g)||[]);
    const count=[...row.closest('table').rows].filter(r=>r.cells.length===row.cells.length&&r.innerText.split(/\s+/).includes(tier)).length;
    return {i,prices,count};
  },{name,tier});
  if(!r)throw Error('No matching public endpoint');
  await ctx.pace(880);
  const selector='button[aria-label="Open '+name+' details"]';
  const box=await ctx.read(({selector,i})=>{
    const b=document.querySelectorAll(selector)[i];
    const a=b?.getBoundingClientRect();
    return a&&a.top>0&&a.bottom<innerHeight?[Math.round(a.x+a.width/2),Math.round(a.y+a.height/2)]:null;
  },{selector,i:r.i});
  if(!box)throw Error('Endpoint not in view');
  await ctx.page.mouse.move(...box,{steps:12,label:'定位供应商服务档位'});
  await ctx.pace(220);
  return {...r,selector:selector+' >> nth='+r.i};
}
export const opened=async ctx=>{await ctx.see('[role=dialog] button',target);await ctx.see('[role=dialog]','Max output');};
export async function show(ctx,ep){
  const row=await locate(ctx,ep);
  await ctx.snapshot();await ctx.page.click(row.selector);await opened(ctx);
  const match=await ctx.read(slug=>[...document.querySelectorAll('[role=dialog]')].some(d=>d.getClientRects().length&&d.innerText.toLowerCase().includes(slug.toLowerCase())),ep.slug);
  if(!match)throw Error('Different endpoint');
  return row;
}
export async function openFlex(ctx,why='找适合离线任务的低成本端点。'){
  await ctx.act('click','从渠道表打开 DeepInfra Flex',why,async()=>{
    const row=await show(ctx,flex);
    ctx.metrics.flexRows=row.count;ctx.test('进入指定 Flex 端点',true);
    return '进入 deepinfra/fp4/flex。渠道表里找到 '+row.count+' 条标有 Flex 的路线。';
  });
}
export async function direct(ctx){
  await ctx.click('[role=dialog] button',target);
  await ctx.see('[role=dialog] button','Python (OpenAI)');
  await ctx.see('[role=dialog] pre','allow_fallbacks');
}
export const checkSnippet=async(ctx,ep,ts)=>{
  await ctx.wait(isTS=>[...document.querySelectorAll('[role=dialog] pre')].some(p=>p.getClientRects().length&&p.innerText.includes(isTS?'import OpenAI':'from openai import')),ts);
  return ctx.read(({slug,id})=>{
    const pre=[...document.querySelectorAll('[role=dialog] pre')].filter(p=>p.getClientRects().length).at(-1);
    const t=pre.innerText;
    return {host:t.includes('https://openrouter.ai/api/v1'),model:t.includes(id),endpoint:t.includes(slug),only:/["']only["']/.test(t),noFallback:/allow_fallbacks["']:\s*false/i.test(t)};
  },{slug:ep.slug,id:ep.id});
};
export async function scrollCode(ctx,ep){
  const scrolled=await ctx.read(slug=>{
    const p=[...document.querySelectorAll('[role=dialog] pre')].filter(e=>e.getClientRects().length).at(-1);
    const target=[...p.querySelectorAll('span')].find(n=>n.innerText?.includes(slug)&&n.innerText.length<slug.length+6);
    if(!target)return false;
    const rect=target.getBoundingClientRect();
    p.scrollBy({top:rect.top-p.getBoundingClientRect().top-p.clientHeight*.50,behavior:'smooth'});
    return true;
  },ep.slug);
  if(!scrolled)throw Error('No endpoint line');
  await ctx.pace(555);
  await ctx.wait(slug=>[...document.querySelectorAll('[role=dialog] pre span')].some(n=>{
    if(!n.innerText?.includes(slug)||n.innerText.length>slug.length+6)return false;
    const p=n.closest('pre').getBoundingClientRect(),b=n.getBoundingClientRect();
    return b.top>p.top&&b.bottom<p.bottom&&b.top<innerHeight;
  }),ep.slug);
}
export async function chooseLanguage(ctx,ep,ts){
  const name=ts?'TypeScript':'Python';
  await ctx.click('[role=dialog] button',name+' (OpenAI)');
  const data=await checkSnippet(ctx,ep,ts);
  ctx.metrics[name]=data;ctx.test(name+' 主机、型号、端点和禁止回退都匹配',Object.values(data).every(Boolean));
  await ctx.pace(860);await scrollCode(ctx,ep);
  return data;
}
export async function policy(ctx,ep){
  await ctx.point('[role=dialog] h3','Data policy');
  const fields=await ctx.read(()=>{
    const fields={};
    for(const s of document.querySelectorAll('[role=dialog] span')){
      if(!s.getClientRects().length)continue;
      const label=s.innerText.trim();
      if(!['Prompt training','Region','Max output','Retention','ZDR compatible','Precision'].includes(label))continue;
      const val=s.parentElement.innerText.trim().split('\n').at(-1);
      if(/^[a-z0-9 ,.()+/-]{1,40}$/i.test(val))fields[label]=val;
    }
    return fields;
  });
  ctx.metrics[ep.name+'Policy']=fields;
  ctx.test(ep.name+' 有独立训练和留存字段',!!(fields['Prompt training']&&fields.Retention));
  return (fields.Region||'地区未确认')+'，输出上限 '+(fields['Max output']||'未确认')+'。训练为 '+(fields['Prompt training']||'未知')+'，留存为 '+(fields.Retention||'未确认')+'。';
}
