const ready=async({wait})=>{
  await wait(()=>document.body.innerText.includes('云存储')&&document.body.innerText.includes('429')&&document.body.innerText.includes('guest')&&document.body.innerText.includes('synced'));
};
const prism={entry:'/playground',prism:true,ready};
const history=async ctx=>{
  await ctx.act('click','打开 History','按内容核对原来的中文问题。',async()=>{
    await ctx.click('loc=role:button[name="History 1"]');await ctx.see('.alternate-view','云存储');
    const failed=await ctx.read(()=>document.querySelector('.alternate-view')?.innerText.includes('Failed'));
    ctx.test('保存了失败会话',failed);
    return failed?'历史里有这条云存储提问，状态是 Failed。':'找到了原提问，未读到失败标记。';
  });
  await ctx.act('click','点 View 恢复原会话','不重复提交，直接看上次的结果。',async()=>{
    await ctx.click('loc=role:button[name="View →"]');await ctx.wait(()=>document.body.innerText.includes('云存储')&&document.body.innerText.includes('Gateway returned HTTP 429'));
    ctx.test('恢复原问题及 HTTP 429 状态',true);
  },'原问题和网关的 HTTP 429 提示都已恢复。');
};
const modelResult=async ctx=>{
  await ctx.act('click','展开 Model execution result','把路由完成与得到回答分开核对。',async()=>{
    if(!await ctx.read(()=>document.body.innerText.includes('Attempt 1 · HTTP 429')))await ctx.click('button:has-text("Model execution result")');
    await ctx.wait(()=>document.body.innerText.includes('Attempt 1 · HTTP 429'));
    const info=await ctx.read(()=>({failed:document.body.innerText.includes('Attempt 1 · HTTP 429'),empty:document.body.innerText.includes('0 output fragments'),
      missing:document.body.innerText.includes('Not reported by gateway'),reported:document.body.innerText.includes('Gateway request ID')}));
    ctx.metrics.execution=info;ctx.test('能看到本次请求的失败码',info.failed);
    return info.empty?'第 1 次尝试返回 HTTP 429，输出片段为零。':'记录给出了 HTTP 429，没有据此判断具体限流原因。';
  });
};
export const prismTasks={
 P2:{...prism,start:'准备一次低成本演示',intent:'把界面调成中文，确认同事能看到低成本设置和比较入口。',first:'从默认均衡策略开始。只改试验台偏好，不运行对比。',
    async run(ctx){
      const {act,read,page,snapshot,click,wait,type,refresh,metrics,test}=ctx;
      if(!await read(()=>document.body.innerText.includes('Default settings')&&document.querySelector('select[aria-label="Language"]')?.value==='en'))throw Error('Nondefault state');
      const byName=n=>click('loc=role:button[name="'+n+'"]');
      await act('select','切到中文，选择低成本','核查预算提示是预估还是硬限额。',async()=>{
        await snapshot();await page.selectOption('select[aria-label=Language]',{value:'zh-CN'});
        await wait(()=>document.body.innerText.includes('低成本'));await byName('低成本');
        await wait(()=>document.body.innerText.includes('价格优先策略'));
        const budget=await read(()=>document.body.innerText.includes('预算按目录价格估算'));
        test('有预算试算说明',budget);
        return budget?'当前为价格优先，预算是目录价格估算。':'低成本已选中，没有核实预算性质。';
      });
      await act('input','进入模型目录查找 qwen','找到可以演示的免费型号。',async()=>{
        await byName('模型目录');await wait(()=>!!document.querySelector('input[placeholder="搜索模型名称或 ID"]'));
        await type('input[placeholder="搜索模型名称或 ID"]','qwen');
        const got=await read(()=>document.body.innerText.toLowerCase().includes('qwen/qwen3.8-27b:free'));
        test('存在 Qwen 免费型号',got);return got?'结果中有 Qwen3.8 27B 免费版。':'未核实指定型号。';
      });
      await act('click','查看实验室入口','确认对比需要的输入与可选模型数量。',async()=>{
        await byName('实验室');await wait(()=>document.body.innerText.includes('开始对比'));
        const ok=await read(()=>document.body.innerText.includes('独立输入')&&document.body.innerText.includes('选择 2–4 个模型'));
        test('比较入口解释输入与数量',ok);
        return ok?'实验使用独立输入，可选 2–4 个模型。未点击开始对比。':'已找到对比入口，未启动实验。';
      });
      await act('reload','回到对话并刷新','核实语言和路由设置是否一起保留。',async()=>{
        await byName('对话');await wait(()=>document.body.innerText.includes('价格优先策略'));await ctx.pace(780);
        await refresh();await wait(()=>document.body.innerText.includes('429')&&/custom settings|自定义设置/.test(document.body.innerText));
        const info=await read(()=>({chinese:!!document.querySelector('select[aria-label="语言"]'),low:/price-first routing|价格优先策略/.test(document.body.innerText)}));
        Object.assign(metrics,info);test('刷新保留中文',info.chinese);test('刷新保留低成本路由',info.low);
        return (info.chinese?'中文被保留。':'语言恢复成英语。')+(info.low?'低成本路由仍在。':'未能确认路由偏好。');
      });
      await act('click','恢复演示前的默认状态','避免影响下一次测试。',async()=>{
        if(metrics.chinese){await snapshot();await page.selectOption('select[aria-label="语言"]',{value:'en'});}
        await byName('Reset');await wait(()=>document.body.innerText.includes('Default settings'));
        test('恢复默认路由',true);
      },'默认设置已恢复，全程没有发出新问题。');
    }},
 N2:{...prism,start:'复查之前发送的第一问',intent:'为什么路由显示完成，我却没有收到答案？',first:'当前试验台保留着那次用免费型号询问云存储的对话。',scope:'只复核已有失败记录，未重新发送',
    async run(ctx){
      await ctx.act('click','点 View routing','看当时选择了哪个型号。',async()=>{
        await ctx.click('loc=role:button[name="View routing"]');await ctx.see('button[aria-label^="Step 3 of 4"]');
        const info=await ctx.read(()=>({free:document.body.innerText.includes('Qwen: Qwen3.8 27B (Free)'),completed:document.querySelectorAll('button[aria-label^="Step "][aria-label*="Completed"]').length}));
        ctx.metrics.routing=info;ctx.test('能识别所选免费型号',info.free);
        return '显示 '+info.completed+' 个已完成的路由步骤。'+(info.free?'选中的是 Qwen 3.8 27B 免费版。':'没确认具体型号。');
      });
      await ctx.act('click','展开第四步 Route provider','核实渠道选择结束后，网关实际返回了什么。',async()=>{
        await ctx.click('button[aria-label^="Step 4 of 4"]');
        const failed=await ctx.read(()=>document.body.innerText.includes('HTTP 429'));
        ctx.test('这次获得了模型回答',!failed);
        return failed?'路由步骤显示完成，原会话却仍显示 HTTP 429。':'未确认原来的错误提示。';
      });
      await modelResult(ctx);
    }},
 N3:{...prism,start:'从历史记录找回失败对话',intent:'我不想重复发送，先核对这条失败有没有留下能追查的凭据。',first:'试验台内仍显示上次的提问与失败提示。',scope:'复核历史与网关凭据，不重发请求',
    async run(ctx){
      await history(ctx);
      await ctx.act('reload','刷新后重看会话','检查失败状态是否仍可恢复。',async()=>{
        await ctx.refresh();await ready(ctx);
        ctx.test('刷新后仍能找到失败问题',true);
      },'中文提问和 429 仍在，当前为 guest 工作区。');
      await modelResult(ctx);
      await ctx.act('inspect','核对 Gateway request ID','确认是否能将失败关联到单笔费用。',async()=>{
        const missing=await ctx.read(()=>{
          const t=document.body.innerText;
          const i=t.indexOf('Gateway request ID');
          const el=[...document.querySelectorAll('dt,span,div,th')].find(e=>e.innerText.trim()==='Gateway request ID'&&e.getClientRects().length);
          el?.scrollIntoView({block:'center',behavior:'smooth'});
          return i>=0&&/Not reported|not returned|missing|unavailable|—/i.test(t.slice(i,i+78));
        });
        ctx.metrics.noReceipt=missing;ctx.test('找到单笔结算凭据',false);
        return missing?'网关未提供可用于核对的请求编号，单笔结算未知。':'仅凭这个视图无法确认本次请求的单笔结算。';
      });
    }},
 T6:{...prism,start:'团队成员回到试验台',intent:'之前在团队调用成功的付费型号，在这里也能用吗？',first:'仍显示 guest 身份。先检查目录范围，不发出模型请求。',
    async run(ctx){
      const {act,read,wait,click,test,type,metrics}=ctx;
      await act('click','展开工作区身份菜单','确认能否辨认本次使用的团队。',async()=>{
        await click('summary[aria-label="Workspace"]');await wait(()=>document.body.innerText.includes('Sign out'));
        const guest=await read(()=>document.querySelector('summary[aria-label="Workspace"]').innerText.includes('guest'));
        test('显示工作区成员身份',!guest);
        return guest?'菜单仍标为 guest，也提供 Sign out。不能仅凭它确定团队身份。':'工作区不再显示 guest。';
      });
      await act('click','打开 Model catalog','检查当前可选模型范围。',async()=>{
        await click('summary[aria-label="Workspace"]');await click('loc=role:button[name="Model catalog"]');await wait(()=>/free LLMs/i.test(document.body.innerText));
        const n=await read(()=>document.body.innerText.match(/(\d+) free LLMs/i)?.[1]||'');
        metrics.free=n;
        return '当前目录显示 '+n+' 个免费模型。';
      });
      await act('click','查看 Catalog filtering','判断付费型号为什么可能不在列表里。',async()=>{
        await click('summary:has-text("Catalog filtering")');
        const ok=await read(()=>document.body.innerText.includes('Input and output prices must be zero'));
        test('目录解释为什么只提供免费型号',ok);
        return ok?'目录明确要求输入价和输出价都为零。':'没有找到明确的筛选规则。';
      });
      await act('input','搜索 gpt-4.1-nano','核对之前在团队使用过的型号。',async()=>{
        await type('input[placeholder="Search by model name or ID"]','gpt-4.1-nano');
        await ctx.pace(490);
        const found=await read(()=>[...document.querySelectorAll('.alternate-view tbody tr')].some(n=>/gpt-4\.1-nano/i.test(n.innerText)));
        test('找到团队调用过的付费型号',found);
        return found?'结果表中找到了该型号。':'检索后结果表没有对应型号，未发起请求。';
      });
    }}
};
