'use strict';
const $=(s,el=document)=>el.querySelector(s), $$=(s,el=document)=>Array.from(el.querySelectorAll(s));
const D=JSON.parse($('#bench-data').textContent),S=D.suite,A=D.actor,sites=D.freeze.products;
const app=$('#page'),modal=$('#modal'),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const map=arr=>Object.fromEntries(arr.map(item=>[item.id,item]));
const X=D.extension,C={tasks:[...S.tasks,...X.tasks],scenes:[...S.scenes,...X.scenes],tracks:{...S.tracks,...X.tracks}};
const tasks=map(C.tasks),people=map(S.roles),scenes=map(C.scenes);
const run=(id,s)=>D.runs[id]?.[s];
const phase=t=>esc(S.phases[t.phase]), role=t=>esc(people[t.role].job);
const opt=(list,v)=>list.map(([id,label])=>`<option value="${esc(id)}" ${id===v?'selected':''}>${esc(label)}</option>`).join('');
const select=(id,label,items,v)=>`<select id="${id}" aria-label="${label}">${opt(items,v)}</select>`;
const btn=(act,label,cls='btn',data='')=>`<button type="button" class="${cls}" data-act="${act}" ${data}>${label}</button>`;
const link=(url,text,cls='',attr='')=>`<a href="${esc(url)}" class="${cls}" ${attr}>${text}</a>`;
const download=(url,text)=>link(url,icon('download',15)+esc(text),'btn','download');
const ext=(url,label)=>link(url,esc(label)+icon('link',13),'inline','target="_blank" rel="noopener noreferrer"');
const pad=n=>String(n).padStart(2,'0');
const clock=ms=>pad(Math.floor(ms/60000))+':'+pad(Math.floor(ms/1000)%60);
const time=iso=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(iso));
const prod=s=>esc(subjectName(s));
const menutitle={scenes:'测试场景',records:'测试记录',compare:'Compare',method:'评测方法',connect:'接入配置'};
const pageLabels=menutitle;
const product=s=>`<span class="product"><i class="dot d${sites.indexOf(s)}"></i>${prod(s)}</span>`;
const stateNames={done:'依据齐全',partial:'依据不全',miss:'未找到',blocked:'前提受限',pending:'待测',unsupported:'能力缺口',review:'待复核',not_applicable:'不适用'};
const marker=t=>`<span class="idtag">${t.id}</span>`;
const clip=(r,step=0,label='看录像',cls='btn')=>link((r.metrics?r.link:'#watch/'+r.product+'/'+r.task)+(step?'/'+step:''),icon('play',13)+label,cls);
// Some file viewers disallow history updates even for fragments. Keep the active filters usable there.
let fileQuery=null;
function currentReportUrl(){
  const url=new URL(location.href);
  if(fileQuery!==null)url.search=fileQuery;
  return url;
}
function replaceReportUrl(next){
  const url=new URL(next,currentReportUrl());
  try{history.replaceState(null,'',url);fileQuery=null;}
  catch(error){
    if(location.protocol!=='file:'||error.name!=='SecurityError')throw error;
    fileQuery=url.search;
  }
}
const sceneTitle=()=>'公开基准';
const siteOpts=[['','全部产品'],...sites.map(s=>[s,D.products[s].name])];
const defaultFilters=()=>({byRole:false,source:'',scope:'',industry:'',kind:'',model:'',q:'',phase:'',role:'',track:'',status:'',lane:'',area:''});
const filters={scenes:defaultFilters()};
let filterExpanded=false;
let pageKind='scenes',onLeave=()=>{};
function toolMenu(){
  return `<details class="tools-menu"><summary>${icon('download',16)}<span>资料下载</span>${icon('down',14)}</summary>
    <div class="tools-pop panel">
      ${D.resultsWorkbook?download('gw/Infron-results.xlsx','问题核验 · Excel'):''}
      ${D.faqRun?download('gw/Infron-results.json','问题核验 · JSON'):''}
      ${D.currentRound?download('gw/Infron-regression.json','本轮取证 · JSON'):''}
      ${download('gw/questions.json','用户问题与用例 · JSON')}
      ${D.guides?download('gw/infron-guides.json','文档与报错用例 · JSON'):''}
      ${download('gw/catalog.json','场景定义 · JSON')}
      ${D.supplemental?download('gw/realtime-zdr.json','实时语音 ZDR 用例 · JSON'):''}
      ${download('gw/missions.json','角色探索 · JSON')}
      ${D.catalog_book?download('gw/'+D.catalog_book,'场景手册 · Excel'):''}
      ${download('gw/JourneyBench-participants.zip','参与者任务单 · ZIP')}
    </div></details>`;
}
function navbar(key){
  const active=Object.hasOwn(menutitle,key)?key:'scenes';
  $('#mast').innerHTML=`<div class="wrap mast-inner"><a class="brand" href="#scenes"><img src="gw/icons/favicon.svg" alt="" width="32" height="32">JourneyBench</a>
    <nav aria-label="主菜单">${Object.entries(menutitle).map(([id,label])=>link(id==='records'&&D.faqRun?'#records/faq':id==='records'&&D.regression?'#records/explore':'#'+id,label,'nav-'+id,active===id?'aria-current="page"':'')).join('')}</nav>
    ${toolMenu()}</div>`;
}
const faq=D.faq.items,topics=D.faq.groups,topicById=map(topics);
const question=id=>faq[id].question;
const topicOf=id=>topicById[faq[id].group];
const recordTopics=topics.map(g=>({...g,tasks:g.tasks.filter(k=>Object.hasOwn(tasks,k))}));
function crumb(id){
  const group=topicOf(id);
  return `<div class="crumb">${link('#scenes',icon('left',15)+'测试场景')} ${icon('right',13)}
    ${link('#focus/'+group.id,esc(group.name))} ${icon('right',13)}<span>${esc(id)}</span></div>`;
}
function groupByRole(rows){
  const groups=new Map();
  for(const row of rows){
    // Industry and document cases name the role without a suite role ID.
    const id=row.roleId||row.role;
    if(!groups.has(id))groups.set(id,{id,name:row.role,icon:'users',tasks:[]});
    groups.get(id).tasks.push(row.id);
  }
  return Array.from(groups.values()).sort((a,b)=>b.tasks.length-a.tasks.length||a.name.localeCompare(b.name,'zh-CN'));
}
const faqRoles=groupByRole(Object.values(faq));
function sceneFilterOptions(){
  return {
    phase:['访问阶段',[['','全部阶段'],...Object.entries(S.phases)]],
    role:['测试角色',[['','全部角色'],...faqRoles.map(g=>[g.id,g.name])]],
    track:['测试场景',[['','全部场景分类'],...topics.map(g=>[g.id,g.name])]],
    lane:['测试条件',[['','全部条件'],...Object.entries(S.lanes)]],
    status:['测试结论',[['','全部测试场景'],['external','黑盒验收未通过'],...Object.entries(runStatus).map(([k,v])=>['faq-'+k,v])]],
    area:['后台核验范围',[['','全部后台功能'],...areas.map(name=>[name,name])]],
  };
}
function chooseFilter(kind,...fields){
  const f=filters[kind],opts=sceneFilterOptions();
  const count=fields.filter(k=>f[k]).length;
  return `<div class="filterbar" data-filters="${kind}" data-expanded="${!!fields.length&&filterExpanded}"><label class="search">${icon('search',18)}<input type="search" id="q" placeholder="${f.byRole?'搜索角色、问题或编号':'搜索问题、型号或错误码'}" aria-label="搜索问题、场景或角色" value="${esc(f.q)}"></label>${fields.length?btn('toggle-filter',icon('list',16)+'筛选'+(count?' · '+count:''),'filter-toggle btn',`aria-expanded="${filterExpanded}"`):''}${fields.map(k=>select(k,...opts[k],f[k])).join('')}${btn('reset',icon('reset',15)+'重置','text-btn')}</div>`;
}
const lookup=new Map();
function matches(row,f){
  const t=tasks[row.id],group=topicOf(row.id);
  if(f.industry&&row.industry!==f.industry)return false;
  if((f.kind||f.model)&&!row.modelPlan?.steps.some(s=>modelMatches(s,f)))return false;
  if(f.scope&&t?.scene!==f.scope&&scenes[t?.scene]?.track!==f.scope)return false;
  if(f.byRole?f.track&&f.track!==row.group:f.role&&f.role!==(row.roleId||row.role))return false;
  if(f.phase&&f.phase!==t?.phase||f.lane&&f.lane!==t?.lane)return false;
  const plan=D.journeys[row.id];
  if(f.area&&plan?.area!==f.area)return false;
  if(f.status==='external'){
    if(!D.blackbox?.rows[row.id])return false;
  }else if(f.status?.startsWith('faq-')){
    if(D.faqRun?.rows[row.id]?.status!==runStatus[f.status.slice(4)])return false;
  }else if(f.status==='planned'){
    if(row.status!=='pending')return false;
  }else if(f.status==='updated'){
    if(!row.updated)return false;
  }else if(f.status&&(!t||!evidenceMatches(t.id,f.status)))return false;
  if(!f.q.trim())return true;
  if(!lookup.has(row.id)){
    const common=[row.id,row.models,...Object.keys(row.candidates||{}),...Object.values(row.candidates||{}),
      ...Object.keys(row.candidates||{}).map(name=>D.faq.market?.models[name]?.id),
      ...(row.modelPlan?.steps||[]).flatMap(s=>[s.stage,s.kind,s.check]),D.faq.industries?.[row.industry]?.name,D.faq.industries?.[row.industry]?.keywords,row.question,row.situation,group.name,row.role,...row.criteria,
      ...Object.values(row.references||{}).map(([title])=>title),
      ...row.steps.flatMap(step=>step.actions)];
    if(t){
      const s=scenes[t.scene];
      common.push(s.name,s.story,C.tracks[s.track],t.title,t.goal,S.lanes[t.lane],S.phases[t.phase],...(t.tags||[]),
        t.input,...(t.actions||[]),t.evidence,t.stop,X.examples[t.id]?.title,X.examples[t.id]?.sample,
        X.notes.guides[t.id]?.setup,D.missions[t.id].followup,...(indexedFeatures.get(t.id)||[]).flatMap(r=>[r.topic,r.scope,...r.calls]),
        plan.story,plan.area,plan.technique,plan.console,plan.feature,plan.join,plan.branch?.title,plan.branch?.action);
    }
    if(row.id.startsWith('ZDR'))common.push('ZDR 零留存 零数据留存 Zero Data Retention',row.protocol?voice.model+' WebSocket':'');
    lookup.set(row.id,common.join(' ').toLowerCase());
  }
  return f.q.trim().toLowerCase().split(/\s+/).every(word=>lookup.get(row.id).includes(word));
}
function modelMatches(s,f){
  return (!f.kind||s.kind===f.kind)&&(!f.model||s.options.includes(f.model));
}
function modelChoices(f){
  const steps=Object.values(faq).filter(q=>!f.industry||q.industry===f.industry).flatMap(q=>q.modelPlan?.steps||[]);
  const distinct=values=>[...new Set(values)].sort((a,b)=>a.localeCompare(b,'zh-CN'));
  return {kinds:distinct(steps.map(s=>s.kind)),models:distinct(steps.filter(s=>!f.kind||s.kind===f.kind).flatMap(s=>s.options))};
}
function modelTools(f){
  if(!D.faq.market)return '';
  const {kinds,models}=modelChoices(f);
  const options=(title,list)=>[['',title],...list.map(v=>[v,v])];
  return `<div class="model-tools" role="group" aria-label="按模型筛选"><strong>模型</strong>
    ${select('model-kind','模型能力',options('全部能力',kinds),f.kind)}
    ${models.length?select('model-choice','具体型号',options('全部型号 · '+models.length,models),f.model):''}
    ${f.kind||f.model?'<button type="button" class="text-btn" data-reset-model>清除模型筛选</button>':''}</div>`;
}
function modelHint(row){
  const f=filters.scenes,plan=row.modelPlan;
  if(!plan||(!row.industry&&!f.kind&&!f.model))return '';
  const steps=plan.steps.filter(s=>modelMatches(s,f));
  const names=[...new Set(steps.flatMap(s=>s.options))];
  if(!names.length)return esc(steps[0].kind);
  const preview=f.model?esc(f.model):esc(names.slice(0,3).join('、'))+(names.length>3?' 等 '+names.length+' 款':'');
  return (plan.mode==='回执'?'回执示例':'候选')+' · '+preview;
}
function industryList(ids){
  const rows=ids.map(id=>faq[id]).sort((a,b)=>a.id.localeCompare(b.id));
  return `<section class="scene-card panel industry-list"><header><h2>${esc(D.faq.industries[rows[0].industry].name)}</h2><span>${rows.length} 个问题</span></header>
  ${rows.map(row=>`<div class="taskrow">${link(row.link,marker(row)+`<span><b>${esc(row.question)}</b><small>${esc(row.role)} · ${esc(row.models)}</small><small class="model-hint">${modelHint(row)}</small></span>`+
      `<small class="sector-function">${esc(topicOf(row.id).name)}</small>`+icon('right',14),'review-row','data-question="'+row.id+'"')}</div>`).join('')}</section>`;
}
function questionRow(k){
  const context=filters.scenes.byRole?`<span class="role-topic">${esc(topicOf(k).name)}</span>`:'';
  const row=faq[k],pending=row.status==='pending',hint=modelHint(row);
  return `<div class="taskrow">${link(row.link,
    `${marker(row)}<span class="faq-question">${esc(row.question)}${context}${hint?'<span class="model-hint">'+hint+'</span>':''}</span>${row.industry?linkIndustryLabel(row):D.faqRun?runBadge(D.faqRun.rows[k])||externalBadge(k):pending?'<small>待实测</small>':row.updated?'<small class="faq-retest">待复测</small>':''}${icon('right',15)}`,
    'faq-link','data-question="'+k+'"')} </div>`;
}
function linkIndustryLabel(row){
  return `<small class="industry-label">${esc(D.faq.industries[row.industry].name)}</small>`;
}
function industryTabs(f){
  const choices=D.faq.industries||{};
  if(!Object.keys(choices).length)return '';
  const current=choices[f.industry],items=Object.values(faq);
  const pill=(id,name,count)=>`<button type="button" aria-pressed="${f.industry===id}" data-industry="${id}">${esc(name)}<span>${count}</span></button>`;
  return `<div class="industry-tabs" role="group" aria-label="按行业筛选"><strong>行业</strong>
    ${pill('','全部',items.length)}${Object.entries(choices).map(([id,v])=>pill(id,v.name,items.filter(r=>r.industry===id).length)).join('')}
    ${current?`<small>${esc(current.brief)}</small>`:''}</div>`;
}
function guideRoleLink(row){
  return `<div class="taskrow">${link(row.link,marker(row)+
    `<span class="faq-question">${esc(row.question)}<span class="role-topic">${esc(row.topic)}</span></span>`+
    icon('right',15),'faq-link','data-role-case="'+esc(row.id)+'"')}</div>`;
}
function catalog(){
  const f=filters.scenes,byRole=f.byRole;
  const extra=f.source?guideRoleRows(f.source):null;
  const items=extra?map(extra):faq;
  const categories=extra?groupByRole(extra):byRole?faqRoles:topics;
  const words=f.q.toLowerCase().trim().split(/\s+/);
  const match=k=>{
    if(!extra)return matches(faq[k],f);
    const r=items[k],text=[r.id,r.question,r.topic,r.role,r.query,r.note,r.action,r.scenario].join(' ').toLowerCase();
    return words.every(word=>text.includes(word));
  };
  const selected=byRole?f.role:f.track;
  const groups=categories.map(g=>({...g,tasks:g.tasks.filter(match)}));
  const visible=groups.filter(g=>g.tasks.length&&(!selected||selected===g.id));
  const count=groups.reduce((n,g)=>n+g.tasks.length,0);
  const scope=scenes[f.scope]?.name||C.tracks[f.scope]||(byRole?topicById[f.track]?.name:faqRoles.find(g=>g.id===f.role)?.name);
  const shown=visible.flatMap(g=>g.tasks);
  const pending=shown.filter(k=>items[k].status==='pending').length,updated=shown.filter(k=>items[k].updated).length;
  const stats=byRole?[visible.length+' 个角色',shown.length+' 个用例']:
    [shown.length+' 个问题',pending&&pending+' 项新增',updated&&updated+' 项调整验收条件'];
  const list=!byRole&&f.industry&&shown.length?industryList(shown):visible.map(g=>`<section class="scene-card panel" ${byRole?'data-role-group="'+esc(g.id)+'"':'id="sc-'+g.id+'" data-scene="'+g.id+'"'}>
    <header><h2>${icon(g.icon,17)}${esc(g.name)}</h2><span>${g.tasks.length} ${byRole?'个用例':'个问题'}</span></header>
    ${g.tasks.map(k=>extra?guideRoleLink(items[k]):questionRow(k)).join('')}</section>`).join('');
  const choices=[{id:'',name:byRole?'全部角色':'全部问题',icon:byRole?'users':'grid',tasks:{length:count}},
    ...groups.filter(g=>!(byRole||f.industry||f.kind||f.model)||g.tasks.length||selected===g.id)];
  const mobile=byRole?select('role-picker','选择角色',choices.map(g=>[g.id,g.name+' · '+g.tasks.length]),selected):'';
  return `${extra?'':industryTabs(f)+modelTools(f)}<div class="catalog${byRole?' role-catalog':''}">${mobile}
    <aside class="rail panel" aria-label="${byRole?'角色分类':'场景分类'}">
    ${choices.map(g=>`<button type="button" class="rail-item" data-${byRole?'role':'track'}="${esc(g.id)}" aria-pressed="${g.id===selected}">
      ${icon(g.icon,17)}<span>${esc(g.name)}</span><small>${g.tasks.length}</small></button>`).join('')}
    </aside><div class="scene-stack"><div class="faq-count" role="status">
    <span>${scope?esc(scope)+' · ':''}${stats.filter(Boolean).join(' · ')}</span>${D.catalog_book?download('gw/'+D.catalog_book,'下载场景手册'):''}</div>
    ${list||`<div class="empty panel"><h3>没有匹配的用例</h3>${btn('reset','清除筛选')}</div>`}</div></div>`;
}
function home(){
  const f=filters.scenes,fields=f.source?[]:[f.byRole?'track':'role','phase','lane','area','status'];
  return `<div class="directory-top"><h1>测试场景</h1>${chooseFilter('scenes',...fields)}</div>
    ${sceneViews(f.source,f.byRole)}<div id="results">${catalog()}</div>`;
}
function setup(t){
  const p=people[t.role],d=S.devices[t.device];
  const input=t.input?(X.materials[t.id]?.fixture||t.input):t.id==='X02'?'按图像样本规格核对。':S.fixtures[t.fixture];
  const pairs=items=>items.map(([k,v])=>`<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('');
  return `<div class="context">
    <dl>${pairs([['角色',p.job+' · '+S.phases[t.phase]],['起点',S.entries[t.entry]],['权限',S.access[t.access]],['操作边界',p.boundary]])}
      ${t.prior?`<div><dt>前置任务</dt><dd>${link('#task/'+t.prior,t.prior+' · '+esc(question(t.prior)))}</dd></div>`:''}
    </dl><details><summary>角色背景、设备与输入</summary><dl>${pairs([['背景',p.context],['工作习惯',p.style],
      ['设备',d.name+' · '+d.width+' × '+d.height+' · '+d.input],['输入',input]])}</dl></details></div>`;
}
function rubric(t){
  const plan=faq[t.id];
  const more=t.actions?`<summary>操作步骤与取证要求</summary>${criteriaList(t.actions)}
    <div class="labeled"><b>应保留的证据</b><p>${esc(t.evidence)}</p></div>`:
    `<summary>判定说明${t.search?.length?'与查找顺序':''}</summary>
      <div class="labeled"><b>单项任务</b><p>${esc(t.goal)}</p></div>
      <div class="labeled"><b>可接受的做法</b><p>${esc(t.alternative)}</p></div>
      <div class="labeled"><b>更好的体验 · 不影响判定</b><p>${esc(t.bar)}</p></div>
      ${t.search?.length?`<div class="labeled"><b>查找顺序与停止条件</b><p>${t.search.map(esc).join(' → ')}</p><p>${esc(S.controls.budget)}</p></div>`:''}`;
  return `<section class="panel-body"><h2>验收条件</h2>${criteriaList(plan.criteria)}
    <div class="labeled"><b>量化目标</b><p>${esc(plan.target)}</p></div>
    ${t.stop?`<div class="labeled"><b>何时停止</b><p>${esc(t.stop)}</p></div>`:''}<details>${more}</details></section>`;
}
function modelRequirements(row){
  const plan=row.modelPlan,market=D.faq.market;
  if(!plan||!market)return '';
  const notes={
    '调用':'逐环节满足最低数量，按实际返回的型号、结果和用量验收。',
    '目录':'逐项核对目录、接口和公开说明，收录不代表调用成功。',
    '回执':'下列型号仅作示例。按原始请求和回执中的实际型号核验。'
  };
  const names=Object.keys(row.candidates);
  if(!names.length)return `<section class="panel model-requirements compact" data-model-plan="${esc(plan.mode)}">
    <h2>${esc(plan.steps[0].kind)}</h2><p>${esc(plan.steps[0].check)}</p></section>`;
  const listed=names.filter(n=>market.models[n].listed).length;
  const label={'调用':'实测要求','回执':'回执核对','目录':'目录核对'}[plan.mode];
  return `<section class="panel model-requirements" data-model-plan="${esc(plan.mode)}" aria-label="模型要求">
    <header><h2>模型要求</h2><span>${label}</span>${ext(market.source,(names.every(n=>market.models[n].listed==null)?'目录待查询':'目录收录 '+listed+'/'+names.length))}</header>
    <p>${notes[plan.mode]}</p>
    <div class="model-grid model-head"><span>环节与能力</span><span>${plan.mode==='回执'?'型号示例':'候选型号'}</span><span>验收标准</span></div>
    ${plan.steps.map(s=>{
      const count=plan.mode==='回执'?'至少核对 '+s.minimum+' 款':s.options.length===1?'指定型号':s.minimum===s.options.length?'全部 '+s.minimum+' 款':s.options.length+' 选 '+s.minimum;
      return `<div class="model-grid" data-model-stage="${esc(s.stage)}">
        <div><b>${esc(s.stage)}</b><small>${esc(s.kind)}</small></div>
        <div class="model-names">${s.options.map(n=>{
          const m=market.models[n];
          return link(row.candidates[n],esc(n)+icon('link',12),'inline','target="_blank" rel="noopener noreferrer" title="'+esc(m.id)+'"')+(m.listed!==false?'':'<small class="unlisted">本轮 API 未列出</small>');
        }).join('')}<small>${count}</small></div>
        <div>${esc(s.check)}</div></div>`;
    }).join('')}
    <details class="model-ids">
      <summary>查看完整模型 ID <small>目录核对 · ${esc(market.observedAt.slice(0,10))}</small></summary>
      ${names.map(name=>`<div><b>${esc(name)}</b><code>${esc(market.models[name].id)}</code>
        ${link('#scenes?model='+encodeURIComponent(name),'相关用例 '+icon('right',12),'inline','aria-label="'+esc(name)+' 相关用例"')}</div>`).join('')}
    </details></section>`;
}
function taskIntro(t){
  const row=faq[t.id],task=tasks[t.id];
  const subject=row.id==='ZDR11'?(recentRun?.rows[row.id]?.observations?.comparison?.model||recentRun?.rows[row.id]?.directory?.target):row.protocol?voice.model:'';
  const conditions=task?setup(task):`<dl><div><dt>准备</dt><dd>${esc(row.steps[0].actions[1])}</dd></div></dl>`;
  return crumb(row.id)+`<div class="heading task-overview"><div><h1>${esc(row.question)}</h1></div>
      <div class="actions">${task?compareLink(task):''}${rerunControl(row.id)}</div></div>
    <div data-retest-status role="status" hidden></div>
    <div class="task-rules task-brief panel">
      <section class="mission-card" aria-label="角色与条件">
        <div class="mission-top"><h2>测试场景</h2><span>${icon('users',15)}${esc(row.role)}</span></div>
        <p>${esc(row.situation)}</p>
        ${row.industry?`<p class="model-needs">${link('#scenes/industry/'+row.industry,esc(D.faq.industries[row.industry].name),'inline')} · 待实测</p><div class="labeled"><b>需要的模型能力</b><p>${esc(row.models)}</p></div>`:''}
        ${subject?`<code>${esc(subject)}</code>`:''}
        ${row.id==='ZDR03'?`<pre>${esc(JSON.stringify(voice.strict,null,2))}</pre>`:''}
        ${row.id==='ZDR05'?voiceMatrix():''}
        <details><summary>准备与操作条件</summary>${conditions}
          ${row.references||row.industry?'<p>'+esc(row.boundary)+'</p>':''}</details>
        ${row.references?`<nav class="flexline clause-sources" aria-label="条款与文档原文">${Object.values(row.references).map(([title,url])=>
          `<a class="text-btn" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(title)} ↗</a>`).join('')}</nav>`:''}

      </section>
      ${task?rubric(task):`<section class="panel-body"><h2>验收条件</h2>${criteriaList(row.criteria)}</section>`}
    </div>
    ${modelRequirements(row)}
    <details class="panel checks-fold" open><summary>测试流程 · 7 个环节</summary>${journeyPlan(row)}</details>
    ${taskGuides(row.id)}
    ${runPanel(row.id)}
    ${externalPanel(row.id)}
    ${policyPanel(row.id)}
    ${task&&!D.faqRun?taskEvidence(task):''}`;
}
function taskFold(label,html,cls=''){
  return html.trim()?`<details class="panel task-fold ${cls}"><summary>${label}</summary><div>${html}</div></details>`:'';
}
function taskResources(t,extras=''){
  const cards=link('gw/cards/'+t.id+'.html',icon('book',15)+'打开任务单','btn','target="_blank" rel="noopener"')+
    download('gw/cards/'+t.id+'.json','任务单 JSON');
  return taskFold('任务单与参考资料',`<div class="flexline">${cards}${t.actions?connectionLink(t.id):''}</div>`+extras,'task-resources');
}
function taskHistory(t,rows){
  return rows.length?taskFold('按对象对比 · '+rows.length+' 条记录',experimentLog(t,rows),'task-history'):'';
}
function taskPage(t){
  const rows=experimentRows(t);
  if(D.faqRun)return taskIntro(t)+taskResources(t);
  return taskIntro(t)+taskHistory(t,rows)+(t.actions?expansionPage(t):
    taskResources(t,practiceView(t)));
}
function practiceView(t){
  const p=D.practice,keys=p?.use?.[t.id]||[];
  if(!keys.length)return '';
  return `<section class="panel panel-body exercises"><h2>练习材料</h2>
    <p>${esc(p.notice)}</p>
    ${keys.map(k=>{const b=p.blocks[k];return `<details open><summary>${esc(b.name)}</summary>
      <div class="material-table" tabindex="0" aria-label="${esc(b.name)}"><table><thead><tr>${b.columns.map(c=>`<th scope="col">${esc(c)}</th>`).join('')}</tr></thead>
        <tbody>${b.rows.map(row=>`<tr>${row.map(v=>`<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
      ${b.note?`<p>${esc(b.note)}</p>`:''}</details>`}).join('')}
    <details class="guide"><summary>主持人核对说明 · 参与者任务单不含此项</summary>
       <p>${esc(D.moderator.notice)}</p>
       <dl>${D.moderator.fields.map((name,i)=>`<div><dt>${esc(name)}</dt><dd>${esc(D.moderator.notes[t.id][i])}</dd></div>`).join('')}</dl>
    </details>
    <div class="flexline">${link('gw/cards/'+t.id+'.html',icon('book',15)+'参与者视图','btn','target="_blank" rel="noopener"')}${download('gw/cards/'+t.id+'.html','下载任务单')}</div>
    </section>`;
}
