// Signed-in test workspace only. Never persist request IDs or inputs, and never
// create keys or submit an inference. All selectors refer to the two receipts.
export const logs='/dashboard/logs';
const mini='gpt-4o-mini',nano='gpt-4.1-nano',idField='input[placeholder="ID"]';
const search='input[placeholder="Search model..."]';
const clear='button[aria-label="Clear all"]';
export const both=async ctx=>{
  await ctx.wait(()=>{
    const rows=[...document.querySelectorAll('table tbody tr')];
    return rows.length===2&&rows.every(r=>r.cells.length===17&&r.innerText.includes('Total Tokens:')&&getComputedStyle(r.cells[0]).opacity==='0'&&getComputedStyle(r).opacity==='1')&&
      rows.some(r=>r.innerText.includes('gpt-4o-mini')&&r.innerText.includes('$0.00000700')&&r.innerText.includes('18'))&&
      rows.some(r=>r.innerText.includes('gpt-4.1-nano')&&r.innerText.includes('$0.00000100')&&r.innerText.includes('13'))&&
      /Member/.test(document.body.innerText);
  });
};
const active=async(ctx,name)=>ctx.wait(name=>{
  const rows=[...document.querySelectorAll('tbody tr')];
  return rows.length===1&&rows[0].cells.length===17&&rows[0].innerText.includes('openai/'+name)
    &&rows[0].innerText.includes('Total Tokens: '+(name==='gpt-4o-mini'?'18':'13'))&&getComputedStyle(rows[0]).opacity==='1';
},name);
const open={entry:logs,account:true,ready:both};
const button=n=>'loc=role:button[name="'+n+'"]';
const noDialog=()=>![...document.querySelectorAll('[role=dialog]')].some(n=>n.getClientRects().length);
const observation=async(ctx,name)=>{
  await ctx.click(button('Details'));await ctx.see('[role=dialog]','Retry Count');await ctx.see('[role=dialog]','HTTP Status Code');
  const details=await ctx.read(name=>{
    const d=document.querySelector('[role=dialog]');
    const val=k=>[...d.querySelectorAll('span')].find(e=>e.innerText.trim()===k)?.parentNode.lastElementChild.innerText;
    const clean=k=>/^[0-9.,ms% -]{1,12}$/.test(val(k))?val(k):'未确认';
    return {model:val('Model')==='openai/'+name,provider:d.innerText.includes(name==='gpt-4o-mini'?'OpenAI':'Azure'),retries:clean('Retry Count'),
      latency:clean('Latency'),duration:clean('Duration'),http:clean('HTTP Status Code')};
  },name);
  if(!details.model)throw Error('Receipt mismatch');
  ctx.metrics.performance=details;
  ctx.test('详情核对同一模型和供应商',details.provider);
  ctx.test('详情给出数值 HTTP 状态',/^\d{3}$/.test(details.http));
  return (details.provider?(name===mini?'OpenAI':'Azure')+'。':'')+'Latency '+details.latency+'，Duration '+details.duration+'，重试 '+details.retries+' 次，HTTP 状态为 '+details.http+'。';
};
export async function filter(ctx,name,conflict=false){
  const {act,click,type,wait,read,metrics,test}=ctx;
  const selector='[role="option"][data-value^="openai/'+name+' "]';
  await act('input','在 Filter 搜索 '+name,'在名称相近的选项中找基础型号。',async()=>{
    await click('button[aria-label="Filter"]');await ctx.see(search);await type(search,name);
    await ctx.see(selector);await ctx.pace(450);
    const n=await read(()=>[...document.querySelectorAll('[role=option]')].filter(e=>e.getClientRects().length).length);
    metrics.candidates=n;
    return n+' 个候选中有 openai/'+name+'。';
  });
  await act('click','勾选型号，暂不关闭','核对已选数量和背后的表格是否同步。',async()=>{
    await click(selector);await wait(()=>document.body.innerText.includes('Selected (1)'));await ctx.pace(440);
    const n=await read(()=>[...document.querySelectorAll('tbody tr')].filter(r=>r.cells.length===17).length);
    metrics.beforeClose=n;test('选择后表格立即更新',conflict?n===0:n===1);
    return '弹层显示 Selected (1)，下方仍能数到 '+n+' 条调用记录。';
  });
  await act('keyboard','按 Esc 收起筛选','确认 Esc 是取消选择还是应用条件。',async()=>{
    await ctx.key('Escape');await wait(()=>!document.querySelector('input[placeholder="Search model..."]')?.getClientRects().length);
    if(conflict){
      await ctx.see('body','No logs found');test('冲突后确实没有结果',true);
      return '只提示 No logs found。请求编号与型号冲突，未看到恢复建议。';
    }
    await active(ctx,name);test('Esc 后表格只剩指定型号',true);
    return name===mini?'只剩 mini，18 个 token，费用 $0.00000700。':'只剩 nano，13 个 token，费用 $0.00000100。';
  });
}
const findId=async(ctx,name)=>{
  await ctx.act('input','输入这笔测试请求的编号并回车','从本人的原始日志取已知编号，验证能否精确命中。画面隐藏编号。',async()=>{
    const handle=await ctx.read(name=>{
      const row=[...document.querySelectorAll('table tbody tr')].find(r=>r.innerText.includes('openai/'+name));
      const id=row?.cells[0]?.innerText.trim();
      const field=document.querySelector('input[placeholder="ID"]');
      return getComputedStyle(row.cells[0]).opacity==='0'&&getComputedStyle(field).color.includes('0, 0, 0, 0')&&/^[a-zA-Z0-9_-]{20,64}$/.test(id)?id:null;
    },name);
    if(!handle)throw Error('No safe receipt locator');
    await ctx.point(idField);await ctx.snapshot();
    try{await ctx.page.fill(idField,handle);}catch{throw Error('ID field unavailable');}
    await ctx.key('Enter');await active(ctx,name);
    ctx.test('编号精确定位一笔',true);
    return '只剩 '+name+' 这一条记录。编号只在本次检索过程中使用。';
  });
};
export const decision=async(ctx,name)=>{
  await ctx.act('click','切到 Decision Details','核对策略、最终供应商和决策状态。',async()=>{
    await ctx.click('loc=role:tab[name="Decision Details"]');
    await ctx.wait(()=>[...document.querySelectorAll('[role=dialog]')].some(d=>d.innerText.includes('Final Provider')&&d.innerText.includes('Strategy')),undefined,24000);
    const result=await ctx.read(name=>{
      const txt=document.querySelector('[role=dialog]').innerText;
      return {price:txt.includes('price'),success:txt.includes('Success'),provider:txt.toLowerCase().includes(name==='gpt-4o-mini'?'openai':'azure')};
    },name);ctx.metrics.decision=result;
    ctx.test('给出最终路由与成功状态',result.success&&result.provider);
    return (result.price?'策略为 price。':'')+(result.provider?'最终提供商 '+(name===mini?'OpenAI':'Azure')+'。':'')+(result.success?'状态 Success。':'状态待确认。');
  });
};
export const receipts={
 R1:{...open,start:'核对成员本人两笔日志',intent:'支持工单要从型号追到唯一的 Nano 请求，再解释费用。',first:'起点有 mini 与 nano 两笔，编号、账号和密钥字段已遮挡。',
    async run(ctx){
      await filter(ctx,nano);
      await ctx.act('click','看详情，核对延迟和重试','确认是工单指定的供应商，查看运行时字段。',()=>observation(ctx,nano));
      await ctx.act('scroll','查看用量与成本明细','核对 token 与折扣幅度。',async()=>{
        await ctx.point('[role=dialog] h4','Usage Breakdown');await ctx.pace(680);await ctx.point('[role=dialog] h4','Cost Breakdown');
        const discount=await ctx.read(()=>document.querySelector('[role=dialog]')?.innerText.includes('-50%'));
        ctx.test('能核实半价折扣',discount);
        return discount?'Usage Breakdown 和 Cost Breakdown 分列，Discount_rate 是 -50%。':'这次没有核实折扣幅度。';
      });
    }},
 R2:{...open,start:'继续上一张工单',intent:'先恢复 Nano 筛选，再切到 Mini，检查刷新后能否继续。',first:'从两笔原记录开始。不同任务录像分开保存。',
    async run(ctx){
      await ctx.act('click','恢复上次的 Nano 条件','给切换任务建立起点。',async()=>{
        await ctx.click('button[aria-label="Filter"]');await ctx.see(search);await ctx.type(search,nano);
        const selector='[role="option"][data-value^="openai/gpt-4.1-nano "]';
        await ctx.see(selector);await ctx.click(selector);await ctx.wait(()=>document.body.innerText.includes('Selected (1)'));await ctx.key('Escape');await active(ctx,nano);
      },'筛选只留下原来的 Nano。');
      await ctx.act('click','清除旧的型号条件','恢复两条记录后再换型号。',async()=>{
        await ctx.click(clear);await both(ctx);ctx.test('清除原筛选后恢复两笔',true);
      },'两条原记录均恢复。');
      await filter(ctx,mini);
      await ctx.act('reload','刷新有筛选条件的列表','检查工单上下文是否保留。',async()=>{
        await ctx.refresh();await ctx.see('tbody','Total Tokens');await ctx.pace(580);
        const n=await ctx.read(()=>[...document.querySelectorAll('tbody tr')].filter(r=>r.cells.length===17).length);
        ctx.test('刷新仍只有 mini',n===1);
        return '刷新后列表中有 '+n+' 条。'+(n===2?'工单中的单型号筛选没有保留。':'还需核对具体型号。');
      });
    }},
 R3:{...open,start:'复查价格优先的真实请求',intent:'按已知请求号查找 Mini，向提问者解释最终选路的依据。',first:'仅检索本人已经发生的两笔测试日志。编号全程遮挡。',
    async run(ctx){
      await findId(ctx,mini);
      await ctx.act('click','进入 Log Details','核对运行状态和延迟。',()=>observation(ctx,mini));
      await decision(ctx,mini);
      await ctx.act('click','查看 Full Decision Flow','核实回退、重试和区域选择。',async()=>{
        await ctx.click(button('View Full Decision Flow'));await ctx.see('[role=dialog]','Region Fallback Used');
        const ok=await ctx.read(()=>[...document.querySelectorAll('[role=dialog]')].some(n=>n.innerText.includes('Allow Fallback')&&n.innerText.includes('Selected Region')&&n.innerText.includes('Retry Count')));
        ctx.test('能找到策略相关的元数据',ok);return ok?'流程有回退许可、区域、是否使用区域回退及重试次数。':'仅确认流程入口。';
      });
      await ctx.act('scroll','向下看候选打分','核对实际采用的优先方式和档位。',async()=>{
        await ctx.point('[role=dialog] span','Scoring (Price First)');
        const standard=await ctx.read(()=>[...document.querySelectorAll('[role=dialog]')].some(d=>d.innerText.includes('standard')));
        ctx.test('流程含价格排序与 Standard',standard);
        return standard?'能看到 Scoring (Price First) 和 standard。':'能看到价格打分，档位仍待核对。';
      });
    }},
 R4:{...open,start:'重建一次误筛工单',intent:'保留 Mini 的请求编号，再选错型号，看看怎样找回日志。',first:'这里仅重现查询条件，不更改或删除实际日志。',
    async run(ctx){
      await findId(ctx,mini);await filter(ctx,nano,true);
      await ctx.act('click','按筛选旁的 Clear all','预期所有限制条件同时消失。',async()=>{
        await ctx.click(clear);await ctx.see('tbody','Total Tokens');
        const hasId=await ctx.read(()=>!!document.querySelector('input[placeholder="ID"]')?.value);
        ctx.test('Clear all 同时清掉请求编号',!hasId);ctx.metrics.hasId=hasId;
        if(hasId)await active(ctx,mini);
        return hasId?'型号已清空，但编号仍在。列表只剩 Mini 一条。':'输入条件也已清空。';
      });
      if(ctx.metrics.hasId)await ctx.act('input','另外清空编号并回车','确认另一条记录没有消失。',async()=>{
        await ctx.point(idField);await ctx.snapshot();await ctx.page.fill(idField,'');await ctx.key('Enter');await both(ctx);
        ctx.test('能手动恢复两条记录',true);
      },'Mini 和 Nano 两条记录都重新出现。');
    }}
};
export {mini,nano,findId,observation};
