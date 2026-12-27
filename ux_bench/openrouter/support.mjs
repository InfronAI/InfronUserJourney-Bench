import {catalog,pick,find} from './helpers.mjs';
import {narrow} from './creative.mjs';
const model='qwen/qwen3.8-27b:free';
export const publicSupport={
 S1:{entry:'/models',ready:catalog,
   start:'从工单中的完整型号查起',intent:'核实 Qwen 免费型号和 429 触发原因，只查公开资料，不发请求。',first:'没有本团队在 OpenRouter 的工单回执。先确认同一型号能否匹配。',
   scope:'仅查询公开目录与限流文档。未访问个人或团队的限额、日志或消费。',
   async run(ctx){
     const {act,wait,read,point,test}=ctx;
     await act('input','查询 qwen/qwen3.8-27b:free','先精确检查同一型号的免费变体。',async()=>{
       await narrow(ctx,model);await ctx.see('main','No matching models found');
       test('搜索直接命中指定免费变体',false);
     },'完整 ID 没有匹配结果。继续确认是否只缺少免费变体。');
     await act('input','缩短关键词，去掉供应商和免费后缀','排除按完整标识检索的写法问题。',async()=>{
       await narrow(ctx,'qwen3.8-27b');await wait(()=>!!document.querySelector('a[href="/qwen/qwen3.8-27b"]'));
       return '按型号可以找到 Qwen3.8 27B，继续检查变体。';
     });
     await act('click','加入已弃用的版本','防止把退役型号遗漏在默认范围之外。',async()=>{
       await point('main button','Inactive models');await pick(ctx,'Inactive models');await ctx.see('main','Show deprecated');
       await pick(ctx,'Show deprecated','checkbox');await wait(()=>location.search.includes('active=false'));await ctx.pace(820);
       const data=await read(()=>{const a=[...document.querySelectorAll('main li a[aria-label*="Qwen3.8"]')];
         return {variants:a.length,free:a.some(n=>n.pathname.endsWith(':free')),base:a.some(n=>n.pathname==='/qwen/qwen3.8-27b'),
           tee:a.some(n=>n.pathname.endsWith(':tee')),batch:a.some(n=>n.pathname.endsWith(':batch'))};});
       ctx.metrics.catalog=data;
       if(data.free||!data.base||!data.tee||!data.batch)throw Error('Catalog changed, re-evaluate prerequisites');
       await point('a[aria-label="Qwen: Qwen3.8 27B (TEE)"]');
       return '结果里看到基础版、TEE、batch。没有找到 :free，不能把其他版本的限额当成本题的答案。';
     });
     await act('navigate','打开此前找到的 Limits 链接','单独确认平台如何区分原因。',async()=>{
       await read(()=>{location.assign('/docs/api_reference/limits');return true;});
       await ctx.see('td','Less than 10');await point('td','Less than 10');
       const ok=await read(()=>/Less than 10\s+20\s+50/.test(document.body.innerText)&&/At least 10\s+20\s+1000/.test(document.body.innerText));
       test('查到免费请求的日、分钟限制',ok);
       return ok?'一般免费变体的分钟上限是 20。按历史购买分为每日 50 和 1,000 两档。':'没有核实两档具体数字。';
     });
     await act('scroll','对照负余额的拒绝原因','区分账户余额与限流错误。',async()=>{
       const el=await read(()=>[...document.querySelectorAll('li,p')].find(n=>n.innerText.includes('negative credit balance')&&n.innerText.length<610)?.innerText.trim());
       if(!el||!el.includes('402'))throw Error('No balance notice');
       await point('li,p',el);
     },'负余额可能让免费请求返回 402。不能将这条说明直接用于解释 429。');
     await act('click','定位 Handling 429 errors','检查平台限流和上游限制是否可以区分。',async()=>{
       await pick(ctx,'Handling 429 errors','link');await wait(()=>location.hash==='#handling-429-errors');
       await ctx.pace(950);await ctx.see('body','A 429 error can come from two places');
       test('明确区分平台和上游原因',true);
     },'文档指出 429 可能来自平台或上游。缺少同一免费变体和该次错误详情，无法定位具体触发项。');
   }}
};
