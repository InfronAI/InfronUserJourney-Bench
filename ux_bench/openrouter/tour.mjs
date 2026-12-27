import {pick,catalog,find,card,detail} from './helpers.mjs';
import {openFlex,direct} from './endpoint.mjs';
const bedrock='a[href="/provider/amazon-bedrock"]',google='a[href="/provider/google-vertex"]';
const providers=async ctx=>{await ctx.wait(()=>location.pathname==='/providers'&&!!document.querySelector('main a[href="/provider/amazon-bedrock"]'));await ctx.see(google);};
async function channel(ctx,name,sel,path,product,model){
  await ctx.act('click','检查 '+name+' 的型号','从服务商列表核对官方云渠道与模型的对应关系。',async()=>{
    await ctx.click(sel);
    await ctx.wait(([path,product])=>location.pathname===path&&document.querySelector('main')?.innerText.includes(product),[path,product]);
    await ctx.see('main a',model);await ctx.point('main a',model);ctx.test(name+' 提供 '+product,true);
    return name+' 的实际目录列出 '+model+'。';
  });
}
export const tour={
 P1:{entry:'/',ready:async ctx=>{await ctx.see('a[href="/providers"]');await ctx.see('button','Sign in');},
   start:'从官网准备选型演示',intent:'想解释两家云平台怎样提供模型，以及 Flex 入口具体指什么。',first:'未登录访问官网。从页面的 Providers 进入服务商列表。',
   async run(ctx){
     const {act,read,wait,click,test}=ctx;
     await act('click','从首页下方点 Providers','找各家服务商实际列出的型号。',async()=>{
       await click('a[href="/providers"]');await providers(ctx);test('有两家目标服务商',true);
     },'列表同时有 Amazon Bedrock 和 Google Vertex。');
     await channel(ctx,'Amazon Bedrock',bedrock,'/provider/amazon-bedrock','Claude','Anthropic: Claude Sonnet 5.5');
     await act('navigate','返回服务商目录','在同一入口确认第二家云服务。',async()=>{
       await read(()=>{history.back();return true;});await providers(ctx);await ctx.point(google);
     },'仍可从目录定位 Google Vertex。');
     await channel(ctx,'Google Vertex',google,'/provider/google-vertex','Gemini','Google: Gemini Helium');
     await act('click','打开导航里的 Models','从云服务目录转入可以搜索的市场。',async()=>{
       await pick(ctx,'Models');await catalog(ctx);test('可搜索的模型市场已打开',true);
     },'进入 Models，可以输入模型名称。');
     await act('input','搜索一款包含 Flex 的模型','用 GLM 5.2 给同事演示可选的低成本路线。',async()=>{
       await ctx.type(find,'glm-5.2');await wait(()=>location.search.includes('glm-5.2')&&!!document.querySelector('a[aria-label="Z.ai: GLM 5.2"]'));
     },'找到 Z.ai: GLM 5.2 的型号卡片。');
     await act('click','在 GLM 5.2 的渠道中查找 Flex','确认具体渠道上的档位，而非发送模型请求。',async()=>{
       await click(card);await detail(ctx);
     },'GLM 5.2 详情展示各渠道的服务档位。');
     await openFlex(ctx);
     await act('click','查看指定档位的接入示例','区分真实可选端点和纯展示效果。',async()=>{
       await direct(ctx);await wait(()=>[...document.querySelectorAll('[role=dialog] pre')].some(e=>e.getClientRects().length&&e.innerText.includes('deepinfra/fp4/flex')));
       test('Flex 可通过示例选择，未执行请求',true);
     },'代码示例限定 deepinfra/fp4/flex。这里展示路由配置，不代表已发请求或取得实测速度。');
     await act('navigate','回到市场继续选型','演示完回到可继续搜索的界面。',async()=>{
       await read(()=>{location.assign('/models');return true;});await catalog(ctx);await ctx.see('button','Sign in');
     },'市场与搜索框重新可用。');
   }}
};
