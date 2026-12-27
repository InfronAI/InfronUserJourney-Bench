const ready=async({see})=>{await see('input[placeholder="Search Models ..."]');await see('article h3');};
const free=()=>[...document.querySelectorAll('article h3')].length>0&&[...document.querySelectorAll('article h3')].every(h=>/\(Free\)/i.test(h.innerText));
async function featured(ctx){
  await ctx.act('click','选择推荐区的 Free Models','我想只看不按用量收费的型号。',async()=>{
    await ctx.click('loc=role:button[name="Free Models"]');
    await ctx.wait(()=>[...document.querySelectorAll('button,[role=button]')].some(b=>b.innerText.includes('(Free)')));
    const mixed=await ctx.read(()=>[...document.querySelectorAll('article h3')].some(h=>!h.innerText.includes('(Free)')));
    ctx.metrics.mixed=mixed;ctx.test('推荐区与主列表都只显示免费型号',!mixed);
    return mixed?'推荐区已出现免费卡片，但下方主列表仍包含付费模型。':'推荐区与下方结果都显示免费型号。';
  });
}
export const entry={
 P1:{entry:'/',ready:async({see})=>{await see('[role=tab]','Partnerships');await see('a','Explore models');},
   start:'从官网首屏进入',intent:'我想给团队解释云合作方和不同服务档位。',first:'首页提供自助选型入口，先查看页面下方的体验区。',
   async run(ctx){
     const {act,click,point,wait,read,test,metrics}=ctx;
     await act('scroll','找到 Partnerships','先了解平台如何解释可选路由。',async()=>{
       await point('[role=tab]','Partnerships');
       const tabs=await read(()=>[...document.querySelectorAll('[role=tab]')].map(e=>e.innerText.trim()).filter(Boolean).length);
       metrics.tabs=tabs;
       return '体验区里可以在云合作方和服务档位之间切换。';
     });
     for(const [model,provider] of [['Claude','AWS Bedrock'],['Gemini','Google Cloud Vertex AI']]){
       await act('click','切换到 '+model,'核对合作路由的服务商名称。',async()=>{
         await click('loc=role:button[name="'+model+'"]');
         await wait(name=>document.body.innerText.includes(name),provider);
         test(model+' 对应 '+provider,true);
         return '合作说明中出现 '+provider+'。';
       });
     }
     await act('click','切换到 Service tiers','比较三档服务的说明。',async()=>{
       await click('loc=role:tab[name="Service tiers"]');await wait(()=>document.body.innerText.includes('Choose Priority, Standard, or Flex'));
     },'页面列出 Priority、Standard 和 Flex。');
     await act('click','选择 Flex','确认是示意说明还是一次真实的调用。',async()=>{
       await click('loc=role:button[name="Flex"]');await wait(()=>document.body.innerText.includes('Selected lane: Flex'));
       const example=await read(()=>/Illustrative/i.test(document.body.innerText));
       test('明确标为示意',example);
       return example?'选中 Flex，页面标为示意，不作为实测性能。':'已切到 Flex，未看到示意声明。';
     });
     await act('click','点击 Explore models','确认能够从官网进入实际选型页面。',async()=>{
       await click('loc=role:link[name="Explore models"]');await ready(ctx);
       test('进入可搜索的市场',true);
     },'到达模型市场，搜索框和列表都已加载。');
   }},
 N4:{entry:'/models',ready,start:'重新整理免费型号清单',intent:'以后每次上课都能打开同一份零单价清单吗？',first:'先试最显眼的免费入口，再检验可复用的链接。',
   async run(ctx){
     const {act,click,wait,read,point,test,metrics}=ctx;
     await featured(ctx);
     await act('click','用侧栏 Free Models Only','我只想保留免费结果。',async()=>{
       await point('article h3');
       await click('label:has-text("Free Models Only")');await wait(free);
       const n=await read(()=>document.querySelectorAll('article h3').length);
       metrics.count=n;
       return '主列表缩小到 '+n+' 个免费型号，地址也带上了筛选条件。';
     });
     await act('reload','刷新保存的地址','检查回访能否复用筛选。',async()=>{
       await ctx.refresh();await ready(ctx);
       const ok=await read(free);test('重开保留筛选',ok);
       return ok?'刷新后仍只显示免费型号。':'重新加载后没有保留筛选。';
     });
     await act('click','切换为价格表','同时核对输入和输出单价。',async()=>{
       await click('button','Table');await wait(()=>!!document.querySelector('table tbody tr'));await point('table');
       const n=await read(()=>[...document.querySelectorAll('table tbody tr')].filter(r=>r.innerText.includes('(Free)')&&(r.innerText.match(/\$0\.00\/M/g)||[]).length>=2).length);
       metrics.zero=n;test('至少两款输入与输出价格均为零',n>=2);
       return '有 '+n+' 个型号的两个报价字段都显示零价。实际调用资格仍需单独确认。';
     });
     await act('click','切回卡片','保持常用的浏览方式。',async()=>{
       await click('loc=role:button[name="Card"]');await wait(free);
     },'卡片显示已恢复，免费筛选仍然生效。');
   }},
 N1:{entry:'/models',ready,prism:true,start:'从学生的课堂需求出发',intent:'我不想绑定银行卡，想确认免费模型能不能用。',first:'模型市场首屏提供 Free Models 入口，先核对实际条件。',
   async run(ctx){
     const {act,click,wait,read,point,test,metrics,navigate,see}=ctx;
     await featured(ctx);
     await act('click','打开 Qwen3.8 27B 免费版','查清价格为零是否就能直接使用。',async()=>{
       await click('div[role=button]:has-text("Qwen3.8 27B (Free)")');
       await wait(()=>location.pathname.includes('qwen3.8-27b:free')&&document.body.innerText.includes('balance'));
       const restriction=await read(()=>/\$5 balance|\$5 or more/i.test(document.body.innerText));
       metrics.minimum=restriction;test('详情列出最低余额',restriction);
       return restriction?'页面提示要有 $5 余额才能使用免费型号。':'没有在详情中确认余额门槛。';
     });
     await act('navigate','查阅免费模型文档','核实每日次数与限额范围。',async()=>{
       await navigate('/docs/overview/free-models');await wait(()=>/per day|daily/i.test(document.body.innerText));
       const data=await read(()=>({minimum:/\$5 or more/i.test(document.body.innerText),daily:/1,?000/.test(document.body.innerText),shared:/shared team/i.test(document.body.innerText)}));
       metrics.doc=data;
       await read(()=>{[...document.querySelectorAll('p,td,li')].find(e=>/1,?000/.test(e.innerText))?.scrollIntoView({block:'center',behavior:'smooth'});});
       test('文档说明余额与每日配额',data.minimum&&data.daily);
       return data.daily?'文档列出每日 1,000 次的额度，不能只看零单价。':'没有确认每日次数。';
     });
     await act('navigate','打开 Playground','找到可以输入问题的页面，在发送前结束。',async()=>{
       await navigate('/playground');await see('textarea,[contenteditable=true]');
       const n=await read(()=>document.body.innerText.match(/(\d+) free models/i)?.[1]||'');
       metrics.trial=n;test('试验台可输入问题',true);
       return (n?'试验台显示 '+n+' 个免费模型。':'')+'已找到输入区，这一步没有发送请求。';
     });
   }}
};
