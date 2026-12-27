import {find,catalog,pick,code} from './helpers.mjs';
import {narrow,inCategory,faq} from './creative.mjs';
const speech='/models?output_modalities=speech',speechPage='/stepfun/stepaudio-3-tts',tts='a[aria-label="StepFun: StepAudio 3 TTS"]';
const tr='a[aria-label="Fish Audio: Transcribe 1 Pro"]';
const speaker=()=>[...document.querySelectorAll('main *')].some(e=>e.childElementCount<3&&e.getClientRects().length&&e.innerText?.includes('<|speaker:0|>'));
const settle=async ctx=>{await ctx.wait(()=>!!document.querySelector('main')&&!!document.querySelector('main table'));};
export const audio={
 C1:{entry:speech,ready:ctx=>inCategory(ctx,'Speech'),start:'为一千个汉字的广告词估价',intent:'需要朗读，不是把录音转成文字。先看按字符收费的方案。',first:'选择了 Speech 输出，列表给出每百万字符价。',scope:'同一估价任务，核对按字符收费的 StepAudio 3 TTS',
    async run(ctx){
      await ctx.act('click','查看 More 里的音频分类','核实合成与转写在目录中分开。',async()=>{
        const hasMore=await ctx.read(()=>[...document.querySelectorAll('[role=tab]')].some(t=>t.innerText==='More'&&t.getClientRects().length));
        if(hasMore){await pick(ctx,'More','tab');await ctx.see('[role=menu]','Transcription');}
        const both=await ctx.read(()=>[...document.querySelectorAll('[role=tab],[role=menuitem]')].some(t=>t.innerText.includes('Transcription')&&t.getClientRects().length)&&document.querySelector('main').innerText.includes('Speech'));
        ctx.metrics.both=both;ctx.metrics.more=hasMore;ctx.test('转写与合成分属两个分类',both);
        return both?'Speech 是语音合成，Transcription 为录音转写。继续留在 Speech。':'已查看分类，仍需核实转写入口。';
      });
      await ctx.act('inspect','比较 Speech 和 Transcription','辨认文本转语音的型号和计价单位。',async()=>{
        if(ctx.metrics.more){await ctx.key('Escape');await ctx.wait(()=>!document.querySelector('[role=menu]'));}
        await ctx.see(tts);await ctx.point(tts);
        const ok=ctx.metrics.both&&await ctx.read(()=>document.querySelector('main').innerText.includes('$14/M characters'));
        ctx.test('有转写和合成两种分类，找到按字符报价',ok);
        return ok?'Speech 与 Transcription 分列。StepAudio 3 TTS 每百万字符 $14。':'已找到 StepAudio 3 TTS。';
      });
      await ctx.act('click','打开 StepAudio 3 TTS','核实是否支持中文和计价单位。',async()=>{
        await ctx.click(tts);await ctx.wait(()=>location.pathname==='/stepfun/stepaudio-3-tts');await settle(ctx);
        const ok=await ctx.read(()=>document.querySelector('main').innerText.includes('Chinese')&&document.querySelector('main').innerText.includes('$14/M characters'));
        ctx.test('中文支持与单价可见',ok);return ok?'简介列出中文，价格是 $14/M characters。':'无法同时确认语言与单价。';
      });
      await ctx.act('click','从 Providers 查看计价行','对照详情和上游报价。',async()=>{
        await ctx.click('a[href$="#providers"]');await ctx.see('table tbody tr','StepFun');
        await ctx.pace(690);
        const price=await ctx.read(()=>[...document.querySelectorAll('table tbody tr')].find(r=>r.innerText.includes('StepFun'))?.innerText.match(/\$[\d.]+/)?.[0]);
        ctx.metrics.price=price;ctx.test('渠道价与模型页每百万字符价一致',Number(price?.slice(1))===14);
        return 'StepFun 行的字符单价显示为 '+(price||'未读到')+'。';
      });
      await ctx.act('click','从费用问答检查中文字符计数','确认一千个汉字应折算成多少计费字符。',async()=>{
        const desc=await faq(ctx,'How much does StepAudio 3 TTS cost?');
        const count=/CJK|Chinese|counted as|counts as|non-ASCII/i.test(desc);
        ctx.test('费用问答明确中文字符的计数方式',count);
        return !count&&desc.includes('$14.00/M characters')?'问答未区分汉字计数。如果一字按一字符，千字约 $0.014，实际折算仍需确认。':'这一步只核对了费用说明，未发起合成。';
      });
    }},
 C2:{entry:speechPage,width:360,height:800,ready:async ctx=>{await ctx.see('main button','cURL');await ctx.see('main pre');},start:'手机核对语音接口',intent:'在 360 像素宽度辨认示例里的音色、文件格式和复制入口。',first:'从上一步选出的 StepAudio 3 TTS 详情开始。',scope:'沿用本产品 C1 型号，360 × 800 视口，不生成音频',
    async run(ctx){
      const {act,test,read,metrics}=ctx;
      await act('scroll','往下找到 Documentation 示例','手机首屏没有同样的 API 按钮，继续找请求示例。',async()=>{
        await ctx.point('main button','cURL');await ctx.pace(500);
        const width=await read(()=>[innerWidth,document.documentElement.scrollWidth]);
        metrics.width=width;test('没有整页横向溢出',width[0]===width[1]);
        return '页面宽 '+width[1]+' 像素。代码区有 cURL 选项。';
      });
      await act('click','切为 cURL','对照模型、音色和输出格式。',async()=>{
        await pick(ctx,'cURL');await ctx.see('main pre','response_format');
        const info=await read(()=>{
          const p=[...document.querySelectorAll('main pre')].find(e=>e.getClientRects().length&&e.innerText.includes('audio/speech'));
          const t=p.innerText;
          return {voice:t.includes('lively-girl'),format:t.includes('output.mp3')&&t.includes('"mp3"'),model:t.includes('stepfun/stepaudio-3-tts'),client:p.clientWidth,scroll:p.scrollWidth};
        });
        metrics.snippet=info;test('看到示例音色和 MP3 输出',info.voice&&info.format);test('对应 StepAudio 3 TTS',info.model);
        return info.voice&&info.format?'音色是 lively-girl，response_format 是 mp3，写到 output.mp3。':'没有同时认出音色与输出格式。';
      });
      await act('inspect','查看复制按钮的边界','判断按钮能否完整显示，区分代码内部滚动和整页溢出。',async()=>{
        const info=await read(()=>{
          const b=[...document.querySelectorAll('main button[aria-label="Copy code"]')].find(n=>n.getClientRects().length&&n.getBoundingClientRect().top>0&&n.getBoundingClientRect().bottom<innerHeight);
          const r=b?.getBoundingClientRect();return r?{inside:r.x>=0&&r.right<=innerWidth&&b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)),x:Math.round(r.left),right:Math.round(r.right)}:{inside:false};
        });
        metrics.copy=info;test('复制按钮可见且不被遮挡',info.inside);
        return (info.inside?'复制按钮完整可见。':'没有确认按钮完整可见。')+'代码块可见宽 '+metrics.snippet.client+'，正文宽 '+metrics.snippet.scroll+' 像素。未复制。';
      });
    }},
 C3:{entry:'/models?output_modalities=transcription',ready:ctx=>inCategory(ctx,'Transcription'),start:'给 45 分钟双人访谈选转写',intent:'找可识别说话人的方案，确认时长、格式和费用。',first:'从 Transcription 类别定位 Fish Audio。',scope:'读取页面示例，不上传录音，不执行转写',
    async run(ctx){
      const {act,wait,read,test,metrics}=ctx;
      await act('input','搜索 fish','找相同代际的 Transcribe 1 Pro。',async()=>{
        await narrow(ctx,'fish');await ctx.see(tr);
      },'结果中可区分 Transcribe 1 Pro 和其他版。');
      await act('click','打开 Transcribe 1 Pro','核对支持的场景和每秒费用。',async()=>{
        await ctx.click(tr);await wait(()=>location.pathname==='/fish-audio/transcribe-1-pro'&&document.querySelector('main')?.innerText.includes('speaker markers'));
        const price=await read(()=>document.querySelector('main').innerText.match(/\$([\d.]+)\/second/)?.[1]);
        metrics.perSecond=price;test('有按秒报价',!!price);
        return '介绍提到访谈和说话人标记。'+(price?'每秒 $'+price+'。':'未确认报价。');
      });
      await act('scroll','看现成的播客预览','判断说话人如何出现在输出里。',async()=>{
        await wait(speaker);
        const m=await read(()=>{
          const n=[...document.querySelectorAll('main p,main div,main span')].filter(e=>e.getClientRects().length&&e.innerText.includes('<|speaker:0|>')).at(-1);
          n?.scrollIntoView({behavior:'smooth',block:'center'});
          return !!n&&document.querySelector('main').innerText.includes('<|speaker:1|>');
        });
        metrics.tags=m;test('预览区能看到两个说话人的内嵌标记',m);
        return m?'输出预览使用 speaker:0、speaker:1 标记。不能据此推断参数名。':'未确认两个说话人的标记。';
      });
      await act('click','检查 API 里的请求示例','确认能否直接复制区分说话人的格式参数。',async()=>{
        await ctx.read(()=>{window.scrollTo({top:0,behavior:'smooth'});return true;});await ctx.wait(()=>scrollY<5);
        await ctx.point('main button','API');await pick(ctx,'API');await ctx.see('[role=dialog] pre','fish-audio/transcribe-1-pro');
        const m=await read(()=>{
          const p=[...document.querySelectorAll('[role=dialog] pre')].find(n=>n.getClientRects().length&&n.innerText.includes('transcribe-1-pro'));p.scrollIntoView({behavior:'smooth',block:'center'});
          return {input:p.innerText.includes('wav'),speaker:/diarized_json|diarization|speaker_labels/.test(p.innerText)};
        });metrics.format=m;test('在示例中找到指定说话人格式的参数',m.speaker);
        return m.input&&!m.speaker?'示例里的 wav 指输入音频，未读到说话人专用的输出值。':'已核对请求示例。';
      });
      await act('click','从问答复核 45 分钟费用','用页面标价换算每分钟和每小时成本，另查时长上限。',async()=>{
        await ctx.key('Escape');await wait(()=>![...document.querySelectorAll('[role=dialog] pre')].some(n=>n.getClientRects().length));await ctx.pace(300);
        const t=await faq(ctx,'How much does Transcribe 1 Pro cost?');
        const rate=Number(metrics.perSecond);
        if(!rate||!t.includes('$'+metrics.perSecond+'/second'))throw Error('Pricing changed');
        const max=await read(()=>/max(?:imum)? (?:audio )?(?:duration|length)|(?:up to|maximum of) \d+ (?:minutes|hours)/i.test(document.querySelector('main').innerText.split('Explore other')[0]));
        metrics.max=max;test('能从当前页面确认录音时长限制',max);
        return '按秒价折算，每分钟 $'+(60*rate).toFixed(3)+'，每小时 $'+(3600*rate).toFixed(2)+'，45 分钟约 $'+(2700*rate).toFixed(2)+'。'+(max?'仍需核实具体适用上限。':'未确认时长上限。');
      });
    }},
 C4:{entry:'/models?output_modalities=audio',ready:async ctx=>{await catalog(ctx);await ctx.wait(()=>new URLSearchParams(location.search).get('output_modalities')==='audio'&&[...document.querySelectorAll('[role=tab][aria-selected=true]')].some(t=>/Audio|More/.test(t.innerText)));},start:'排查旧版实时语音型号',intent:'确认 StepAudio 3 Realtime Preview 能不能新接入，以及该换成哪款。',first:'先从 Audio 输出分类找品牌和版本。',
    async run(ctx){
      const {act,wait,test,read,metrics}=ctx;
      await act('input','搜索 stepaudio','用产品族关键词查找实时和预览型号。',async()=>{
        await narrow(ctx,'stepaudio');await ctx.see('main','No matching models');
      },'Audio 分类没有匹配结果。');
      await act('click','保持关键词，切回 All','排除输出分类筛掉相关型号。',async()=>{
        await pick(ctx,'All','tab');await ctx.see(tts);
        const model=await read(()=>!!document.querySelector('a[aria-label*="Realtime"]'));
        test('全目录有对应的实时型号',model);
        return model?'出现 Realtime，继续排查。':'有 ASR 和 TTS，不等同于 Realtime。';
      });
      await act('click','展开 Inactive models 并勾选 Show deprecated','让退役型号也出现在检索范围。',async()=>{
        await ctx.point('main button','Inactive models');await pick(ctx,'Inactive models');await ctx.see('main','Show deprecated');
        await pick(ctx,'Show deprecated','checkbox');await wait(()=>location.search.includes('active=false'));await ctx.pace(680);
        const m=await read(()=>[...document.querySelectorAll('main a[aria-label*="StepAudio"]')].map(a=>a.getAttribute('aria-label')));
        metrics.results=m;
        return '当前候选为 '+m.join('、')+'。';
      });
      await act('input','改搜 realtime','寻找无 Preview 后缀的实时替代版本。',async()=>{
        await narrow(ctx,'realtime');await ctx.see('main','No matching models');
        test('能定位实时语音替代版',false);
      },'这次检索无匹配，无法核实退役状态、替代版与计价单位。');
    }}
};
