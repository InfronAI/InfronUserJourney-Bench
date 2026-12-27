import {catalog,pick} from './helpers.mjs';
const free='a[aria-label="Prime Intellect: INTELLECT-4 (free)"]';
const second='a[aria-label="LangChain: raven-1 (free)"]';
const entry={entry:'/models',ready:async ctx=>{
  await catalog(ctx);await ctx.see('button','Sign in');await ctx.see(free);
}};
const prices=async(ctx,card)=>ctx.wait(s=>{
  const t=document.querySelector(s)?.closest('li')?.innerText;
  return t?.includes('$0/M input tokens')&&t.includes('$0/M output tokens');
},card);
const cap=async(ctx,label,index,key)=>{
  const region='input[aria-label="Maximum filter value"]';
  await ctx.point('button',label);await pick(ctx,label);
  await ctx.wait(n=>[...document.querySelectorAll('input[aria-label="Maximum filter value"]')].filter(e=>e.getClientRects().length).length===n+1,index);
  await ctx.snapshot();
  await ctx.page.focus(region+' >> nth='+index);
  await ctx.key('Home');
  await ctx.wait(k=>new URLSearchParams(location.search).get(k)==='0',key);
  await ctx.pace(440);
};
const verifyTwo=async ctx=>{
  for(const card of [free,second])await prices(ctx,card);
  const data=await ctx.read(()=>{
    const p=new URLSearchParams(location.search);
    return {input:p.get('max_price'),output:p.get('max_output_price'),
      dual:[...document.querySelectorAll('main li')].filter(li=>li.innerText.includes('$0/M input tokens')&&li.innerText.includes('$0/M output tokens')).length};
  });
  return data;
};
export const student={
 N4:{...entry,start:'从市场整理下次课要用的清单',intent:'希望重新打开同一个网址后，输入和输出两个价格条件仍然有效。',first:'访客可以展开 Prompt pricing 和 Output pricing，两个条件分开设置。',
   async run(ctx){
     await ctx.act('keyboard','把输入价格上限设为 FREE','把 Prompt pricing 的上限滑块移到最左端。',async()=>{
       await cap(ctx,'Prompt pricing',0,'max_price');ctx.test('链接写入输入价上限',true);
     },'输入价格上限变为 0。还没有检查输出价格。');
     await ctx.act('keyboard','把输出价格上限也设为 FREE','确认输入和输出都没有单价。',async()=>{
       await cap(ctx,'Output pricing',1,'max_output_price');const d=await verifyTwo(ctx);
       ctx.test('链接同时写入两个上限',d.input==='0'&&d.output==='0');
       return '链接包含 max_price=0 和 max_output_price=0。当前已载入的双零价卡片有 '+d.dual+' 张。';
     });
     await ctx.act('reload','重新载入筛选后的 URL','检验能否留作下次课堂的入口。',async()=>{
       await ctx.refresh();await catalog(ctx);const d=await verifyTwo(ctx);ctx.metrics.after=d;
       ctx.test('输入和输出上限都保留',d.input==='0'&&d.output==='0');
       return d.input==='0'&&d.output==='0'?'重开后两个条件仍在地址里。':'有价格条件未保留。';
     });
     await ctx.act('scroll','检查两张免费卡片的输入、输出单价','不能只看标题中的 free。',async()=>{
       await ctx.point(free);await ctx.pace(570);await ctx.point(second);
       for(const s of [free,second])await prices(ctx,s);ctx.test('两款的输入和输出均为零价',true);
     },'INTELLECT-4 和 raven-1 的免费版均显示输入 $0/M 和输出 $0/M。');
   }},
 N1:{...entry,start:'从模型市场找免费文本模型',intent:'第一次准备课堂演示，不绑卡，先弄清每天能用几次。',first:'在独立的未登录浏览器里从 Models 入口开始。',
   async run(ctx){
     const {act,read,click,wait,point,test}=ctx;
     await act('scroll','核对第一张标有 free 的卡片','确认免费标签既包括输入也包括输出。',async()=>{
       await point(free);await prices(ctx,free);test('核实双零单价',true);
     },'INTELLECT-4 (free) 的输入、输出每百万 token 都为 $0。');
     await act('click','从导航进入 Pricing','寻找不购买额度的使用限制。',async()=>{
       await pick(ctx,'Pricing');await ctx.see('main','50 requests/day');await point('main td','Free\n50 requests/day');
       test('免费方案显示每日额度',true);
     },'Free 列的 Rate limits 写明 50 requests/day。');
     await act('click','展开有关限流的问答','了解每天以外的次数和条件。',async()=>{
       const q='Do you enforce rate limits?';await point('main button',q);await pick(ctx,q);await ctx.see('a','rate limits documentation');
       await wait(()=>document.querySelector('main').innerText.includes('20 requests per minute'));
     },'问答还提到免费模型每分钟 20 次，并提供详细限流文档。');
     await act('click','跟随文档核对免费用量表','分清累计购买、剩余余额和每日上限。',async()=>{
       await pick(ctx,'rate limits documentation','link');
       await ctx.see('td','Less than 10');await point('td','Less than 10');
       const d=await read(()=>({small:[...document.querySelectorAll('tr')].some(t=>/Less than 10\s+20\s+50/.test(t.innerText)),
         large:[...document.querySelectorAll('tr')].some(t=>/At least 10\s+20\s+1000/.test(t.innerText)),
         negative:/negative credit balance[^.]+free models/i.test(document.body.innerText)}));
       ctx.metrics.limit=d;test('区分累计购买量、负余额与次数',d.small&&d.large&&d.negative);
       return d.small&&d.large?'累计购买不足 10 credits 时每天 50 次，达到 10 后每天 1,000 次。两档均为每分钟 20 次。':'未看清两档限制。';
     });
     await act('scroll','检查余额过低的说明','确认免费请求是否也可能被拒。',async()=>{
       const el=await read(()=>[...document.querySelectorAll('li,p')].find(n=>n.innerText.includes('negative credit balance')&&n.innerText.length<610)?.innerText.trim());
       if(!el||!ctx.metrics.limit.negative)throw Error('Balance passage missing');
       await point('li,p',el);
     },'文档提示账户负余额时，免费模型也可能返回 402。达到 10 credits 是提高上限的条件。');
     await act('navigate','返回价格页，再打开 Models','从说明回到可以试用的型号。',async()=>{
       await read(()=>{history.back();return true;});
       await wait(()=>location.pathname==='/pricing'&&document.querySelector('main')?.innerText.includes('Free'));
       await pick(ctx,'Models');await catalog(ctx);await prices(ctx,free);
     },'返回模型市场，重新找到 INTELLECT-4 免费版。');
     await act('click','打开免费版的 Try this model','找到可以直接输入的试用页面。',async()=>{
       await click(free);await ctx.see('main button','Try this model');
       await click('loc=role:button[name="Try this model"] >> nth=0');
       await ctx.see('textarea[name="message"]');await ctx.see('button[aria-label="Sign in to generate"]');
       test('试用页明确要求先登录',true);
     },'Playground 有消息框。生成按钮要求先登录。');
     await act('input','试填一句中文，不发送','确认可以输入，避免触发登录或模型请求。',async()=>{
       const input='textarea[name="message"]';
       await ctx.click(input);await ctx.page.keyboard.insertText('用一句话解释什么是彩虹。');
       await wait(()=>document.querySelector('textarea[name="message"]')?.value.includes('彩虹'));
       test('试用框可以输入中文',true);
     },'未登录也可以输入中文草稿。没有点击生成，未验证实际可用次数。');
   }}
};
