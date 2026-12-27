import {detail,glm,sonnet,focus} from './helpers.mjs';
import {endpointInfo} from './architect.mjs';
import {flex,opened,checkSnippet} from './endpoint.mjs';

const page={entry:sonnet,ready:detail};
const header=()=>document.activeElement===document.querySelector('main table thead th button');
const latency=()=>document.activeElement?.closest('thead')&&document.activeElement?.innerText?.trim()==='Latency';
async function reachTable(ctx){
  await ctx.act('keyboard','按 Tab 到达渠道表头','不使用鼠标，寻找第一个可操作的表头。',async()=>{
    const n=await focus(ctx,header,74,'Tab',128);if(n===null)throw Error('Header not reached');
    ctx.metrics.toHeader=n;ctx.test('能通过 Tab 进入表头',true);return '按 '+n+' 次 Tab 后，焦点停在 Provider。';
  });
}
const sortState=()=>[...document.querySelector('main table').rows[0].cells].map(h=>h.getAttribute('aria-sort')).join('/');
const hasPanel=()=>[...document.querySelectorAll('[role=dialog]')].some(n=>n.getClientRects().length&&n.innerText.includes('Use this endpoint directly'));
export const keys={
 K3:{...page,start:'全键盘核实 Bedrock',intent:'只用键盘打开全球端点，核实是否支持 BYOK。',first:'从 Sonnet 4.6 页首出发，先定位表格。',
    async run(ctx){
      const {act,read,key,wait,metrics,test}=ctx;await reachTable(ctx);
      await act('keyboard','沿表头进入 Amazon Bedrock','在渠道名或详情入口停下。',async()=>{
        const n=await focus(ctx,()=>document.activeElement.getAttribute('aria-label')==='Open Amazon Bedrock details',22);
        metrics.toName=n;test('能聚焦渠道详情按钮',n!==null);
        if(n===null)return '没有在 22 次 Tab 内找到可按的详情按钮。';
        return '再按 '+n+' 次 Tab，焦点停在 Open Amazon Bedrock details 按钮。';
      });
      if(metrics.toName===null)return;
      await act('keyboard','回车打开渠道详情','检查是否进入独立的端点抽屉。',async()=>{
        await key('Enter');await opened(ctx);
        const slug=await read(()=>[...document.querySelectorAll('[role=dialog]')].some(n=>n.getClientRects().length&&n.innerText.includes('amazon-bedrock/global')));
        test('键盘打开 Bedrock global',slug);return slug?'抽屉显示 amazon-bedrock/global。':'打开了渠道抽屉，未看到 global 标识。';
      });
      await act('keyboard','用键盘翻到 Provider info','核实自带密钥是否受支持。',async()=>{
        const visible=()=>[...document.querySelectorAll('[role=dialog] *')].some(n=>{
          const r=n.getBoundingClientRect();return n.innerText?.trim()==='BYOK supported'&&r.top>=0&&r.bottom<innerHeight&&r.height>0;
        });
        let n=0;
        while(n<5&&!await read(visible)){await key('PageDown');await ctx.pace(420);n++;}
        if(!await read(visible)){
          const k=await focus(ctx,visible,19,'Tab',182);metrics.extraTabs=k;
        }
        metrics.visible=await read(visible);metrics.pageDown=n;test('BYOK 状态出现在屏幕内',metrics.visible);
        return metrics.visible?endpointInfo(ctx):'已打开详情，键盘操作后仍没让 BYOK 标记出现在屏幕内。';
      });
    }},
 K4:{...page,start:'纠正一次排序操作',intent:'先移到延迟列但不生效，取消后再确认排序。',first:'渠道表的每列都有独立表头按钮。',
    async run(ctx){
      const {act,read,key,wait,test,metrics}=ctx;await reachTable(ctx);
      await act('keyboard','用方向键寻找延迟列','判断各列是否构成可以用方向键移动的排序选择。',async()=>{
        metrics.initial=await read(sortState);
        for(let n=0;n<4;n++){await key('ArrowRight');await ctx.pace(190);}
        metrics.arrow=!!await read(latency);
        test('方向键能移到延迟列',metrics.arrow);
        return metrics.arrow?'方向键将焦点移到延迟列。':'按 4 次右方向键，没有进入 Latency。改按 Tab。';
      });
      await act('keyboard','定位 Latency 并按 Esc','核实取消后没有改动排序。',async()=>{
        const n=await focus(ctx,latency,12);if(n===null)throw Error('No latency');
        await ctx.pace(380);await key('Escape');const same=(await read(sortState))===metrics.initial;
        metrics.cancel=same&&!!await read(latency);test('Esc 不改变排序，焦点仍在延迟表头',metrics.cancel);
        return metrics.cancel?'没有打开弹层。按 Esc 后排序未变，焦点仍在 Latency。':'按 Esc 后，焦点或排序状态发生了变化。';
      });
      await act('keyboard','回车按延迟排序','确认表头状态和表格位置更新。',async()=>{
        if(!await read(latency))throw Error('Lost latency focus');
        const rows=()=>[...document.querySelector('main table tbody').rows].map(r=>r.cells[0].innerText);
        const before=await read(rows);await key('Enter');
        await wait(old=>[...document.querySelector('main table').rows[0].cells].map(h=>h.getAttribute('aria-sort')).join('/')!==old,metrics.initial,2800).catch(()=>{});
        const same=await read(sortState)===metrics.initial;
        const changed=(await read(rows)).join('|')!==before.join('|');metrics.rowsChanged=changed;
        test('回车提交排序，行顺序更新',!same&&changed);
        return (!same?'表头排序标志已更新。':'没有确认排序标志。')+(changed?'供应商行的顺序也改变了。':'这次未观察到行序改变。');
      });
    }},
 K2:{entry:glm,ready:detail,start:'用键盘锁定 Flex 示例',intent:'不碰鼠标，找到低价端点对应的 TypeScript 参数。',first:'从 GLM 5.2 详情顶部开始。',scope:'全程用键盘，查找带有 Flex 限定的 TypeScript (OpenAI) 示例',
    async run(ctx){
      const {act,read,key,wait,metrics,test}=ctx;
      await act('keyboard','从页首按 Tab 找 Flex 行','按顺序导航，确认能到达低价档位。',async()=>{
        const n=await focus(ctx,()=>document.activeElement.getAttribute('aria-label')==='Open DeepInfra details'&&/\bFlex\b/.test(document.activeElement.closest('tr')?.innerText),136,'Tab',123);
        metrics.toFlex=n;test('键盘可定位 Flex',n!==null);
        return n===null?'136 次 Tab 内没有找到目标端点。':'按 '+n+' 次 Tab 后焦点到达 DeepInfra 的 Flex 行。';
      });
      if(metrics.toFlex===null)return;
      await act('keyboard','回车打开，找直连代码入口','从打开的详情继续导航。',async()=>{
        await key('Enter');await opened(ctx);
        const n=await focus(ctx,()=>document.activeElement?.innerText?.trim()==='Use this endpoint directly',24);
        metrics.toCode=n;test('到达直连代码按钮',n!==null);
        return n===null?'焦点未进入直连按钮。':'详情已打开，另外按 '+n+' 次 Tab 到达 Use this endpoint directly。';
      });
      if(metrics.toCode===null)return;
      await act('keyboard','继续回车，定位 TypeScript','核对焦点能否进入示例的语言栏。',async()=>{
        await key('Enter');await ctx.see('[role=dialog] button','TypeScript (OpenAI)');
        const n=await focus(ctx,()=>document.activeElement?.innerText?.trim()==='TypeScript (OpenAI)',15);
        metrics.toTS=n;test('到达 TypeScript (OpenAI)',n!==null);
        return n===null?'代码示例已打开，未到达语言按钮。':'按了 '+n+' 次 Tab，焦点在 TypeScript (OpenAI)。';
      });
      if(metrics.toTS===null)return;
      await act('keyboard','回车切语言，用键盘核对限定行','确认终点是 TypeScript 中的 Flex 参数。',async()=>{
        await key('Enter');const m=await checkSnippet(ctx,flex,true);metrics.sample=m;
        const visible=()=>[...document.querySelectorAll('[role=dialog] pre span')].some(s=>{
          if(!s.innerText?.includes('deepinfra/fp4/flex')||s.innerText.length>23)return false;
          const r=s.getBoundingClientRect(),b=s.closest('pre').getBoundingClientRect();
          return r.height>0&&r.top>b.top&&r.bottom<b.bottom&&r.bottom<innerHeight;
        });
        if(!await read(visible)){
          const n=await focus(ctx,()=>!!document.activeElement?.closest('pre'),7);
          if(n!==null)for(let i=0;i<6&&!await read(visible);i++){await key('ArrowDown');await ctx.pace(235);}
        }
        const ok=await read(visible);metrics.inView=ok;test('在可见区域核对 Flex 参数',ok);
        return ok?'only 一行显示 deepinfra/fp4/flex，已用键盘找回参数。':'代码已切到 TypeScript，未能把指定端点参数移到可见区域。';
      });
    }}
};
