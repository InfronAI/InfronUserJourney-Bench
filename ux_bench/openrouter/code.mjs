import {glm,detail,open,pick} from './helpers.mjs';
import {openFlex,direct,flex,chooseLanguage,opened} from './endpoint.mjs';
const goToCode=ctx=>ctx.act('click','点 Use this endpoint directly','核对选中渠道后给出的调用示例。',async()=>{
  await direct(ctx);
  const has=await ctx.read(()=>[...document.querySelectorAll('[role=dialog] pre')].some(p=>p.getClientRects().length&&p.innerText.includes('deepinfra/fp4/flex')));
  ctx.test('直连示例里出现 Flex 端点',has);
  return has?'示例明确限定了 deepinfra/fp4/flex。':'示例已打开，没有读到目标端点。';
});
const inspect=async(ctx,ts,why,label)=>{
  const name=ts?'TypeScript':'Python';
  await ctx.act('click',label||'选择 '+name+' (OpenAI)',why,async()=>{
    const info=await chooseLanguage(ctx,flex,ts);
    return Object.values(info).every(Boolean)?'地址为 openrouter.ai/api/v1，型号是 z-ai/glm-5.2。only 指定 Flex，回退关闭。':'示例没有同时满足地址、型号和端点条件。';
  });
};
const glmDetail={entry:glm,ready:detail};
export const examples={
  D2:{...glmDetail,start:'给离线任务准备两份代码',intent:'同一个批处理需要 Python 和 TypeScript 示例，必须锁到 Flex。',first:'模型详情页的默认路由为 Standard。先在渠道表寻找低价档。',
    async run(ctx){
      await openFlex(ctx);await goToCode(ctx);
      await inspect(ctx,false,'核对 Python 客户端的主机与 only 参数。');
      await inspect(ctx,true,'切换语言，逐项对照型号、地址、端点与回退参数。');
    }},
  D3:{...glmDetail,start:'重建上次查看的代码',intent:'想重开同一个地址继续看基础版、TypeScript 和 Flex。',first:'先把要复查的端点和语言选好。',scope:'重设上次的端点和语言后，刷新原链接',
    async run(ctx){
      await openFlex(ctx);await goToCode(ctx);await inspect(ctx,true,'刷新之前先确认三项配置。');
      await ctx.act('reload','刷新这个端点链接','检查端点和 TypeScript 示例是否仍在。',async()=>{
        await ctx.refresh();await detail(ctx);
        await ctx.wait(()=>[...document.querySelectorAll('[role=dialog]')].some(e=>e.getClientRects().length&&e.innerText.includes('deepinfra/fp4/flex')),undefined,4750).catch(()=>{});
        const m=await ctx.read(()=>{
          const dialogs=[...document.querySelectorAll('[role=dialog]')].filter(d=>d.getClientRects().length);
          return {model:location.pathname==='/z-ai/glm-5.2',endpoint:dialogs.some(e=>e.innerText.includes('deepinfra/fp4/flex')),ts:dialogs.some(e=>e.querySelector('pre')?.innerText.includes('import OpenAI')),code:dialogs.some(e=>!!e.querySelector('pre'))};
        });
        ctx.metrics.reopened=m;
        ctx.test('刷新后端点和语言同时保留',m.endpoint&&m.ts);
        return (m.endpoint?'端点仍为 DeepInfra Flex。':'端点抽屉没有恢复。')+(m.ts?'TypeScript 代码还在。':m.code?'代码区仍在，语言和刷新前不同。':'代码弹窗已经关闭。');
      });
      if(!ctx.metrics.reopened.endpoint)await openFlex(ctx,'恢复之前选好的低价端点。');
      if(!ctx.metrics.reopened.code)await goToCode(ctx);
      await inspect(ctx,true,'再次核实三项参数都能找回。','核对恢复后的 TypeScript 代码');
    }}
};
