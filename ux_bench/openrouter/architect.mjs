import {sonnet,detail,pick,code} from './helpers.mjs';
import {show,policy,direct,scrollCode,opened} from './endpoint.mjs';
export const aws={name:'Amazon Bedrock',slug:'amazon-bedrock/global',id:'anthropic/claude-sonnet-4.6'};
const anth={name:'Anthropic',slug:'anthropic',id:aws.id};
const directory={entry:'/providers',ready:async({see})=>{await see('input[placeholder="Search providers..."]');await see('a[href="/provider/amazon-bedrock"]');}};
const view={entry:sonnet,ready:detail};
const search='input[placeholder="Search providers..."]',target='a[href="/provider/amazon-bedrock"]';
const readPresence=async(ctx,term)=>{
  if(await ctx.read(s=>!!document.querySelector(s)?.value,search)){
    await ctx.click(search);await ctx.key('ControlOrMeta+A');
    for(const c of term){await ctx.page.keyboard.type(c);await ctx.pace(112);}
  }else await ctx.type(search,term);
  await ctx.wait(q=>new URLSearchParams(location.search).get('q')===q,term);
  await ctx.pace(500);
  const result=await ctx.read(()=>{
    const a=document.querySelector('a[href="/provider/amazon-bedrock"]'),r=a?.closest('tr');
    const names=[...document.querySelectorAll('main table tbody a[href^="/provider/"]')];
    const byok=[...document.querySelectorAll('main table thead th')].findIndex(n=>n.innerText.trim()==='BYOK');
    return {count:names.length,found:!!r,byok:r?.cells[byok]?.innerText==='Yes',other:names.some(n=>/Claude Platform on AWS/.test(n.innerText))};
  });
  ctx.metrics[term]=result;return result;
};
const byName=ctx=>ctx.act('input','按 Bedrock 搜索','从目录确认提供商与 BYOK 状态。',async()=>{
  const info=await readPresence(ctx,'Bedrock');
  if(!info.found)throw Error('No Bedrock provider');
  ctx.test('能找到 Bedrock',true);ctx.test('目录标明支持 BYOK',info.byok);
  return '找到 '+info.count+' 家匹配项，含 Amazon Bedrock。'+(info.byok?'BYOK 列为 Yes。':'未确认 BYOK。');
});
const visit=ctx=>ctx.act('click','点 Amazon Bedrock','在厂商专页确认可用型号。',async()=>{
  await ctx.click(target);await ctx.wait(()=>location.pathname==='/provider/amazon-bedrock'&&document.querySelector('main')?.innerText.includes('Browse models'));
  const count=await ctx.read(()=>document.querySelector('main').innerText.match(/(\d+) models/i)?.[1]||'');
  ctx.metrics.count=count;return count?'专页列出 '+count+' 个模型。':'已到 Bedrock 的型号目录。';
});
const close=async ctx=>{await ctx.key('Escape');await ctx.wait(()=>![...document.querySelectorAll('[role=dialog]')].some(n=>n.getClientRects().length&&n.innerText.includes('Use this endpoint directly')));};
export const endpointInfo=async(ctx,ep=aws)=>{
  const info=await ctx.read(slug=>{
    const d=[...document.querySelectorAll('[role=dialog]')].find(e=>e.getClientRects().length&&e.innerText.toLowerCase().includes(slug));
    return {support:!!d?.innerText.includes('BYOK supported'),slug:!!d};
  },ep.slug);
  ctx.metrics.byok=info;ctx.test('详情确认端点及 BYOK',info.support&&info.slug);
  return (info.slug?'端点是 '+ep.slug+'。':'没有读到端点。')+(info.support?'Provider info 写明 BYOK supported。':'没有核实 BYOK。');
};
export const architect={
 A4:{...directory,start:'从交接记录里的 AWS 找供应商',intent:'同事写的是 AWS Bedrock，我还要确认能不能带自己的密钥。',first:'从服务商目录的 Search providers 开始。',
    async run(ctx){
      for(const term of ['AWS Bedrock','AWS']){
        await ctx.act('input','搜索 '+term,'确认熟悉的别名能否定位目标。',async()=>{
          const info=await readPresence(ctx,term);
          ctx.test(term+' 能找到 Amazon Bedrock',info.found);
          return info.found?'候选中有目标。':info.other?'找到 Claude Platform on AWS，没有 Amazon Bedrock。':'当前结果里没有 Amazon Bedrock。';
        });
        if(ctx.metrics[term].found)break;
      }
      await byName(ctx);await visit(ctx);
      await ctx.act('back','浏览器后退，检查关键词','在原来的筛选结果上继续比较。',async()=>{
        await ctx.read(()=>{history.back();return true;});
        await ctx.see(search);await ctx.see(target);await ctx.pace(640);
        const ok=await ctx.read(s=>document.querySelector(s)?.value==='Bedrock',search);
        ctx.test('后退保留 Bedrock',ok);ctx.metrics.preserved=ok;
        return ok?'后退回到目录，搜索框还写着 Bedrock。':'后退回到目录，原来的关键词没有保留。';
      });
    }},
 A1:{...directory,start:'从云厂商出发核对 Sonnet 4.6',intent:'应用要走 Amazon Bedrock，核对价格、端点和自带密钥支持。',first:'从 Providers 目录进入。',
    async run(ctx){
      await byName(ctx);await visit(ctx);
      const {act,point,read,metrics}=ctx;
      await act('click','展开全部型号','首屏没有看到 Sonnet 4.6，继续查找。',async()=>{
        const name=await read(()=>[...document.querySelectorAll('button')].find(e=>/^Show all [0-9]+ models$/.test(e.innerText))?.innerText);
        if(name){await point('button',name);await pick(ctx,name);}
        await ctx.see('a[href="/anthropic/claude-sonnet-4.6"]','Anthropic: Claude Sonnet 4.6');
        await point('main a','Anthropic: Claude Sonnet 4.6');
        const hint=await read(()=>{
          const card=document.querySelector('a[href="/anthropic/claude-sonnet-4.6"]')?.closest('article');
          return card?.innerText.match(/\d+ providers?/i)?.[0]||'';
        });
        metrics.card=hint;return '找到 Anthropic: Claude Sonnet 4.6。'+(hint?'型号卡写着 '+hint+'。':'未读到可与详情对齐的渠道数。');
      });
      await act('click','打开 Sonnet 4.6，查看标准路由','核对同一表中列出的渠道。',async()=>{
        await pick(ctx,'Anthropic: Claude Sonnet 4.6','link');await detail(ctx);
        const count=await read(()=>document.querySelector('main table tbody').rows.length);
        metrics.providers=count;return '第一个渠道表有 '+ count+' 行，包含 Amazon Bedrock。';
      });
      await act('click','打开 Amazon Bedrock 渠道','按每百万输入和输出核对美元单价。',async()=>{
        const row=await show(ctx,aws);metrics.prices=row.prices;
        ctx.test('可辨认两项单价',row.prices.every(a=>a.length));
        return '标准行每百万输入 '+row.prices[0].at(-1)+'，输出 '+row.prices[1].at(-1)+'。';
      });
      await act('inspect','到 Provider info 查 BYOK','核实所选端点的密钥支持。',async()=>{
        await point('[role=dialog] h3','Provider info');return endpointInfo(ctx);
      });
    }},
 A2:{...view,start:'复核两行数据政策',intent:'同一型号经不同上游转发，数据说明也一样吗？',first:'以 Sonnet 4.6 详情中的标准路由为准。',
    async run(ctx){
      for(const ep of [aws,anth]){
        await ctx.act('click','进入 '+ep.name+' 详情','确认这是对应渠道的独立说明。',async()=>{
          await show(ctx,ep);return '已打开 '+ep.name+' 的服务端点。';
        });
        await ctx.act('inspect','查看 '+ep.name+' 数据政策','分别核对地区、训练用途、留存时间。',async()=>policy(ctx,ep));
        if(ep===aws)await ctx.act('keyboard','按 Esc 回渠道表','保留型号，切换到第二条渠道。',async()=>{await close(ctx);},'回到原型号的提供商列表。');
      }
    }},
 A3:{...view,start:'核对指定渠道与通用示例',intent:'我要把 Sonnet 限定到 Amazon Bedrock，确认请求参数和回退策略。',first:'先从服务商对应的行开始。',scope:'对比端点专用 fetch 和通用 cURL，仅阅读示例',
    async run(ctx){
      const {act,read,wait,click,metrics,test}=ctx;
      await act('click','打开 Bedrock 的 global 端点','检查准确的端点标识。',async()=>{await show(ctx,aws);},'详情里显示 amazon-bedrock/global。');
      await act('click','查看直连的 TypeScript (fetch)','在完整 HTTP 请求里查 endpoint 和回退参数。',async()=>{
        await direct(ctx);await click('[role=dialog] button','TypeScript (fetch)');
        await wait(()=>[...document.querySelectorAll('[role=dialog] pre')].some(p=>p.getClientRects().length&&p.innerText.includes('fetch(')));
        const sample=await read(()=>{
          const t=[...document.querySelectorAll('[role=dialog] pre')].filter(p=>p.getClientRects().length).at(-1).innerText;
          return {host:t.includes('https://openrouter.ai/api/v1/chat/completions'),only:t.includes('"only"')&&t.includes('amazon-bedrock/global'),fallback:/allow_fallbacks["']:\s*false/i.test(t)};
        });metrics.pinned=sample;test('示例限定到 Bedrock 并关闭回退',sample.only&&sample.fallback);
        await ctx.pace(760);await scrollCode(ctx,aws);
        return Object.values(sample).every(Boolean)?'api/v1/chat/completions 收到 only 限定的 global 端点，allow_fallbacks 为 false。示例未执行。':'指定端点示例已打开，有参数未确认。';
      });
      await act('keyboard','按两次 Esc 回到型号页','退出示例和渠道抽屉，准备对照。',async()=>{
        await ctx.key('Escape');await wait(()=>![...document.querySelectorAll('[role=dialog] pre')].some(e=>e.getClientRects().length));await ctx.pace(320);await close(ctx);
        await read(()=>{window.scrollTo({top:0,behavior:'smooth'});return true;});await wait(()=>scrollY<5);
      },'回到 Sonnet 4.6 页面顶部。');
      await act('click','打开型号 API，选择 cURL','核对主机和路径是否一致，比较限定参数。',async()=>{
        await code(ctx);await click('[role=dialog] button','cURL');
        await wait(()=>[...document.querySelectorAll('[role=dialog] pre')].some(p=>p.getClientRects().length&&p.innerText.trim().startsWith('curl')&&p.innerText.includes('claude-sonnet-4.6')));
        const generic=await read(()=>{
          const p=[...document.querySelectorAll('[role=dialog] pre')].find(n=>n.innerText.includes('claude-sonnet-4.6')&&n.getClientRects().length);
          p.scrollIntoView({block:'center',behavior:'smooth'});
          return {host:p.innerText.includes('https://openrouter.ai/api/v1/chat/completions'),only:p.innerText.includes('amazon-bedrock/global')};
        });
        metrics.generic=generic;test('两份示例主机和路径一致',generic.host&&metrics.pinned.host);test('能区分通用代码和指定端点示例',!generic.only&&metrics.pinned.only);
        return generic.host&&!generic.only?'通用 cURL 的主机和路径相同，未指定 amazon-bedrock/global。':'示例差异需要复核。';
      });
    }}
};
