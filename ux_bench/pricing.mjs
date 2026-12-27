const glm='/models/z-ai/glm-5.2',sonnet='/models/anthropic/claude-sonnet-4.6';
const tier='button[aria-label="Select Flex tier"]';
const ready=async({see})=>{await see(tier);await see('pre','service_tier');await see('table tbody tr');};
const selectFlex=async ctx=>ctx.act('click','切换到 Flex','离线任务能容忍更长的等待，核对替代档位。',async()=>{
  await ctx.click(tier);await ctx.wait(()=>/service_tier.{0,16}flex/i.test(document.querySelector('pre')?.innerText));
  ctx.test('示例的档位变为 Flex',true);
},'页面中的服务档位参数变为 Flex。');
const details=()=>{const pre=document.querySelector('pre'),s=pre?.innerText||'',b=pre?.getBoundingClientRect();
  return {inView:!!b&&b.top<innerHeight-15&&b.bottom>90,flex:/service_tier.{0,16}flex/i.test(s),
    ts:s.includes('baseURL:'),base:s.includes('z-ai/glm-5.2'),url:s.match(/https:\/\/[a-z0-9.-]+\/v1/i)?.[0]||''};};
const quick=async ctx=>ctx.act('click','点击 Quick Start','在代码区域核对调用参数。',async()=>{
  await ctx.click('button','Quick Start');
  await ctx.wait(()=>location.pathname.endsWith('/quick-start')&&!!document.querySelector('pre')?.innerText);
  await ctx.wait(()=>document.querySelector('pre').getBoundingClientRect().top<innerHeight,undefined,3600).catch(()=>{});
  await ctx.point('pre');
  const info=await ctx.read(details);
  ctx.metrics.example=info;
  return '定位到 '+(info.ts?'TypeScript':'默认语言')+' 示例，当前档位是 '+(info.flex?'Flex':'Standard')+'。';
});
const typescript=async ctx=>ctx.act('click','切换到 TypeScript','核对示例是否保留型号、接口地址与档位。',async()=>{
  await ctx.click('[role=tab]','TypeScript');
  await ctx.wait(()=>document.querySelector('pre')?.innerText.includes('baseURL:'));
  const info=await ctx.read(details);
  ctx.metrics.typescript=info;
  const match=info.base&&info.flex&&info.url===ctx.metrics.example?.url&&!!info.url;
  ctx.test('两种语言的型号、档位和基地址一致',match);
  return match?'TypeScript 里仍是 z-ai/glm-5.2 和 Flex，基地址与前面一致。':'切换语言后，无法确认所有参数都保持一致。';
});
const readPrice=()=>[...document.querySelectorAll('table tbody tr')].slice(0,2).map(r=>{
  const get=i=>{
    const cell=r.cells[i].cloneNode(true);
    cell.querySelectorAll('s,del,.line-through,[style*="line-through"]').forEach(n=>n.remove());
    const a=[...cell.textContent.matchAll(/\$\s*(\d+(?:\.\d+)?)/g)];
    return a.length===1?Number(a[0][1]):null;
  };
  return {input:get(1),output:get(2)};
});
function policy(provider){
  return async ctx=>{
    const {act,click,wait,read,point,test,metrics}=ctx;
    await act('click','打开 '+provider+' 详情','核对具体渠道，避免把模型属性当成渠道承诺。',async()=>{
      await click('table tbody tr:has-text("'+provider+'")');
      await wait(p=>document.querySelector('[role=dialog]')?.innerText.includes(p)&&document.querySelector('[role=dialog]')?.innerText.includes('Data Policy'),provider);
      const info=await read(()=>{
        const s=document.querySelector('[role=dialog]').innerText;
        return {region:s.match(/Region\s+([A-Z]{2,5})\b/)?.[1]||'',output:!!s.match(/Max Output|Output Limit|Output Tokens/i)};
      });
      metrics[provider]=info;
      return '渠道详情已展开。'+(info.region?'地区字段显示 '+info.region+'。':'继续核对数据政策。');
    });
    await act('inspect','滚动到 Data Policy','分开读训练用途与留存政策。',async()=>{
      await point('[role=dialog] :is(h1,h2,h3,h4,h5,p,div,span)','Data Policy');
      await wait(()=>/Used For Training\s+(No|Yes)/.test(document.querySelector('[role=dialog]').innerText),undefined,4500).catch(()=>{});
      const p=await read(()=>{const s=document.querySelector('[role=dialog]').innerText;return {
        training:s.match(/Used For Training\s+(Yes|No)/)?.[1]||'',
        retention:s.match(/Data Retention\s+(Unknown retention|Zero data retention|Zero retention|[0-9]+ days|No retention|[A-Za-z ]{1,25})/i)?.[1]?.trim()||''};});
      Object.assign(metrics[provider],p);
      test(provider+' 可辨认训练与留存字段',!!p.training&&!!p.retention);
      return '训练用途为 '+(p.training||'未说明')+'，留存方式为 '+(p.retention||'未读到明确说明')+'。';
    });
    await act('click','关闭渠道详情','回到同一张表继续比较。',async()=>{
      await click('[aria-label="Close drawer"]');await wait(()=>!document.querySelector('[role=dialog]'));
    },'详情已关闭，重新看到渠道列表。');
  };
}
export const pricing={
 D2:{entry:glm,ready,start:'从同事分享的详情页进入',intent:'准备 Python 和 TypeScript 两套离线任务示例。',first:'详情页提供 Standard 和 Flex 两种服务档位。',
    async run(ctx){await selectFlex(ctx);await quick(ctx);await typescript(ctx);}},
 D3:{entry:glm,ready,start:'恢复上次准备的配置',intent:'我想把链接发给同事，看看对方能否看到同一份代码。',first:'先设好基础版、Flex、TypeScript，再用相同链接刷新。',
    async run(ctx){
      await selectFlex(ctx);await quick(ctx);await typescript(ctx);
      await ctx.act('reload','刷新同一个示例链接','检查档位、语言和阅读位置能否保留。',async()=>{
        await ctx.page.reload();await ready(ctx);await ctx.pace(750);
        const info=await ctx.read(details);ctx.metrics.reopened=info;
        ctx.test('重开后仍保留 Flex',info.flex);ctx.test('重开后保留 TypeScript',info.ts);ctx.test('重新打开仍能直接看到示例',info.inView);
        return (info.inView?'仍能看到代码。':'首屏没有定位到代码。')+'当前为 '+(info.flex?'Flex':'Standard')+' 和 '+(info.ts?'TypeScript':'默认语言')+'。';
      });
      if(!ctx.metrics.reopened.flex)await selectFlex(ctx);
      await quick(ctx);if(!ctx.metrics.example.ts)await typescript(ctx);
    }},
 B1:{entry:'/models/discounted',ready:async({see})=>{await see('input[placeholder="Search model..."]');await see('h3');},
    start:'从折扣专题开始',intent:'我想对比基础版和 Fast 的折后报价。',first:'专题页提供了独立的型号搜索框。',
    async run(ctx){
      const sel='input[placeholder="Search model..."]';
      for(const q of ['glm-5.2','glm 5.2'])await ctx.act('input',q==='glm-5.2'?'输入模型 ID glm-5.2':'把连字符换成空格','测试同一型号的两种常见写法。',async()=>{
        if(q.includes(' ')){await ctx.snapshot();await ctx.page.fill(sel,'');}
        await ctx.type(sel,q);
        await ctx.wait(()=>/No discounted models found/.test(document.body.innerText)||document.querySelectorAll('h3').length<=2);
        await ctx.pace(740);
        const n=await ctx.read(()=>[...document.querySelectorAll('h3')].filter(e=>/^Z\.AI: GLM 5\.2(?: Fast)?$/i.test(e.innerText.trim())).length);
        ctx.metrics[q]=n;ctx.test('输入 '+q+' 找到两个版本',n===2);
        return n?'这次找到 '+n+' 个匹配型号。':'页面显示没有匹配结果。换一种写法再试。';
      });
      await ctx.act('click','切换到 Table 视图','逐行比较输入与输出价格。',async()=>{
        await ctx.click('button','Table');await ctx.see('table','GLM 5.2');
        const n=await ctx.read(()=>[...document.querySelectorAll('tbody tr')].filter(r=>/GLM 5\.2/i.test(r.innerText)&&r.innerText.includes('$')).length);
        ctx.test('表格同时显示两个型号的报价',n>=2);
        return n>=2?'表格里可以并排核对基础版和 Fast 的折后价。':'表格里没有读到两款的完整价格。';
      });
    }},
 B2:{entry:glm,ready,start:'先看 Standard 报价',intent:'折扣高的渠道一定更便宜吗？',first:'从基础型号的服务档位和渠道列表开始。',
    async run(ctx){
      const {act,wait,point,click,read,test,metrics}=ctx;
      await act('inspect','查看标准档的报价来源','区分档位价格与供应商逐行价格。',async()=>{
        await point('table');metrics.standard=await read(readPrice);
      },'标准档可见各渠道自己的输入和输出价。');
      await selectFlex(ctx);
      for(const [name,field,cn] of [['Output price','output','输出'],['Input price','input','输入']]){
        await act('click','按'+cn+'价格排序','用实际展示的折后单价检查前两行。',async()=>{
          await wait(()=>document.querySelectorAll('table tbody tr').length>=2);
          await click('button[aria-label="Sort providers"]');await wait(()=>!!document.querySelector('[role=listbox]'));
          await click('loc=role:option[name="'+name+'"]');
          await wait(v=>document.querySelector('[aria-label="Sort providers"]')?.innerText.includes(v)&&document.querySelectorAll('table tbody tr').length>=2,name);
          await point('table');
          const rows=await read(readPrice);metrics[field]=rows;
          if(rows.some(r=>r.input===null||r.output===null))throw Error('Price unclear');
          const [a,b]=rows.map(r=>r[field]);
          test(cn+'价格按从低到高排列',a<=b);
          return '前两行每百万'+cn+'价格依次为 $'+a+'、$'+b+'。'+(a<=b?'符合升序。':'首行比第二行更贵。');
        });
      }
    }},
 B3:{entry:glm,ready,start:'比较不同地区的供应商',intent:'采购审批要求核查训练用途和数据留存。',first:'从同一型号的服务档位开始，逐个查看 Flex 渠道。',
    async run(ctx){await selectFlex(ctx);await ctx.see('table','Baidu AI Cloud');for(const p of ['Baidu AI Cloud','Alibaba Cloud Int.(CN)'])await policy(p)(ctx);}},
 A2:{entry:sonnet,ready:async({see})=>{await see('table','Amazon Bedrock');await see('table','Anthropic');},
    start:'核对两条 Claude 路由',intent:'客户问同一型号通过不同渠道接入，数据政策有何差别。',first:'详情页列出多条渠道，逐项对照地区与数据政策。',
    async run(ctx){for(const p of ['Amazon Bedrock','Anthropic'])await policy(p)(ctx);}}
};
