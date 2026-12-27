// The keyboard-only role never uses mouse movement or programmatic focus.
const search='input[placeholder="Search Models ..."]';
const sonnet='/models/anthropic/claude-sonnet-4.6';
const glm='/models/z-ai/glm-5.2';
async function focus(ctx, predicate, limit=36, name='Tab') {
  const {page,read,pace,snapshot}=ctx;
  await snapshot();
  for(let n=0;n<=limit;n++){
    if(await read(predicate))return n;
    if(n<limit){await page.keyboard.press(name);await pace(155);}
  }
  return null;
}
const readyTable=async({wait})=>wait(()=>[...document.querySelectorAll('tbody tr')].some(r=>r.cells[0]?.innerText.includes('Amazon Bedrock')));
const tabList=()=>{const a=document.activeElement;return a?.getAttribute('role')==='tab'&&['TypeScript','Python','cURL'].includes(a.innerText?.trim())};
const codeVisible=()=>{const r=document.querySelector('pre')?.getBoundingClientRect();return !!r&&r.top<innerHeight&&r.bottom>90};
const sortActive=()=>document.activeElement.getAttribute('aria-label')==='Sort providers';
const latency=()=>document.activeElement?.getAttribute('role')==='option'&&document.activeElement.innerText.trim()==='Latency';
const baseActive=()=>{const a=document.activeElement,target=document.querySelector('[role=listbox] [aria-label="z-ai/glm-5.2"]');
  return !!target&&(a===target||target===document.getElementById(a?.getAttribute('aria-activedescendant')||'')||target.getAttribute('aria-selected')==='true'||target.hasAttribute('data-highlighted'));};

