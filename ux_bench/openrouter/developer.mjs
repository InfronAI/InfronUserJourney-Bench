import {market,glm,find,card,catalog,detail,searchGLM,focus,pick,code} from './helpers.mjs';
export const developer={
 D1:{entry:market,ready:catalog,start:'从模型市场找基础版',intent:'同事只给了 glm-5.2，我想确认基础版能调用工具。',first:'从 Models 列表的站内搜索框开始。',
    async run(ctx){
      const {act,click,read,wait,test,metrics,point}=ctx;
      await searchGLM(ctx);
      await act('click','打开 Z.ai 的 GLM 5.2','核对型号的完整 ID。',async()=>{
        await click(card);await wait(()=>location.pathname==='/z-ai/glm-5.2'&&document.querySelector('main')?.innerText.includes('z-ai/glm-5.2'));
        test('打开正确的模型详情',true);
      },'详情页写明 z-ai/glm-5.2，没有 Fast 后缀。');
      await act('click','展开模型说明','查找工具使用能力的明确说明。',async()=>{
        await point('main button','Show more');await pick(ctx,'Show more');await ctx.see('main button','Show less');
        const tool=await read(()=>/tool use/i.test(document.querySelector('main').innerText.split('Show less')[0]));
        test('说明提到工具使用',tool);metrics.toolUse=tool;
        return tool?'展开后能读到 tool use。这里确认了描述，未调用接口。':'展开的说明里未找到 tool use。';
      });
      await act('click','到 Providers 看看 Fast 在哪里','确认这里的 Fast 标签对应型号还是服务渠道。',async()=>{
        await click('a[href$="#providers"]');await detail(ctx);
        const first=await read(()=>[...document.querySelectorAll('main table tbody tr')].findIndex(e=>/\bFast\b/.test(e.innerText)));
        if(first>=0){
          await read(()=>[...document.querySelectorAll('main table tbody tr')].find(e=>/\bFast\b/.test(e.innerText)).scrollIntoView({behavior:'smooth',block:'center'}));
          await ctx.pace(610);
        }
        metrics.fastRow=first;test('能在详情区辨认 Fast 渠道',first>=0);
        return first>=0?'Fast 出现在基础模型的渠道表里，不能据此当作另一个独立型号。':'当前渠道表中没有找到 Fast。';
      });
    }},
 K1:{entry:market,ready:catalog,start:'全程用键盘找基础版',intent:'从页面开头找搜索框，再打开正确的详情。',first:'不使用鼠标，也不直接设置焦点。',
    async run(ctx){
      const {act,key,wait,test,metrics}=ctx;
      await act('keyboard','用 Tab 找到模型搜索框','验证通过页面焦点顺序可以输入型号。',async()=>{
        const n=await focus(ctx,()=>document.activeElement.matches('input[placeholder="Search models..."]'),62);
        if(n===null)throw Error('No search focus');
        metrics.toSearch=n;test('键盘可以进入搜索框',true);
        return '按了 '+n+' 次 Tab，进入 Search models。';
      });
      await searchGLM(ctx,true);
      await act('keyboard','继续按 Tab 到基础版','不借助鼠标，检查从输入框到结果的距离。',async()=>{
        const n=await focus(ctx,()=>document.activeElement.closest('a')?.pathname==='/z-ai/glm-5.2',62);
        metrics.toModel=n;test('能用键盘定位基础版',n!==null);
        return n===null?'62 次 Tab 以内未到达目标型号。':'继续按 '+n+' 次 Tab，焦点到达 GLM 5.2 链接。';
      });
      if(metrics.toModel!==null)await act('keyboard','按 Enter 打开基础版','核对型号和页面标题。',async()=>{
        await key('Enter');await wait(()=>location.pathname==='/z-ai/glm-5.2'&&document.querySelector('main')?.innerText.includes('z-ai/glm-5.2'));
        test('键盘打开基础版详情',true);
      },'到达 z-ai/glm-5.2 详情，整个过程没有用鼠标。');
    }}
};
