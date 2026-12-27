import {market,glm,card,catalog,detail,find,pick} from './helpers.mjs';
import {flex,locate,show,policy,openFlex} from './endpoint.mjs';
const standard={...flex,tier:''};
const page={entry:glm,ready:detail};
async function standardPrice(ctx) {
  await ctx.act('inspect','核对 DeepInfra 的标准报价','分清原价、折后价和供应商范围。',async()=>{
    const row=await locate(ctx,standard),prices=row.prices;
    const off=await ctx.read(()=>[...document.querySelectorAll('tr')].find(e=>e.innerText.startsWith('DeepInfra')&&e.cells.length===7)?.innerText.match(/\d+% off/i)?.[0]||'');
    ctx.metrics.standard=prices;ctx.metrics.discount=off;
    ctx.test('标准行有原价、现价与折扣',!!off&&prices[0].length===2);
    return '标准行 '+off+'。每百万输入 '+prices[0].join(' → ')+'，输出 '+prices[1].join(' → ')+'。';
  });
}
const query=async(ctx,q)=>{
  const had=await ctx.read(s=>!!document.querySelector(s)?.value,find);
  if(had){
    await ctx.click(find);await ctx.key('ControlOrMeta+A');
    for(const c of q){await ctx.page.keyboard.type(c);await ctx.pace(110);}
  }else await ctx.type(find,q);
  await ctx.wait(q=>new URLSearchParams(location.search).get('q')===q,q);
  await ctx.wait(()=>document.querySelector('main').innerText.includes('No matching models')||!!document.querySelector('a[aria-label="Z.ai: GLM 5.2"]'));
  await ctx.pace(640);
  return ctx.read(()=>!!document.querySelector('a[aria-label="Z.ai: GLM 5.2"]'));
};
export const procurement={
 B1:{entry:market,ready:catalog,start:'从折扣入口核对报价',intent:'供应商给的是 glm-5.2，我需要查清基础与 Fast 的折扣。',first:'Models 左侧有 Discounted 筛选。',
    async run(ctx){
      const {act,metrics,click,wait,test}=ctx;
      const toggle=async()=>pick(ctx,'Has a discount','checkbox');
      await act('click','展开 Discounted，勾选 Has a discount','先查看明确标有折扣的模型。',async()=>{
        await ctx.point('main button','Discounted');await pick(ctx,'Discounted');await ctx.see('main','Has a discount');await toggle();
        await wait(()=>location.search.includes('discount=true'));test('折扣条件已启用',true);
      },'地址出现 discount=true。');
      await act('input','原样搜索 glm-5.2','用同事发来的模型 ID 查找。',async()=>{
        metrics.exact=await query(ctx,'glm-5.2');test('原始 ID 在折扣列表有结果',metrics.exact);
        return metrics.exact?'找到目标卡片。':'折扣筛选下没有匹配模型。';
      });
      if(!metrics.exact)await act('input','把连字符换成空格','排除不同写法导致的漏检。',async()=>{
        metrics.space=await query(ctx,'glm 5.2');test('空格写法在折扣列表有结果',metrics.space);
        return metrics.space?'用空格后查到了基础版。':'换成空格仍然无结果。';
      });
      if(!metrics.space&&!metrics.exact)await act('click','只取消折扣条件','不改关键词，确认模型本身是否存在。',async()=>{
        await toggle();await ctx.see(card);
        test('全量列表有基础版',true);
      },'搜索结果里出现 Z.ai: GLM 5.2。');
      await act('click','打开基础版，核对渠道','在详情查看是否有渠道级折扣。',async()=>{
        await click(card);await detail(ctx);
        const fast=await ctx.read(()=>[...document.querySelectorAll('main table tr')].some(e=>/\bFast\b/.test(e.innerText)));
        metrics.fast=fast;
        return fast?'Fast 显示在渠道行。没有单独的 Fast 型号卡片。':'已进入基础版的渠道表。';
      });
      await standardPrice(ctx);
    }},
 B2:{...page,start:'试算同一模型两种负载',intent:'100 万输入配 10 万输出，再把输出增到 100 万，看看哪条 Flex 更便宜。',first:'先核对相同计价单位，再看有多少条可选的 Flex。',scope:'实际检查可选路由，按目录价试算，不发送请求',
    async run(ctx){
      await standardPrice(ctx);
      await ctx.act('inspect','读 Opt-in service tiers 下的 Flex 行','核对可见端点数和每百万输入、输出价格。',async()=>{
        const row=await locate(ctx,flex);ctx.metrics.flex=row.prices;ctx.metrics.count=row.count;
        ctx.test('同一型号提供两条可核对的 Flex',row.count>=2);
        return row.count+' 行 Flex。DeepInfra 输入 '+row.prices[0].at(-1)+'，输出 '+row.prices[1].at(-1)+'。';
      });
      await ctx.act('click','打开端点详情，复查试算依据','按原任务的两种 token 数估价，忽略缓存。',async()=>{
        const row=await show(ctx,flex),[a,b]=row.prices.map(v=>Number(v.at(-1).slice(1)));
        if(!Number.isFinite(a+b))throw Error('No valid prices');
        const cost=ctx.metrics.cost=[Number((a+b/10).toFixed(6)),Number((a+b).toFixed(6))];
        return '目录价试算约 $'+cost[0]+' 和 $'+cost[1]+'。'+(row.count<2?'只有一条 Flex，无法比较两家。':'还需核对第二条路线。');
      });
    }},
 B3:{...page,start:'核实两条低价路由的留存说明',intent:'只考虑明确说明零留存的渠道，不能从不训练推断零留存。',first:'从模型详情供应商表定位 Flex。',scope:'核对实际可见的渠道和数据说明，仅依据页面声明',
    async run(ctx){
      await openFlex(ctx);
      await ctx.act('inspect','对照地区、输出上限和留存','把 Prompt training、Retention 与 ZDR 分开阅读。',async()=>policy(ctx,flex));
      await ctx.act('keyboard','关闭抽屉，返回 Flex 区域','寻找可在同一档位比较的第二家供应商。',async()=>{
        await ctx.key('Escape');await ctx.wait(()=>![...document.querySelectorAll('[role=dialog]')].some(n=>n.getClientRects().length&&n.innerText.includes('deepinfra/fp4/flex')));
        const row=await locate(ctx,flex);ctx.test('有第二条可比较的 Flex',row.count>=2);
        return row.count===1?'Flex 分区只有一行。常规路由不算作同档候选。':'找到 '+row.count+' 个 Flex 候选。';
      });
    }}
};
