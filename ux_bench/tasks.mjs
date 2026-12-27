import {receipts} from './receipts.mjs';
import {prismTasks} from './prism.mjs';
import {entry} from './entry.mjs';
import {providers} from './providers.mjs';
import {media} from './media.mjs';
import {pricing} from './pricing.mjs';
import {keyboard} from './keyboard.mjs';
const search='input[placeholder="Search Models ..."]';
const model='/models/z-ai/glm-5.2';
const catalog=async({see})=>{await see(search);await see('article h3');};
import {memberTasks} from './member.mjs';
import {workspace} from './workspace.mjs';
import {finance} from './finance.mjs';
import {support} from './support.mjs';
export const flows={...support,...finance,...workspace,...memberTasks,
  ...receipts, ...keyboard, ...pricing, ...media, ...providers, ...entry, ...prismTasks,
  D1:{
    entry:'/models',ready:catalog,start:'从模型市场开始',intent:'我从同事那里拿到了模型 ID，想集成基础版。',
    first:'市场把搜索框放在首屏，下面有推荐卡片和完整目录。',
    async run({act,wait,read,type,key,test,point,click,metrics,see}){
      await act('input','输入 glm-5.2','检查搜索建议能否区分基础版和 Fast。',async()=>{
        await type(search,'glm-5.2');
        await wait(()=>!!document.querySelector('button[aria-label="z-ai/glm-5.2"]'));
        const options=await read(()=>[...document.querySelectorAll('button[aria-label^="z-ai/glm-5.2"]')].map(x=>x.getAttribute('aria-label')));
        metrics.suggestions=options;
        test('出现两个版本的联想',options.includes('z-ai/glm-5.2')&&options.includes('z-ai/glm-5.2-fast'));
        return options[0]?.endsWith('fast')?'联想首项是 Fast，基础版排在它后面。先看完整结果。':'联想中出现了准确的基础版 ID，继续核对完整结果。';
      });
      await act('keyboard','按 Enter 查看匹配结果','避免直接选中不同版本。',async()=>{
        await key('Enter');
        await wait(()=>new URLSearchParams(location.search).get('q')==='glm-5.2'&&[...document.querySelectorAll('article h3')].some(h=>h.innerText.trim()==='Z.AI: GLM 5.2'));
        const data=await read(()=>[...document.querySelectorAll('article h3')].map(h=>h.innerText.trim()));
        const n=data.indexOf('Z.AI: GLM 5.2')+1;
        metrics.position=n;
        await point('article h3','Z.AI: GLM 5.2');
        test('结果中可以辨认基础版与 Fast',n>0&&data.some(t=>/5\.2 fast/i.test(t)));
        return '找到标题不含 Fast 的基础版，位于结果列表的第 '+n+' 项。';
      });
      await act('click','打开 GLM 5.2 基础版','确认选中的是目标模型。',async()=>{
        await click('h3','Z.AI: GLM 5.2');
        await wait(()=>location.pathname==='/models/z-ai/glm-5.2'&&document.body.innerText.includes('z-ai/glm-5.2')&&!!document.querySelector('pre'));
        test('详情页对应 z-ai/glm-5.2',true);
      },'详情页显示 z-ai/glm-5.2，链接与目标 ID 一致。');
      await act('inspect','核对工具调用能力','判断能否加入工具调用项目。',async()=>{
        const selector=await read(()=>{
          const nodes=[...document.querySelectorAll('span,button,li,p,div')].filter(e=>e.getClientRects().length&&e.childElementCount<3);
          return nodes.map(n=>[n.tagName,n.innerText?.trim()]).find(([tag,s])=>/^(tool calling|tools|function calling)$/i.test(s||''))||null;
        });
        if(selector)await point(selector[0],selector[1]);
        test('页面明确标注支持工具调用',!!selector);
        return selector?'页面标注了 '+selector[1]+'，可以继续做接口验证。':'页面可见区域没有独立的工具调用标签，需要继续核对支持参数。';
      });
    }
  }
};