export const keyboard={
 K1:{entry:'/models',ready:async({see})=>{await see(search);await see('article h3');},
    start:'只用键盘浏览市场',intent:'我不碰鼠标，要打开基础版而不是 Fast。',first:'从页面开头出发，先找搜索框。',
    async run(ctx){
      const {act,page,wait,read,key,test,metrics}=ctx;
      await act('keyboard','用 Tab 找到搜索框','确认不用鼠标也能进入搜索。',async()=>{
        const n=await focus(ctx,()=>document.activeElement?.matches('input[placeholder="Search Models ..."]'));
        if(n===null)throw Error('No search focus');
        metrics.toSearch=n;test('键盘可以进入搜索框',true);
        return '按了 '+n+' 次 Tab，焦点进入模型搜索框。';
      });
      await act('input','键入 glm-5.2','识别基础版在候选中的位置。',async()=>{
        for(const char of 'glm-5.2'){await page.keyboard.type(char);await ctx.pace(135);}
        await wait(()=>document.querySelector('[role=listbox] [aria-label="z-ai/glm-5.2"]')&&document.querySelector('[role=listbox] [aria-label="z-ai/glm-5.2-fast"]'));
        metrics.rank=await read(()=>[...document.querySelectorAll('[role=listbox] [aria-label]')].findIndex(n=>n.getAttribute('aria-label')==='z-ai/glm-5.2')+1);
        test('同时出现两个版本',metrics.rank>0);
        return '两个版本都出现了。基础版在第 '+metrics.rank+' 项。';
      });
      await act('keyboard','用方向键选择基础版','尝试常见的下拉候选操作。',async()=>{
        const n=await focus(ctx,baseActive,metrics.rank,'ArrowDown');
        await wait(baseActive,undefined,600).catch(()=>{});
        metrics.arrow=await read(baseActive);
        test('方向键选中目标项',metrics.arrow);
        return metrics.arrow?'方向键定位到基础版。':'按下方向键后，基础版仍未被选中。需要换一种办法。';
      });
      if(!metrics.arrow)await act('keyboard','改用 Tab 逐项移动','跳过清除按钮和其他候选。',async()=>{
        const n=await focus(ctx,baseActive,metrics.rank+5);
        metrics.tabs=n;test('Tab 可到达基础版',n!==null);
        if(n===null)throw Error('No matching focus');
        return '继续按了 '+n+' 次 Tab，焦点到达 z-ai/glm-5.2。';
      });
      await act('keyboard','按 Enter 确认','检查是否进入目标型号。',async()=>{
        if(!await read(baseActive))throw Error('Focus lost');
        await key('Enter');await wait(()=>location.pathname==='/models/z-ai/glm-5.2'&&document.body.innerText.includes('Choose a service tier'));
        test('打开 GLM 5.2 基础版详情',true);
      },'成功打开基础版，完成全键盘路径。');
    }},
 K2:{entry:glm,ready:async({see})=>{await see('[aria-label="Select Flex tier"]');await see('pre','service_tier');},
    start:'从基础版详情继续',intent:'我想复制 TypeScript 示例，批量任务可以用 Flex。',first:'服务档位和 Quick Start 入口位于同一个详情页。',
    async run(ctx){
      const {act,key,wait,read,test,metrics,pace}=ctx;
      await act('keyboard','用 Tab 选中 Flex，按空格','切换服务档位。',async()=>{
        const n=await focus(ctx,()=>document.activeElement?.getAttribute('aria-label')==='Select Flex tier');
        if(n===null)throw Error('Missing tier');
        await key('Space');await wait(()=>/service_tier.{0,14}flex/i.test(document.querySelector('pre')?.innerText));
        test('选择 Flex 有效',true);metrics.toFlex=n;
        return '按 Tab '+n+' 次后用空格选择，示例的档位参数已是 Flex。';
      });
      await act('keyboard','反向 Tab 回到 Quick Start','查看刚才选择的档位对应的示例。',async()=>{
        const n=await focus(ctx,()=>document.activeElement?.innerText?.trim()==='Quick Start',12,'Shift+Tab');
        if(n===null)throw Error('Quick Start unreachable');
        await key('Enter');await wait(()=>location.pathname.endsWith('/quick-start'));
        await wait(codeVisible,undefined,3250).catch(()=>{});
        await pace(470);
        metrics.firstCode=await read(codeVisible);
        test('示例出现在视口内',metrics.firstCode);
        return metrics.firstCode?'回车激活 Quick Start，页面滚动到代码区。':'地址已切到 Quick Start，代码暂时不在屏幕内。';
      });
      await act('keyboard','再按一次 Tab','预期焦点会进入代码区的语言选择。',async()=>{
        await key('Tab');await pace(550);
        const near=await read(tabList),visible=await read(codeVisible);
        metrics.near=near;metrics.codeVisible=visible;
        test('下一个焦点位于可见代码语言栏',near&&visible);
        return near?'焦点已进入代码的语言栏。':(visible?'焦点没有落在语言栏。':metrics.firstCode?'页面跳离了刚才看到的代码区，要重新找到语言栏。':'焦点仍在代码区以外，需要继续导航。');
      });
      if(!metrics.near)await act('keyboard','沿 Tab 顺序找回语言栏','核对恢复到示例需要多少额外操作。',async()=>{
        const n=await focus(ctx,tabList,52);metrics.toLanguage=n;
        test('能重新定位语言栏',n!==null);
        return n===null?'在本轮限定的 52 次 Tab 内没有找回。':'额外按了 '+n+' 次 Tab 才到达语言栏。';
      });
      if(await read(tabList))await act('keyboard','右方向键切换到 TypeScript','核验 Flex 参数仍保留。',async()=>{
        for(let i=0;i<3&&!await read(()=>document.activeElement.innerText.trim()==='TypeScript');i++){await key('ArrowRight');await pace(250);}
        await wait(()=>document.querySelector('pre')?.innerText.includes('baseURL:'),undefined,2200).catch(()=>{});
        const ok=await read(()=>document.querySelector('pre')?.innerText.includes('baseURL:')&&/service_tier.{0,14}flex/i.test(document.querySelector('pre').innerText));
        test('TypeScript 包含 Flex',ok);
        return ok?'示例已切换，TypeScript 参数仍为 Flex。':'未观察到带有 Flex 参数的 TypeScript 示例。';
      });
    }},
 K3:{entry:sonnet,ready:readyTable,start:'从 Claude Sonnet 4.6 详情开始',intent:'只用键盘核对 Bedrock 的端点信息和 BYOK 支持。',first:'渠道列表中有 Amazon Bedrock，需要进入该行详情。',
    async run(ctx){
      const {act,key,read,metrics,test,pace}=ctx;
      await act('keyboard','按 Tab 到达渠道表头','从表头开始检查每行的焦点顺序。',async()=>{
        const n=await focus(ctx,()=>document.activeElement.getAttribute('aria-label')==='Explain throughput',42);
        if(n===null)throw Error('No focused header');
        metrics.header=n;test('键盘到达渠道表头',true);
        return '按了 '+n+' 次 Tab。焦点停在吞吐量说明。';
      });
      await act('keyboard','沿各行寻找详情入口','要求焦点到达 Bedrock 行或可打开详情的按钮。',async()=>{
        const order=[];
        for(let i=0;i<24;i++){
          await key('Tab');await pace(290);
          const stop=await read(()=>{
            const a=document.activeElement,r=a.closest('tbody tr');
            if(!r)return a.closest('table')?'header':'exit';
            if(!r.cells[0].innerText.includes('Amazon Bedrock'))return 'other';
            if(a===r)return 'row';
            return a.getAttribute('aria-label')==='Copy endpoint slug'?'copy':'other-control';
          });
          order.push(stop);if(stop==='exit'||stop==='row'||stop==='other-control')break;
        }
        metrics.order=order;test('Bedrock 行有独立详情焦点',order.includes('row')||order.includes('other-control'));
        if(order.includes('copy')&&order.at(-1)==='exit')return '在 Bedrock 行只停在复制按钮上，继续 Tab 已离开表格。';
        return order.at(-1)==='exit'?'已离开表格，期间没有到达详情入口。':'出现其他焦点，需要复核是否能打开详情。';
      });
      await act('inspect','核对可聚焦的控件','区分无法访问和漏看了某个按钮。',async()=>{
        const data=await read(()=>{
          const row=[...document.querySelectorAll('tbody tr')].find(r=>r.cells[0]?.innerText.includes('Amazon Bedrock'));
          const focusable=[...row.querySelectorAll('a[href],button,[tabindex],[role=button]')].filter(a=>a.tabIndex>=0&&!a.disabled);
          return {rowStop:row.tabIndex>=0,count:focusable.length,onlyCopy:focusable.length===1&&focusable[0].getAttribute('aria-label')==='Copy endpoint slug'};
        });
        Object.assign(metrics,data);
        test('可以在详情抽屉中核对 BYOK',await read(()=>!!document.querySelector('[role=dialog]')?.innerText.includes('BYOK')));
        return !data.rowStop&&data.onlyCopy?'该行自身不能接收 Tab，唯一能聚焦的控件用于复制。未能核对 BYOK。':'这次没有确认详情入口和 BYOK，需要再检查。';
      });
    }},
 K4:{entry:sonnet,ready:readyTable,start:'重新检查渠道排序',intent:'我误选了排序项，想先取消再确认。',first:'详情页提供按不同指标排序的菜单。',
    async run(ctx){
      const {act,read,key,wait,test,metrics}=ctx;
      await act('keyboard','用 Tab 找到排序菜单','先确认目前的排序依据。',async()=>{
        const n=await focus(ctx,sortActive,42);
        if(n===null||!await read(()=>document.activeElement.innerText.includes('Input price')))throw Error('Unexpected sort state');
        metrics.toSort=n;
        return '按了 '+n+' 次 Tab，菜单显示按输入价格排序。';
      });
      const choose=async()=>{
        if(!await read(sortActive))throw Error('Sort focus lost');
        await key('Enter');await wait(()=>document.activeElement.getAttribute('role')==='option');
        if(await focus(ctx,latency,7,'ArrowDown')===null)throw Error('No latency option');
      };
      await act('keyboard','展开并移到 Latency','先试选延迟，不确认。',choose,'方向键将焦点移到了延迟选项。');
      await act('keyboard','按 Esc 取消','确认原排序和焦点都还在。',async()=>{
        await key('Escape');await wait(()=>!document.querySelector('[role=listbox]'));
        metrics.cancel=await read(sortActive)&&await read(()=>document.activeElement.innerText.includes('Input price'));
        test('取消后回到原排序',metrics.cancel);
        return metrics.cancel?'排序仍是输入价格，焦点回到了菜单。':'焦点或原排序未恢复。';
      });
      if(metrics.cancel)await act('keyboard','重新展开，按 Enter 确认','确认同一项能被应用。',async()=>{
        await choose();await key('Enter');await wait(()=>!document.querySelector('[role=listbox]'));
        metrics.confirm=await read(sortActive)&&await read(()=>document.activeElement.innerText.includes('Latency'));
        test('回车后应用延迟排序',metrics.confirm);
        return metrics.confirm?'菜单已切换到延迟排序。':'菜单没有正确切换。';
      });
    }}
};
