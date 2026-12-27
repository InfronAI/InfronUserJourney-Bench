const input='input[placeholder="Search Providers..."]';
const listing=()=>!!document.querySelector('input[placeholder="Search Providers..."]')&&/\d+ Providers/i.test(document.body.innerText)&&document.body.innerText.includes('Amazon Bedrock');
const directory={entry:'/providers',ready:async({wait})=>wait(listing)};
async function query(ctx,q,clear){
  const {act,type,read,page,snapshot,wait,test,metrics}=ctx;
  await act('input','搜索 '+q,q==='Bedrock'?'按产品名称查找目标服务。':'使用同事提到的云平台简称。',async()=>{
    if(clear){await snapshot();await page.fill(input,'');}
    await type(input,q);
    await wait(q=>{
      const input=document.querySelector('input[placeholder="Search Providers..."]');
      return input?.value===q&&(/No providers found/i.test(document.body.innerText)||
            [...document.querySelectorAll('button')].some(b=>b.innerText.startsWith('Amazon Bedrock'))||/\b1 Providers/.test(document.body.innerText));
    },q);
    await ctx.pace(450);
    const data=await read(()=>({count:Number(document.body.innerText.match(/\b(\d+) Providers/i)?.[1]??-1),bedrock:[...document.querySelectorAll('button')].some(b=>b.innerText.trim().startsWith('Amazon Bedrock')),key:document.body.innerText.includes('BYOK')}));
    metrics[q]=data;test(q+' 能找到 Amazon Bedrock',data.bedrock);
    return (data.count>=0?'目录显示 '+data.count+' 家。':'')+(data.bedrock?'找到 Amazon Bedrock。'+(data.key?'页面标注了 BYOK。':''):'本次结果里没找到目标供应商。');
  });
}
async function openCloud(ctx){
  const {act,click,wait,read,test,metrics}=ctx;
  await act('click','打开 Amazon Bedrock','确认进入该供应商的模型目录。',async()=>{
    await click('button:has-text("Amazon Bedrock")');
    await wait(()=>location.pathname==='/provider/amazon-bedrock'&&!!document.querySelector('article h3'));
    const count=await read(()=>document.body.innerText.match(/(\d+) Models\b/i)?.[1]||'');
    metrics.models=count;test('进入目标供应商的模型目录',true);
    return '地址切换到 Amazon Bedrock 专页，'+(count?'列出 '+count+' 个模型。':'可以继续选择具体模型。');
  });
}
async function bedrock(ctx){
  const {act,click,wait,read,test,point,metrics}=ctx;
  await act('click','展开 Bedrock 渠道','按实际模型端点确认自带密钥支持。',async()=>{
    await point('table tbody tr');
    await click('table tbody tr:has-text("Amazon Bedrock")');
    await wait(()=>document.querySelector('[role=dialog]')?.innerText.includes('global.anthropic.claude'));
    const ok=await read(()=>/BYOK\s+Supported/i.test(document.querySelector('[role=dialog]').innerText));
    metrics.byok=ok;test('当前端点显示支持 BYOK',ok);
    return '详情列出了端点版本。'+(ok?'BYOK 明确标记为 Supported。':'未读到明确的 BYOK 支持标记。');
  });
}
export const providers={
  A1:{...directory,start:'打开供应商目录',intent:'我先选云，再确认客户项目使用的 Sonnet 型号和报价。',first:'目录以云供应商为入口，可以直接搜索名称。',
    async run(ctx){
      await query(ctx,'Bedrock',false);await openCloud(ctx);
      const name='Anthropic: Claude Sonnet 4.6';
      const {act,point,read,wait,click,test,metrics}=ctx;
      await act('scroll','查找 Claude Sonnet 4.6','先核对卡片声称有几家供应商。',async()=>{
        await point('article h3',name);
        const count=await read(()=>document.querySelector('article[aria-label="Anthropic: Claude Sonnet 4.6"]')?.innerText.match(/Available on\s+(\d+)\s+providers?/i)?.[1]||'');
        metrics.card=Number(count);
        return count?'该型号卡片显示 '+count+' 家供应商。':'找到项目需要的 Sonnet 4.6 型号。';
      });
      await act('click','打开型号查看 Standard 价格','对照输入与输出的实际单位。',async()=>{
        await ctx.snapshot();await ctx.page.hover('article[aria-label="'+name+'"]');
        const view='button[aria-label="View It '+name+'"]';
        await wait(s=>getComputedStyle(document.querySelector(s)).pointerEvents!=='none',view);
        await ctx.snapshot();await ctx.page.click(view);
        await wait(()=>location.pathname.endsWith('claude-sonnet-4.6')&&document.querySelector('table tbody tr'));
        const price=await read(()=>{const r=[...document.querySelectorAll('table tbody tr')].find(e=>e.cells[0]?.innerText.includes('Amazon Bedrock'));return [1,2].map(i=>r?.cells[i].innerText.match(/\$[\d.]+/)?.[0]||'');});
        metrics.prices=price;test('读取 Bedrock 输入和输出单价',price.every(Boolean));
        return price.every(Boolean)?'对应渠道的每百万输入和输出分别为 '+price.join('、')+'。':'报价不完整，继续核对表格。';
      });
      await act('scroll','核对可选渠道数量','对比目录卡片与详情表。',async()=>{
        await point('table');
        const n=await read(()=>[...document.querySelectorAll('table tbody tr')].filter(t=>t.cells.length>=3).length);
        metrics.rows=n;test('卡片与表格渠道数一致',metrics.card===n);
        return '详情表有 '+n+' 条渠道记录。'+(metrics.card===n?'与卡片一致。':'与卡片给出的数字不同。');
      });
      await bedrock(ctx);
    }},
  A3:{entry:'/models/anthropic/claude-sonnet-4.6',ready:async({see})=>see('table','Amazon Bedrock'),
    start:'比较指定渠道与通用示例',intent:'我只想调用 Bedrock，不允许意外回退到其他服务。',first:'同一个模型存在不止一条服务渠道，先查目标渠道的参数。',
    async run(ctx){
      await bedrock(ctx);
      const {act,click,wait,read,test,metrics,point}=ctx;
      await act('click','点 How to use','核实路由顺序与是否允许回退。',async()=>{
        await click('loc=role:tab[name="How to use"]');await wait(()=>document.querySelector('[role=dialog]')?.innerText.includes('chat/completions'));
        const a=await read(()=>{const s=document.querySelector('[role=dialog]').innerText;return {host:s.match(/https:\/\/([a-z0-9.-]+)\/v1\/chat\/completions/i)?.[1]||'',order:/"order"\s*:\s*\[\s*"amazon-bedrock"\s*\]/.test(s),fallback:/"allow_fallbacks"\s*:\s*false/.test(s)};});
        metrics.sample=a;test('仅选 Bedrock 且禁用回退',a.order&&a.fallback);
        return a.order&&a.fallback?'示例把 order 限定为 amazon-bedrock，并关闭回退。':'未核对出完整的渠道限制。';
      });
      await act('click','关闭抽屉并查 API Reference','比较通用端点和指定渠道的地址。',async()=>{
        await click('[aria-label="Close drawer"]');await wait(()=>!document.querySelector('[role=dialog]'));
        await click('a[href$="/api-reference"]');await wait(()=>[...document.querySelectorAll('td code')].some(n=>n.innerText.includes('chat/completions')));
        const host=await read(()=>{const node=[...document.querySelectorAll('td code')].find(n=>n.innerText.includes('chat/completions'));node.scrollIntoView({block:'center',behavior:'smooth'});return node.innerText.match(/https:\/\/([a-z0-9.-]+)\/v1\/chat\/completions/i)?.[1]||'';});
        metrics.host=host;test('文档与渠道示例地址一致',!!host&&host===metrics.sample.host);
        return host===metrics.sample.host&&host?'两处都是 '+host+'/v1/chat/completions。':'未能确认两处端点一致。';
      });
      await act('click','回到 Quick Start，选择 cURL','检查通用示例有没有限定渠道。',async()=>{
        await click('loc=role:button[name="Quick Start"]');await wait(()=>location.pathname.endsWith('/quick-start')&&!!document.querySelector('pre')?.innerText);
        await point('pre');await click('loc=role:tab[name="cURL"]');await wait(()=>document.querySelector('pre')?.innerText.includes('/chat/completions'));
        const generic=await read(()=>{const s=document.querySelector('pre').innerText;return {host:s.match(/https:\/\/([a-z0-9.-]+)\/v1\/chat\/completions/i)?.[1]||'',hasOrder:s.includes('"order"'),standard:/service_tier.{0,10}standard/.test(s)};});
        metrics.generic=generic;test('三个示例指向同一主机',generic.host===metrics.host&&metrics.host===metrics.sample.host&&!!metrics.host);
        return generic.hasOrder?'通用示例中找到 order 字段，还需核对限制。':'通用 cURL 没有 order 参数，不能据此保证只走 Bedrock。';
      });
    }},
  A4:{...directory,start:'按同事提供的简称搜索',intent:'同事写了 AWS，我要找的是 Bedrock。',first:'先用交接记录里的写法，再尝试其他关键词。',
    async run(ctx){
      await query(ctx,'AWS',false);await query(ctx,'AWS Bedrock',true);await query(ctx,'Bedrock',true);await openCloud(ctx);
      await ctx.act('back','用浏览器后退','继续比较，检查刚才的搜索还在不在。',async()=>{
        await ctx.snapshot();await ctx.read(()=>history.back());await ctx.wait(listing);
        const b=await ctx.read(()=>({kept:document.querySelector('input[placeholder="Search Providers..."]').value==='Bedrock',count:Number(document.body.innerText.match(/\b(\d+) Providers/i)?.[1]??-1)}));
        ctx.metrics.returned=b;ctx.test('返回后保留有效的搜索',b.kept&&b.count===ctx.metrics.Bedrock.count);
        return b.kept?'回到列表后仍显示 Bedrock。':'回到完整目录，共 '+b.count+' 家。原来的关键词没有保留。';
      });
    }}
};
