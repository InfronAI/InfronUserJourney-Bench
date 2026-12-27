import {personal} from './workspace.mjs';
const owner={account:true};
const tab=(ctx,name)=>ctx.click('loc=role:tab[name="'+name+'"]');
const button=(ctx,name)=>ctx.click('loc=role:button[name="'+name+'"]');
const interval=async ctx=>ctx.read(()=>{
  const b=[...document.querySelectorAll('main button')].find(e=>/\d\d\/\d\d\/\d{4}/.test(e.innerText));
  const s=b?.innerText.match(/(\d\d\/\d\d\/\d{4})[^-]+-\s*(\d\d\/\d\d\/\d{4})/);
  const by=document.querySelector('main [role=tab][aria-selected=true]')?.innerText.trim()||'';
  return {days:s?Math.round((Date.parse(s[2])-Date.parse(s[1]))/86400000):null,by};
});
const cost=async ctx=>{
  await personal(ctx);await ctx.wait(()=>location.pathname.endsWith('/cost-breakdown')&&document.querySelector('main')?.innerText.includes('No spend in this period'));
};
const limits=async ctx=>{
  await personal(ctx);
  await ctx.wait(()=>document.querySelector('main')?.innerText.includes('Team budget is off')&&document.body.innerText.includes('always enforces a hard cap')&&
    document.querySelectorAll('tbody tr').length===1&&document.querySelector('tbody tr').innerText.includes('Journey Bench')&&
    document.querySelector('tbody tr').innerText.includes('Set Budget'));
};
const invoice=async ctx=>{
  await ctx.wait(()=>document.body.innerText.includes('Billing transactions')&&document.body.innerText.includes('No data available'));
  return ctx.read(()=>document.querySelector('main').innerText.includes('You have not generated any payment invoices.'));
};
const zero=async ctx=>ctx.wait(()=>/Available Balance\s*\$\s*0\.00000000/.test(document.querySelector('main')?.innerText)&&!!document.querySelector('main [role=switch][aria-checked=false]'));
export const finance={
  F1:{...owner,entry:'/dashboard/credits',ready:async ctx=>{await personal(ctx);await zero(ctx);},
    start:'打开个人工作区的 Billing',intent:'先区分充值、历史交易与用量计费。',first:'本次只读测试账户的余额。没有进入付款方式或充值流程。',
    async run(ctx){
      await ctx.act('inspect','查看余额和自动充值开关','确认测试之前会不会自动扣款。',async()=>{
        await ctx.point('main [role=switch]');await zero(ctx);
        ctx.test('零余额且自动充值关闭',true);
      },'余额为 $0.00000000，自动充值开关未开启。');
      await ctx.act('click','在 History 看上月交易','核实交易记录与发票是否有分别说明。',async()=>{
        await tab(ctx,'History');await ctx.see('button','Last Month');
        const msg=await invoice(ctx);ctx.test('空状态对准交易而非发票',!msg);
        return msg?'标题为 Billing transactions，下方是 No data available，说明写的是尚未生成付款发票。':'交易列表为空。';
      });
      await ctx.act('click','扩大到 Last 3 Months','确认是否只是上月没有记录。',async()=>{
        await button(ctx,'Last Month');await ctx.see('[role=menuitem]','Last 3 Months');
        await ctx.click('loc=role:menuitem[name="Last 3 Months"]');await ctx.see('button','Last 3 Months');
        const msg=await invoice(ctx);ctx.test('可扩大到三个月',true);
        return msg?'三个月内仍没有列出交易，说明依然指向发票。':'三个月列表为空。';
      });
      await ctx.act('click','到 Cost Breakdown 按型号查看','单独复核近七天的用量成本。',async()=>{
        await ctx.click('a[href="/dashboard/cost-breakdown"]');await cost(ctx);
        await tab(ctx,'By model');await cost(ctx);
        const d=await interval(ctx);ctx.metrics.period=d;
        const zero=await ctx.read(()=>/Usage Cost\s*\$0\.00000000/.test(document.querySelector('main').innerText));
        ctx.test('近七天按型号费用为零',d.days===7&&d.by==='By model'&&zero);
        return '跨度 '+d.days+' 天，当前为 '+d.by+'，显示 No spend in this period。'+(zero?'用量成本为零。':'');
      });
    }},
  F2:{...owner,entry:'/dashboard/budgets',ready:limits,start:'查看 Budgets 中的两层限额',
    intent:'为个人试验用密钥拟定月度 5 美元硬上限，只预览，取消退出。',first:'团队预算处于关闭状态，单把密钥另有 Set Budget。只操作原测试密钥的未保存草稿。',
    async run(ctx){
      const {act,wait,read,point,click,test}=ctx;
      await act('click','打开单把密钥的 Set Budget','保持团队预算不变，确认月度和超额处理方式。',async()=>{
        await limits(ctx);await button(ctx,'Set Budget');await ctx.see('[role=dialog]','Monthly');
        await ctx.see('[role=dialog]','Hard cap — disable key on exceed');
        const clipped=await read(()=>{
          const line=[...document.querySelectorAll('[role=dialog] [role=combobox] span')].find(n=>n.innerText?.includes('disable key on exceed'));
          if(!line)return null;
          const css=getComputedStyle(line);
          return {width:line.clientWidth,contentWidth:line.scrollWidth,height:line.clientHeight,contentHeight:line.scrollHeight,clamp:css.webkitLineClamp,overflow:css.overflowY};
        });
        if(!clipped)throw Error('No hard limit label');
        ctx.metrics.limitField=clipped;
        const ellipsis=clipped.contentWidth>clipped.width+1||clipped.clamp==='1'&&clipped.overflow==='hidden'&&clipped.contentHeight>clipped.height+1;
        ctx.metrics.ellipsis=ellipsis;test('弹窗字段内可完整读出超额规则',!ellipsis);
        return '默认周期为 Monthly。超额规则是停用密钥。'+(ellipsis?'当前字段内显示不完整。':'');
      });
      await act('input','填写 5 美元，选择 80% 提醒','验证能否在一个表单里拟定方案，全程不提交。',async()=>{
        await ctx.type('input[placeholder="$ 0.00"]','5');await ctx.snapshot();
        await ctx.page.click('[role=dialog] [role=combobox] >> nth=2');await ctx.see('span','80% of budget amount');
        await click('span','80% of budget amount');
        await wait(()=>[...document.querySelectorAll('[role=checkbox][aria-checked=true]')].some(n=>n.parentElement.innerText.includes('80%')));
        await ctx.pace(620);await ctx.key('Escape');
        await wait(()=>[...document.querySelectorAll('[role=dialog]')].some(n=>n.innerText.includes('Monthly')&&n.innerText.includes('80%')&&n.innerText.includes('Hard cap')));
        const five=await read(()=>Number(document.querySelector('input[placeholder="$ 0.00"]')?.value.replace(/[^\d.]/g,''))===5);
        if(!five)throw Error('Budget draft amount not confirmed');
        test('月度 5 美元硬上限与 80% 已选择',true);
      },'已选择 Monthly、Hard cap、80%，草稿金额 $5，提醒线折合 $4。');
      await act('click','点击 Cancel','放弃草稿且不保存。',async()=>{
        await ctx.point('[role=dialog] button','Cancel');await button(ctx,'Cancel');
        await wait(()=>!document.querySelector('[role=dialog]'));await limits(ctx);
      },'弹窗关闭，仍可看到原测试密钥与 Set Budget。');
      await act('reload','刷新复核是否留下设置','确认没有开启团队预算，也没有给密钥加限额。',async()=>{
        await ctx.refresh();await limits(ctx);const dash=await read(()=>[...document.querySelector('tbody tr').cells].some(c=>/^(—|–|-)$/.test(c.innerText.trim())));
        test('密钥预算仍为空',dash);
        return '团队预算仍为关闭。'+(dash?'原测试密钥的预算显示横线。':'列表依然提供 Set Budget。');
      });
    }},
  F3:{...owner,entry:'/dashboard',ready:async ctx=>{await personal(ctx);await ctx.see('main','12-month spend');},
    start:'从个人月度仪表盘进入',intent:'核对按供应商分组的消费，然后把近三十天的视图留到下次复用。',first:'仪表盘里有按日期、型号和供应商查看支出的入口。',
    async run(ctx){
      const {act,wait,click,metrics,test}=ctx;
      await act('click','切换到 By provider','确认月度报表是否按供应商分组。',async()=>{
        await tab(ctx,'By provider');await ctx.see('main','No provider spend in this period');test('找到供应商维度',true);
      },'测试账号本期没有供应商支出。');
      await act('click','回到 By day 查找完整成本明细','检查是否能从供应商视图进入下一级。',async()=>{
        await tab(ctx,'By day');await ctx.see('main','12-month spend');
        await ctx.point('main button','View full Cost Breakdown');
      },'在 12-month spend 区域找到了完整明细按钮。');
      await act('click','打开 View full Cost Breakdown','核对明细页默认的时间及分组。',async()=>{
        await button(ctx,'View full Cost Breakdown');await cost(ctx);const d=await interval(ctx);
        metrics.initial=d;return '默认跨度 '+d.days+' 天，分组为 '+d.by+'。';
      });
      await act('click','选近 30 天，再按供应商分组','先在日期浮层确认范围，接着选 By provider。',async()=>{
        const label=await ctx.read(()=>[...document.querySelectorAll('main button')].find(b=>/\d\d\/\d\d\/\d{4}/.test(b.innerText)).innerText.replace(/\s+/g,' ').trim());
        if(!/^[\d:/ -]+$/.test(label))throw Error('Invalid range');
        await button(ctx,label);await ctx.see('[role=dialog]','Last 30 days');await button(ctx,'Last 30 days');
        await ctx.see('[role=dialog]','Last 7 days');await click('[role=dialog] button','Save');
        await wait(()=>!document.querySelector('[role=dialog]'));await cost(ctx);
        await tab(ctx,'By provider');await cost(ctx);
        const d=await interval(ctx);metrics.selected=d;test('明细为近 30 天和供应商',d.days===30&&d.by==='By provider');
        return '当前跨度 '+d.days+' 天，分组为 '+d.by+'。';
      });
      await act('reload','重新载入同一地址','验证日期与分组能否交给同事复用。',async()=>{
        await ctx.refresh();await cost(ctx);const d=await interval(ctx);metrics.after=d;
        const kept=d.days===30&&d.by==='By provider';test('重开后保留两个条件',kept);
        return '重开后跨度为 '+d.days+' 天，分组为 '+d.by+'。'+(kept?'可以复用。':'原来的对账条件没有完整保留。');
      });
    }}
};
