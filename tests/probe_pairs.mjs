// Unit tests in Node with small, deterministic DOM substitutes. No browser, no network.
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
import {readFileSync} from 'node:fs';
const root=resolve(process.argv[2],'live_scenarios');
const {PROBES}=await import(pathToFileURL(resolve(root,'probes.mjs')));
const sources=JSON.parse(readFileSync(resolve(root,'scenarios.json'),'utf8'));
const base='https://infron.ai', models=base+'/models';
const choices=[
 ['L01','合作路由及标签切换的 4 次点击均失败，初始页仍有 AWS 字样'],
 ['L02','文本模型名称不含探针关键词，仍然未过滤图像'],
 ['L02','真实图像模型标题含 Flash，图像过滤实际生效'],
 ['L03','清空搜索不可用，混入无关项，整页刷新能恢复'],
 ['L05','筛选按钮无效，正文其他区域保留 Pricing 文本'],
 ['L06','返回后列表含 20 条不相关记录和 1 条目标记录，输入框仍保留关键词'],
 ['L09','点击复制后没有任何写入调用'],
 ['L10','供应商顺序反转，输入价改为 0.31 与 0.93，输出价和折扣也变化'],
 ['L14','策略切换失败，预算输入被拒，重置后仍等于初值'],
 ['L16','弹窗只回显查询词，页面没有搜索结果链接'],
 ['L20','仅在抽屉打开期间页面溢出 180 像素，关闭后恢复']
];
const results=[];
for (const [idx,[sid,change]] of choices.entries()) {
  for (const altered of [false,true]) {
    let url='',cursor='',dialog=false,scrolled=0,stage='standard',value='0.1',state='Balanced';
    const writes=[],history=[],failed=[],clicks=[],opened=[],logs=[],inputs=[];
    let view='Partnerships',partner='',folded=false,temp='0.7';
    const imageOnly = !altered || idx===2;
    const tab = (name,on) => ({...text(name),dataset:{state:on?'active':''},getAttribute:()=>null});
    const text=innerText=>({innerText,offsetHeight:20, getBoundingClientRect:()=>({width:100,left:0,right:100}),scrollWidth:100,clientWidth:100});
    const array=xs=>xs.map(text);
    const link='/docs/routing-and-gateway/inference-provider-routing';
    const modelTitle='Z.AI: GLM 5.2';
    const signal=idx===2;
    const phrase=altered?(signal?'Flash illustration generator':'Ordinary text chat model'):'Image generator';
    const headingRows=()=>{
      if(sid==='L02')return [phrase];
      if(sid==='L06')return [modelTitle,...(altered?Array(20).fill('Unrelated product'):[])];
      if(!cursor)return Array(7).fill('Original model');
      if(cursor==='glm-5.2')return [...(altered?['Unrelated product']:[]),modelTitle,modelTitle+' Fast'];
      return [];
    };
    const strategies=['Balanced','Low latency','Low cost'];
    const priceRows=altered?
      ['Alibaba Cloud Int.(CN) 11% off Input $0.31/M Output $1.11/M','Baidu AI Cloud 15% off Input $0.93/M Output $3.22/M']:
      ['Baidu AI Cloud 50% off Input $0.70/M Output $2.20/M','Alibaba Cloud Int.(CN) 40% off Input $0.66/M Output $2.3106/M'];
    const staticText={L01:'AWS Bedrock',L05:'Pricing',L10:'7 available providers'}[sid]||'';
    class Input {
      get value(){return value}
      set value(v){inputs.push(v); if(!altered)value=v}
      dispatchEvent(){}
    }
    const spin=Object.assign(new Input(),{type:'number',name:'Budget',dataset:{},getAttribute:()=>null,getClientRects:()=>folded?[]:[{}]});
    const range={type:'range',name:'Temperature',dataset:{},getAttribute:()=>null,get value(){return temp}};
    const toggle={...text('Routing settings'),getAttribute:()=>'Toggle routing panel',dataset:{},hasAttribute:()=>true};
    const doc={
      title:'Fixture', documentElement:{innerHTML:'',get scrollWidth(){return dialog&&altered?570:390}},
      body:{get innerText(){if(sid==='L01'&&partner==='Gemini')return 'Google Cloud';return sid==='L10'&&stage==='flex'?'2 available providers\n'+priceRows.join('\n'):staticText}},
      querySelectorAll(key){
        if(key==='[role=tab]')return ['Partnerships','Service tiers','Custom inference'].map(n=>tab(n,n===view));
        if(key==='button,[role=tab]')return [tab('All',!imageOnly),tab('Image',imageOnly)];
        if(key==='h3')return array(headingRows()).map(h=>({...h,closest:()=>({dataset:{modality:imageOnly?'Image':'Text'}})}));
        if(key.includes('input[type=number]'))return [spin,range];
        if(key==='button')return [...strategies.map(n=>tab(n,n===state)),toggle];
        if(key==='th')return array(['Model name','Input','Output','Context']);
        if(key==='[role=dialog]')return dialog?[text('Provider Details')]:[];
        if(key.includes('data-state=open'))return dialog?[text('Filter options')]:[];
        return [];
      },
      querySelector(key){
        if(key==="input[type='number']")return spin;
        if(key.includes('Search Models'))return {value:cursor,closest:()=>({parentElement:text('No models found')})};
        if(key.includes('a[href*='))return altered?null:{href:base+link};
        if(key.includes('data-probe=budget')||key==='input[type=number]')return spin;
        if(key.includes('data-probe=temp'))return range;
        if(key==='[role=dialog]')return {innerText:cursor||'Search',querySelectorAll:()=>altered?[]:[{getAttribute:()=>link}]};
        if(key==='h1')return text('Inference Provider Routing');
        return null;
      }
    };
    globalThis.document=doc;
    globalThis.innerWidth=390;
    Object.defineProperty(globalThis,'location',{configurable:true,get:()=>new URL(url||base)});
    globalThis.window={innerWidth:390, get scrollY(){return scrolled},scrollTo:()=>{scrolled=0},HTMLInputElement:Input};
    globalThis.history={back:()=>{url=models+'?q=glm-5.2'}};
    Object.defineProperty(globalThis,'navigator',{configurable:true,value:{clipboard:{writeText:async m=>{writes.push(m)}}}});
    const page={
      goto:async u=>{history.push(u);url=u.endsWith('/models/discounted')?base+'/collections/discounted-models':u;cursor=''},
      url:async()=>url,waitForTimeout:async()=>{},cdp:async()=>{},
      evaluate:async(fn,arg)=>fn(arg),
      waitForFunction:async(fn,arg)=>{if(!fn(arg)) throw Error('condition not met')},
      waitForSelector:async key=>{if(key.includes('inference-provider')&&altered)throw Error('link not found')},
      press:async()=>{temp='0.6'},
      fill:async(k,v)=>{if(altered&&sid==='L03'&&!v)throw Error('clear unavailable');if(k.includes('data-probe=budget'))spin.value=v;else cursor=v},
      keyboard:{press:async k=>{if(k==='Enter')url=models+'?q='+cursor;if(k==='Escape')dialog=false}},
      click:async key=>{
        clicks.push(key);
        if(altered && ((sid==='L01'&&!key.includes('Explore models'))||(sid==='L05'&&key.includes('Filters'))||
              (sid==='L14'&&key.includes('name=\'Low')))){
          failed.push(key);throw Error('simulated disabled button');
        }
        for(const k of ['Claude','Gemini'])if(key.includes(k))partner=k;
        for(const k of ['Partnerships','Service tiers','Custom inference'])if(key.includes(k))view=k;
        if(key.includes('Explore models'))url=models;
        if(key.includes('inference-provider-routing')&&!altered)url=base+link;
        if(key.includes('data-probe=toggle'))folded=!folded;
        if(key.includes('Reset'))temp='0.7';
        if(key.includes('Filters'))dialog=true;
        if(key.includes('GLM 5.2'))url=models+'/z-ai/glm-5.2';
        if(key.includes('Copy model')&&!altered)await navigator.clipboard.writeText('z-ai/glm-5.2');
        if(key.includes('Quick Start'))scrolled=600;
        if(key.includes('View More'))url=base+'/model-family/GLM';
        if(key.includes('Select Flex'))stage='flex';
        if(key.includes("Low latency"))state='Low latency';
        if(key.includes("Low cost"))state='Low cost';
        if(key.includes('Reset')){value='0.1';state='Balanced'}
        if(key.includes('Alibaba Cloud Int.(SG)')){dialog=true;opened.push(doc.documentElement.scrollWidth-window.innerWidth)}
        if(key.includes('[role=dialog] button'))dialog=false;
      }
    };
    let payload;
    try {payload=await PROBES[sources.find(t=>t.id===sid).probe](page,{log:async(action,detail)=>logs.push({action,detail})});
    } catch(e){payload={error:e.message,output:{}};}
    const facts={failed_clicks:failed.length};
    if(sid==='L02')Object.assign(facts,{title:phrase,actual_image_only:!altered||signal});
    if(sid==='L03')Object.assign(facts,{clear_button_functional:!altered,fresh_loads:history.length});
    if(sid==='L05')facts.filters_open=dialog;
    if(sid==='L06')facts.rendered_count=headingRows().length;
    if(sid==='L09')facts.clipboard_writes=writes;
    if(sid==='L10')facts.visible_rows=priceRows;
    if(sid==='L14')facts.input_accepted=!altered;
    if(sid==='L16')facts.result_links=altered?0:1;
    if(sid==='L20')facts.open_overflow_px=opened[0];
    results.push({id:idx+1,sid,change,altered,facts,payload,logs,history,clicks});
  }
}
console.log(JSON.stringify(results,null,2));

