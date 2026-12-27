import {personal} from './workspace.mjs';
const knob='input[placeholder="Search..."]',qwen='qwen/qwen3.8-27b:free';
export const support={
 S1:{entry:'/dashboard/quota-limit',account:true,
    ready:async ctx=>{await personal(ctx);await ctx.see(knob);await ctx.see('body','All members of this team share the rate limits below.');},
    start:'打开 Quota Limit 排查 429',intent:'核对团队共享限额，找到可以解释免费尝试失败的文档。',first:'说明提醒成员共享本工作区的限额。本次只查资料，不申请扩容，不重试。',
    scope:'在同一录制标签打开 Learn More 指向的公开文档。复查已发生的错误，不重新发送。',
    async run(ctx){
      const {act,test,wait,read,click,point}=ctx;
      await act('input','按完整的免费型号过滤','查这次请求适用的每分钟请求和 token 上限。',async()=>{
        await ctx.type(knob,qwen);
        await wait(id=>{const rows=[...document.querySelectorAll('tbody tr')];return rows.length===2&&rows.every(r=>r.innerText.includes(id))&&rows.some(r=>/RPM\s+20,000/.test(r.innerText))&&rows.some(r=>/TPM\s+50,000,000/.test(r.innerText));},qwen);
        test('找到 RPM 和 TPM 两个指标',true);
      },'qwen/qwen3.8-27b:free 的 RPM 为 20,000，TPM 为 50,000,000。这是分钟限额。');
      await act('navigate','跟随 Learn More 打开文档','检查帮助链接是否直接解释免费限额。',async()=>{
        await point('a','Learn More');
        const ok=await read(()=>{const a=[...document.querySelectorAll('a')].find(n=>n.innerText.trim()==='Learn More');
          if(a?.origin!==location.origin||a?.pathname!=='/docs'||a.search)return false;
          location.assign(a.href);return true;});
        if(!ok)throw Error('Unexpected help page');await ctx.see('body','Quick Start Guide');
        test('帮助链接直达免费限额',false);
      },'Learn More 指向文档首页，首先看到 Quick Start Guide，需继续查找。');
      await act('click','在侧栏找 Free Models','确认是否有独立于 RPM 的免费规则。',async()=>{
        await click('a[href="/docs/overview/free-models"]');await ctx.see('a','Troubleshooting');
        await wait(()=>document.body.innerText.includes('daily counter resets'));
      },'免费模型单独说明了余额与每日次数。右侧可直接定位 Troubleshooting。');
      await act('click','对照 Troubleshooting 的几类错误','区分余额、每日次数和分钟限制。没有单笔错误信息就不能定因。',async()=>{
        await click('loc=role:link[name="Troubleshooting"]');
        await wait(()=>{const t=document.body.innerText;return t.includes('below the $5')&&t.includes('1000 requests per day')&&t.includes('TPM rate limit exceeded');});
        await ctx.pace(850);test('说明区分账户余额、每日次数和分钟限额',true);
        test('已有证据可确定本次具体原因',false);
      },'文档区分余额不足 $5、每日 1,000 次用完、RPM 或 TPM 超限。缺少对应错误明细，不能确定这次是哪一种。');
    }},
 S2:{entry:'/dashboard',account:true,ready:async ctx=>{
      await personal(ctx);
      await ctx.wait(()=>document.querySelector('main')?.innerText.includes('Recent errors (24h)')&&document.querySelector('main')?.innerText.includes('Needs attention'));
    },start:'从工作区首页做例行巡检',intent:'检查最近一小时有无错误，分辨待办、错误率和近期列表。',first:'这里是个人测试工作区。先查看 Needs attention，再比对两个组件的时间范围。',
    scope:'等待仪表盘数据加载后复查。初测误入用量页的跳转见初测截图。',
    async run(ctx){
      const {act,wait,read,test}=ctx;
      await act('click','切换到待办里的 Errors','查看是否有需要处理的提醒。',async()=>{
        await ctx.click('loc=role:tab[name="Errors"]');await ctx.see('main','Nothing here');test('可核对当前待办',true);
      },'待办显示 Nothing here。还需检查时间范围与请求基数。');
      await act('scroll','下滚到 Error rate','先读默认窗口，避免把无请求误认为零错误率。',async()=>{
        await ctx.point('[role=tab]','1h');
        await wait(()=>/Requests\s+0\s+—/.test(document.querySelector('main').innerText),undefined,24000);
        const initial=await read(()=>document.querySelector('main').innerText.match(/Error rate · ([0-9]+[hm])/)?.[1]||'未确认');
        return '默认错误率窗口为 '+initial+'。上方 Requests 卡片显示 0。';
      });
      await act('click','把错误率改成 1h','区分本小时的百分比和右侧列表的统计范围。',async()=>{
        await ctx.click('loc=role:tab[name="1h"]');
        await wait(()=>/Error rate · 1h[\s\S]+24h\s+—\s+Recent errors \(24h\)/.test(document.querySelector('main')?.innerText)&&document.querySelector('main').innerText.includes('No errors in your team'));
        test('左侧切换至一小时，右侧仍注明 24 小时',true);
        return 'Error rate 为 1h，显示横线。Recent errors 仍标出 24h，列表为空。不能将横线读成 0%。';
      });
    }}
};
