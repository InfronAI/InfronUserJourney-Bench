import {catalog,find,pick} from './helpers.mjs';
export const imageList='/models?output_modalities=image';
const text=async ctx=>{await pick(ctx,'Text','checkbox');await ctx.wait(()=>new URLSearchParams(location.search).get('input_modalities')==='text');};
export const inCategory=async(ctx,category)=>{
  await catalog(ctx);
  await ctx.wait(s=>[...document.querySelectorAll('[role=tab][aria-selected=true]')].some(t=>t.innerText.includes(s)),category);
};
export async function narrow(ctx,q){
  if(await ctx.read(s=>document.querySelector(s)?.value,find)){
    await ctx.click(find);await ctx.key('ControlOrMeta+A');
    if(!q)await ctx.key('Backspace');
    for(const c of q){await ctx.page.keyboard.type(c);await ctx.pace(121);}
  }else if(q)await ctx.type(find,q);
  await ctx.wait(q=>(new URLSearchParams(location.search).get('q')||'')===q.toLowerCase(),q);
  await ctx.pace(690);
}
export const faq=async(ctx,name)=>{
  await ctx.click('a[href$="#faq"]');await ctx.wait(()=>location.hash==='#faq');
  await ctx.pace(810);await ctx.point('main button',name);await pick(ctx,name);
  await ctx.wait(name=>[...document.querySelectorAll('main button')].some(n=>n.innerText===name&&n.getAttribute('aria-expanded')==='true'),name);
  await ctx.pace(380);
  return ctx.read(name=>[...document.querySelectorAll('main button')].find(n=>n.innerText===name).parentElement.parentElement.innerText,name);
};
const imageReady=async ctx=>{await inCategory(ctx,'Image');};
const images={entry:imageList,ready:imageReady};
export const visuals={
 M1:{...images,start:'重开图片分类链接',intent:'内容运营要找一款只给文字也能生成图的模型。',first:'Image 标签已选中，页面按输出类型显示图像型号。',
    async run(ctx){
      const {act,click,wait,read,test,metrics}=ctx;
      await act('click','勾选文字输入 Text','同时要求图像输出和文本输入。',async()=>{
        await text(ctx);const ok=await read(()=>location.search.includes('output_modalities=image'));
        test('输入和输出条件同时生效',ok);return ok?'地址同时保留 text 和 image。':'没有确认两个条件同时保留。';
      });
      await act('input','查找 MAI Image','寻找和前一次任务相同的微软 Flash 型号。',async()=>{
        await narrow(ctx,'mai image');await ctx.see('a[aria-label="Microsoft AI: MAI-Image-2.7 Flash"]');
        test('找到目标型号',true);
      },'结果包含 Microsoft AI: MAI-Image-2.7 Flash。');
      await act('click','打开 Flash 的型号详情','核对模型 ID 和生成能力。',async()=>{
        await click('a[aria-label="Microsoft AI: MAI-Image-2.7 Flash"]');
        await wait(()=>location.pathname==='/microsoft/mai-image-2.7-flash'&&document.querySelector('main').innerText.includes('image generation'));
      },'ID 为 microsoft/mai-image-2.7-flash，介绍同时提到图像生成和编辑。');
      await act('click','在 FAQ 查输入和输出','区分支持文本提示和必须上传图片。',async()=>{
        const t=await faq(ctx,'What inputs and outputs does MAI-Image-2.7 Flash support?');
        metrics.textToImage=/accepts text and images as input and returns images/i.test(t);
        test('确认支持文字输入和图片输出',metrics.textToImage);
        return metrics.textToImage?'问答说明可以输入文本和图片，输出为图片，参考图为可附加项。':'未核对到完整的输入输出说明。';
      });
    }},
 M2:{...images,width:390,height:844,start:'手机打开图片分类',intent:'重开上次的分类链接，只筛能用文字作输入的图像型号。',first:'在 390 × 844 视口查看 Image 类别。',scope:'390 × 844 浏览器视口，筛文本输入与图像输出',
    async run(ctx){
      const {act,wait,read,test,metrics}=ctx;
      await act('click','从 Filter 展开筛选','核实能否找到输入类型。',async()=>{
        await pick(ctx,'Filter');await ctx.see('[role=dialog]','Input modalities');await ctx.see('[role=dialog]','Text');
        test('手机视口能打开筛选面板',true);
      },'筛选面板内有 Input modalities 和 Text。');
      await act('click','只勾选 Text 输入','保留 Image 输出，检查两项是否都在地址中。',async()=>{
        await text(ctx);
        const ok=await read(()=>location.search.includes('output_modalities=image')&&document.querySelectorAll('[role=dialog] input:checked').length===1);
        metrics.onlyText=ok;test('同时保留图像输出且仅选文字输入',ok);
        return ok?'输入仅勾选 Text，地址也带着图像输出。':'文本输入已写入地址，还需核实其他条件。';
      });
      await act('click','按 Close 收起面板','检查结果页有没有丢掉筛选。',async()=>{
        await pick(ctx,'Close');await wait(()=>![...document.querySelectorAll('[role=dialog]')].some(e=>e.getClientRects().length&&e.innerText.includes('Model Filters')));
        await ctx.pace(500);
        const info=await read(()=>({width:innerWidth,content:document.documentElement.scrollWidth,saved:location.search.includes('input_modalities=text')&&location.search.includes('output_modalities=image'),cards:document.querySelectorAll('main a[aria-label][href*="?output_modalities=image"]').length}));
        Object.assign(metrics,info);test('收起后两项均保留',info.saved);test('无整页横向溢出',info.width===info.content);
        return info.saved?'两个条件仍在，页面宽度 '+info.content+' 像素。抽屉已正常关闭。':'筛选条件没有全部保留。';
      });
      await act('click','重新打开确认勾选状态','确认页面显示和实际选择一致。',async()=>{
        await ctx.click('loc=role:button[name*="Filter"]');await ctx.see('[role=dialog]','Input modalities');
        const selected=await read(()=>[...document.querySelectorAll('[role=dialog] input:checked')].some(n=>n.parentNode.parentNode.innerText.includes('Text')));
        test('重新打开时 Text 仍勾选',selected);metrics.reopen=selected;
        await ctx.pace(865);await pick(ctx,'Close');
        return selected?'Text 仍为勾选。这里筛选的是支持文本输入，不排除也支持图像编辑的模型。':'没有确认 Text 勾选状态，需查看录像。';
      });
    }},
 M3:{entry:'/models?output_modalities=video',ready:ctx=>inCategory(ctx,'Video'),start:'到视频目录估算十秒费用',intent:'同一份采购单要求 Kling 4.5 Preview 的 480p 和 1080p。',first:'按视频输出筛选。先找指定版本，不生成视频。',scope:'先找指定型号，再以其他型号查计价入口。替代型号不计作达标',
    async run(ctx){
      const {act,wait,metrics,test}=ctx;
      for(const q of ['kling 4.5','kling']){
        await act('input','搜索 '+q,'先查准确名称，再排除版本或写法问题。',async()=>{
          await narrow(ctx,q);
          await wait(()=>document.querySelector('main').innerText.includes('No matching models')||!!document.querySelector('main a[aria-label*="Kling"]'));
          const empty=await ctx.read(()=>document.querySelector('main').innerText.includes('No matching models'));metrics[q]=empty;test('搜索 '+q+' 有匹配',!empty);
          return empty?'当前视频目录显示 No matching models。':'出现与 Kling 相关的候选，需复核版本。';
        });
        if(!metrics[q])throw Error('Reassess matching Kling result');
      }
      await act('input','清空检索，查看其他计价方式','寻找可以了解计价入口的示例，不更换原目标。',async()=>{
        await narrow(ctx,'');await ctx.see('a[aria-label="ByteDance: Seedance 2.6"]');
      },'列表恢复。Seedance 2.6 的价格以每秒起价呈现。');
      await act('click','打开 Seedance 2.6 作为旁证','核实分辨率和时长说明是否可见。',async()=>{
        await ctx.click('a[aria-label="ByteDance: Seedance 2.6"]');
        await wait(()=>location.pathname==='/bytedance/seedance-2.6'&&document.querySelector('main').innerText.includes('1080p'));
      },'这是另一型号，支持 720p、1080p 和 4K，不可作为 Kling 报价。');
      await act('click','在常见问题核对计费单位','确认每秒起价和分辨率的关系。',async()=>{
        const t=await faq(ctx,'How much does Seedance 2.6 cost?');
        const m=t.match(/from (\$[\d.]+)\/second at 720p to (\$[\d.]+)\/second at 4K/i);
        if(m)metrics.alternative=[m[1],m[2]];
        return m?'替代型号从 720p 每秒 '+m[1]+' 到 4K 每秒 '+m[2]+'。原型号的两个报价仍未知。':'未找到可直接用于这份采购单的价格。';
      });
    }}
};
