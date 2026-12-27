// Read-only repeat, restricted to the two receipts already recorded in the study.
// The invitation, key lifecycle and the API client stay outside this replay.
import {both,logs,findId,nano,observation,decision} from './receipts.mjs';
const member=ctx=>ctx.wait(()=>{
  const t=document.querySelector('main')?.innerText;
  return !!t&&t.includes('My usage')&&t.includes('My API keys')&&t.includes('Successful\n2')&&
    t.includes('Failed\n0')&&t.includes('31')&&/Member/.test(document.body.innerText)&&
    !/Personal\s+Owner/.test(document.body.innerText);
});
const home={entry:'/dashboard',ready:member,account:true};
const jump=async ctx=>{await ctx.click('a[href="/dashboard/logs"]');await both(ctx);};
const alert='1 unusual high-spend day this period';
const spend=ctx=>ctx.read(()=>/\$0\.00\s+My API keys/i.test(document.querySelector('main').innerText));
export const memberTasks={
  T1:{...home,scope:'复查成员首页和已有记录。接受邀请、建钥和调用前的基线见初测。',start:'重回受邀账户的首页',intent:'不操作密钥。发起下一次请求之前先确认自己在哪个工作区。',first:'Member 视图显示 My usage 和 My API keys。初次接入已经结束，本次只复查。',
    async run(ctx){
      await ctx.act('inspect','查看当前激活的密钥数量','确认测试结束后没有遗留启用的专用密钥。',async()=>{
        await ctx.point('main div','My API keys');
        const zero=await ctx.read(()=>/My API keys\s+0\s+active/.test(document.querySelector('main').innerText));
        ctx.test('当前没有仍启用的密钥',zero);
        return zero?'My API keys 显示 0 active。本次复查时测试密钥已经停用。':'未确认当前激活数量。';
      });
      await ctx.act('click','打开成员日志核对起点','避免把历史请求当成新接入产生的用量。',async()=>{
        await jump(ctx);ctx.test('本人现有两笔测试记录',true);
      },'此时已有两笔原测试记录。加入团队前的空状态不可重演，未再调用。');
    }},
  T2:{entry:'/models',account:true,ready:async ctx=>{await ctx.see('input[placeholder="Search Models ..."]');await ctx.see('article h3');},
    scope:'重查示例与历史回执。初次请求由站外客户端发出，本轮不再发送。',start:'从市场选择低价文本模型',intent:'核对示例所示接口和已完成请求的记录，不触发新计费。',first:'使用已有 Nano 测试记录核账，先从市场核对模型 ID。',
    async run(ctx){
      const {act,click,point,wait,read}=ctx;
      await act('input','查询 gpt-4.1-nano 并回车','检查输入与输出单价。',async()=>{
        await ctx.type('input[placeholder="Search Models ..."]',nano);await ctx.key('Enter');
        await ctx.see('article h3','OpenAI: Gpt 4.1 nano');await point('article h3','OpenAI: Gpt 4.1 nano');
        const price=await read(()=>[...document.querySelectorAll('article')].some(a=>a.innerText.includes('Gpt 4.1 nano')&&a.innerText.includes('$0.08')&&a.innerText.includes('$0.32')));
        return price?'目录的百万输入和输出价格分别为 $0.08、$0.32。':'找到了基础型号，价格需在详情确认。';
      });
      await act('click','打开 Nano，进入 Quick Start','检查示例能否直接出现在屏幕中。',async()=>{
        await click('h3','OpenAI: Gpt 4.1 nano');await ctx.see('pre','openai/gpt-4.1-nano');
        await click('button','Quick Start');await wait(()=>location.pathname.endsWith('/quick-start'));await ctx.pace(750);
        const visible=await read(()=>document.querySelector('pre').getBoundingClientRect().top<innerHeight-40);
        ctx.test('点击后能直接看到示例',visible);
        return visible?'页面已定位到示例。':'地址已变为 Quick Start，代码仍在下方。';
      });
      await act('scroll','核对 Python 示例的基地址与档位','把目录 ID、SDK 设置与调用时的选择对照。',async()=>{
        await point('pre');
        if(!await read(()=>document.querySelector('pre')?.innerText.includes('from openai')))await click('[role=tab]','Python');
        await wait(()=>{const text=document.querySelector('pre')?.innerText||'';
          return text.includes('https://llm.onerouter.pro/v1')&&text.includes('openai/gpt-4.1-nano')&&/service_tier.{0,16}standard/i.test(text);});
        ctx.test('核实模型、地址和档位',true);
      },'Python 示例指向 llm.onerouter.pro/v1，使用 openai/gpt-4.1-nano 和 standard。没有执行代码。');
      await act('navigate','转到本人已保存的 Logs 地址','使用第一次调用的控制台记录做只读复核。',async()=>{
        await read(path=>{location.assign(path);return true;},logs);await both(ctx);
      },'两笔已知测试数据都在，下一步只看 Nano。');
      await findId(ctx,nano);
      await act('click','核对回执的运行字段','确认 13 个 token、$0.000001 和实际提供方。',()=>observation(ctx,nano));
      await decision(ctx,nano);
    }},
  T3:{...home,scope:'复查向导完成后的首页和账单。没有再次点击 Run。',start:'回到向导已完成的首页',intent:'把网页向导产生的费用和开发者自己的测试分开。',first:'仅核对原来的两次调用，不重新运行向导。',
    async run(ctx){
      await ctx.act('inspect','查看消费卡片与异常日提醒','微额试用是否容易误读为免费？',async()=>{
        await ctx.point('main div','My usage');
        const zero=await spend(ctx);const has=await ctx.read(a=>document.body.innerText.includes(a),alert);
        ctx.test('首页金额精度能体现本次用量',!zero);
        return (zero?'首页金额为 $0.00。':'金额已更新。')+(has?'同屏提示一个高消费日。':'当前没有查到高消费日提醒。');
      });
      await ctx.act('scroll','下滚核对成功次数与总量','先弄清到底有几次请求。',async()=>{
        await ctx.point('main span','Successful');await member(ctx);ctx.test('汇总为两次成功',true);
      },'成功 2 次，失败 0 次。总用量 31 个 token。');
      await ctx.act('click','回到 Logs，对比两个型号','用初测记录的型号和增量识别向导的调用。',async()=>{
        await jump(ctx);ctx.test('两次费用可分别识别',true);
      },'Mini 为 18 个 token、$0.000007，Nano 为 13 个 token、$0.000001。向导对应 Mini 来自初测增量比对。');
    }},
  T4:{...home,scope:'复查已有两笔请求的告警、合计与单笔费用。',start:'从成员首页查看高消费日提醒',intent:'想从提醒直接查清是哪一天、哪次调用产生了费用。',first:'只查看受邀账户本人的汇总与明细。',
    async run(ctx){
      const {act,click,wait,read,test}=ctx;
      await ctx.see('button',alert);
      await act('click','点击异常消费日提醒','检查日志是否限定在提醒当天。',async()=>{
        await click('loc=role:button[name="'+alert+'"]');await both(ctx);
        const days=await read(()=>{
          const s=[...document.querySelectorAll('button')].map(b=>b.innerText.match(/(\d\d\/\d\d\/\d{4})[^-]+-\s*(\d\d\/\d\d\/\d{4})/)).find(Boolean);
          return s?Math.round((Date.parse(s[2])-Date.parse(s[1]))/86400000):null;});
        if(days==null)throw Error('Missing date range');ctx.metrics.range=days;test('直接定位当天',days===0);
        return '打开日志后，起止日期相隔 '+days+' 天。两条费用为 $0.000007 和 $0.000001。';
      });
      await act('click','进入 Usage & Activity 核对合计','看小数点后八位，避免把小额误读成零。',async()=>{
        await click('a[href="/dashboard/activity"]');await wait(()=>{const t=document.querySelector('main')?.innerText;return t?.includes('$0.00000800')&&t.includes('31');});
        test('汇总与两笔之和一致',true);
      },'当期共 31 个 token，$0.00000800，和两条日志相加的结果一致。');
      await act('input','在 All Models 搜索并选中 Mini','只核实向导对应的那一笔。',async()=>{
        await click('loc=role:button[name="All Models"]');await ctx.see('input[placeholder="Search model..."]');
        await ctx.type('input[placeholder="Search model..."]','gpt-4o-mini');
        await click('[role=option][data-value^="openai/gpt-4o-mini "]');await ctx.pace(380);await ctx.key('Escape');
        await wait(()=>{const t=document.querySelector('main')?.innerText;return t?.includes('Selected (1)')&&t.includes('$0.00000700')&&t.includes('18');});
        test('单型号仅计入 Mini 金额与用量',true);
      },'选中 1 个型号，汇总变为 18 个 token 和 $0.00000700。');
    }}
};
