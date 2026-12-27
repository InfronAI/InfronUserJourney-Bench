// Record document lookups independently of product test outcomes.
const guideAreas={dashboard:'Dashboard',features:'产品与 API',errors:'网关报错'};
const guideGroups=map(D.guides?.groups||[]);
const guideLabels=area=>D.currentRound?{guide:'指定页命中',partial:'其他页命中',missing:'未命中'}:area==='errors'?
  {guide:'有处理步骤',partial:'排障不全',missing:'未找到'}:
  {guide:'有操作说明',partial:'说明不全',missing:'未找到'};
const guideURL=c=>'#scenes/'+guideGroups[c.group].area+'/'+c.id;
const guideDoc=i=>'https://infron.ai/docs/'+D.guides.docs[i].path;
const sceneSources=[['','用户问题 · '+Object.keys(faq).length]];
if(D.guides){
  for(const [id,name] of Object.entries(guideAreas)){
    const count=D.guides.cases.filter(c=>guideGroups[c.group].area===id).length;
    sceneSources.push([id,name+' · '+count]);
  }
}
if(D.coverageRun?.audit)sceneSources.push(['consistency','文档一致性 · '+D.coverageRun.audit.cases.length]);

const scenePath=(area,byRole)=>'#scenes'+(byRole?'/roles':'')+(area?'/'+area:'');
function sceneViews(area='',byRole=false){
  const tab=(roles,label,name)=>link(scenePath(area,roles),icon(name,16)+label,'',byRole===roles?'aria-current="page"':'');
  return `<div class="scene-views">
    <nav class="explore-switch" aria-label="测试场景视图">${tab(false,'场景分类','grid')}${tab(true,'角色分类','users')}</nav>
    ${sceneSources.length>1?select('scene-source','用例范围',sceneSources,area):''}</div>`;
}
// Guide cases inherit the role of their feature. Keep their original evidence links.
function guideRoleRows(area){
  if(area==='consistency')return D.coverageRun.audit.cases.map(c=>({...c,topic:docCategories[c.id],link:docBase+'/'+c.id}));
  return D.guides.cases.filter(c=>guideGroups[c.group].area===area).map(c=>{
    const group=guideGroups[c.group];
    return {...c,role:group.role,topic:group.name,link:guideURL(c)};
  });
}
function taskGuides(id){
  const related=D.guides?.cases.filter(c=>c.task===id||id==='API02'&&c.group==='presets');
  if(!related?.length)return '';
  return `<details class="panel task-fold guide-related"><summary>${id==='API02'?'Preset 功能与排障':'功能与排障'}用例 · ${related.length}</summary>
    <div>${related.map(c=>link(guideURL(c),marker(c)+esc(c.question)+icon('right',14),'faq-link')).join('')}</div></details>`;
}
function guideDetails(c,open){
  const g=guideGroups[c.group],error=g.area==='errors';
  const status=guideLabels(g.area)[c.status];
  const docs=c.refs.map(i=>{
    const d=D.guides.docs[i];
    const name=d.title==='Overview'?d.path.split('/').at(-2)+' · '+d.title:d.title;
    return ext(guideDoc(i),name);
  }).join(' ');
  const probe=D.coverageRun?.probes?.[c.id];
  const detail=probe?`<p><b>目录实测</b>　${esc(probe.measure)}　<strong>${probe.count}</strong>。${esc(probe.limit)}</p>
    <small>${esc(probe.source)} · ${esc(time(probe.at))}</small>`:'';
  const proof=D.coverageRun?.related?.[c.id];
  const related=proof&&D.faqRun?.rows[proof.task]?link('#task/'+proof.task+'/check/'+proof.step,'关联实测 · '+esc(proof.label),'inline'):'';
  const sample=c.observed?`<div><dt>已有观察</dt><dd>${esc(c.observed)}</dd></div>`:'';
  return `<details class="taskrow guide-case" data-guide-case="${c.id}" ${open?'open':''}>
    <summary class="faq-link">${marker(c)}<span class="faq-question">${esc(c.question)}</span>
      <small class="doc-grade" data-grade="${c.status}">${status}</small>${icon('down',15)}</summary>
    <div class="guide-body">
      <p><b>文档核验</b>　${esc(c.note)}</p>
      <div class="guide-sources">${docs}</div>
      <small>检索词 <code>${esc(c.query)}</code> · 正文命中 ${c.hits.length} 页 · ${esc(g.role)} · ${esc(g.path)}</small>
      ${detail}<div class="flexline">${related}${freshLink(c.id)}</div>
      ${guidePlayback(c)}
      <dl><div><dt>准备</dt><dd>${esc(g.setup)}</dd></div>
        <div><dt>${error?'建议排查':'测试步骤'}</dt><dd>${esc(c.action)}</dd></div>
        <div><dt>验收条件</dt><dd>${esc(c.expect)}</dd></div>
        <div><dt>恢复与取证</dt><dd>${esc(g.restore)}</dd></div>${sample}</dl>
      <div class="flexline">${c.task?link('#task/'+c.task,'关联问题 · '+esc(c.task),'inline'):''}
      ${link(guideURL(c),'定位此用例','inline')}
      ${c.group==='presets'||c.task==='API02'?link('#task/API02/check','预设实测与选路记录','inline'):''}</div>
    </div></details>`;
}
function guidePage(area){
  const error=area==='errors',t=D.guides;
  const statuses=Object.entries(guideLabels(area));
  return `<div class="directory-top"><h1>测试场景</h1><div class="guide-filter">
    <label class="search">${icon('search',17)}<input type="search" id="guide-search" aria-label="搜索功能或错误码" placeholder="${error?'错误码、消息或处理步骤':'功能、用例或文档名称'}"></label>
    ${select('guide-filter','按文档核验结果筛选',[['','全部文档结果'],['gap',D.currentRound?'指定页未命中':'缺少完整说明'],...statuses],'')}
    <button type="button" class="text-btn" id="guide-reset">重置</button></div></div>
    ${sceneViews(area)}
    <div class="guide-method"><details><summary>文档核验 · ${esc(time(t.checked).split(' ')[0])} · ${t.docs.length} 页 ${error&&!D.currentRound?'· Logs 与错误码表均为 '+t.logCodes.length+' 项':''} ${icon('down',14)}</summary>
    ${D.currentRound?`<p>逐页下载${ext('https://infron.ai/docs/llms.txt','文档索引')}中的 Markdown，核对标题并查找各用例的检索词。命中位置只用于查找原文，功能验收另行记录。</p>`:`<p>核对${ext('https://infron.ai/docs/llms.txt','官方文档索引')}和全文。${error?'同时比对 Logs 中的 Error Code、'+ext('https://infron.ai/docs/llm-apis/api-guides/errors-code','错误码表')+'和项目回执。状态码与具体报错分开计数。':'将界面入口、功能与指南中的字段和操作逐项比对。'}
    说明能直接指导${error?'处理此错误':'完成核心操作'}才记为「${statuses[0][1]}」。仅有定义、操作不完整或界面不一致时列为「${statuses[1][1]}」。未找到指本次公开资料范围。命中页数按检索词匹配，只用于辅助定位。</p>
    <p>${t.docs.filter(d=>d.http===200&&d.matchedTitle).length} 个文档地址返回 HTTP 200，Markdown 标题与索引一致。文档结论与功能实测分开记录。下方步骤是测试计划，仅把有证据的部分列为已有观察。</p>`}</details>
    <div class="flexline">${D.catalog_book?download('gw/'+D.catalog_book,'场景手册'):''}${download('gw/infron-guides.json','JSON')}</div></div>
    <div class="catalog guide-layout"><aside class="rail panel" aria-label="功能分类" id="guide-groups"></aside>
      <div class="scene-stack" id="guide-list"></div></div>`;
}
function mountGuides(area,part){
  const q=$('#guide-search'),status=$('#guide-filter'),side=$('#guide-groups'),list=$('#guide-list');
  if(D.coverageRun&&!D.currentRound)mountGuideReplays(list);
  const groups=D.guides.groups.filter(g=>g.area===area);
  const items=D.guides.cases.filter(c=>guideGroups[c.group].area===area);
  const entry=items.find(c=>c.id===part);
  let selected=entry?.group||groups.find(g=>g.id===part)?.id||'';
  const labels=guideLabels(area);
  const words=new Map(items.map(c=>[c.id,[c.id,c.task,c.question,c.query,c.note,c.observed,c.action,c.expect,
    guideGroups[c.group].name,...c.refs.map(i=>D.guides.docs[i].title)].join(' ').toLowerCase()]));
  const draw=(open='')=>{
    const needles=q.value.trim().toLowerCase().split(/\s+/);
    const visible=items.filter(c=>(!status.value||(status.value==='gap'?c.status!=='guide':c.status===status.value))&&
      needles.every(word=>words.get(c.id).includes(word)));
    const subset=visible.filter(c=>!selected||selected===c.group);
    const lines=groups.map(g=>[g,visible.filter(c=>c.group===g.id)]);
    const rail=(id,name,n)=>`<button class="rail-item" type="button" data-guide-group="${id}" aria-pressed="${id===selected}"><span>${esc(name)}</span><small>${n}</small></button>`;
    side.innerHTML=rail('','全部分类',visible.length)+lines.map(([g,a])=>rail(g.id,g.name,a.length)).join('');
    const counts=Object.entries(labels).map(([k,v])=>`<span class="doc-grade" data-grade="${k}">${v} ${subset.filter(c=>c.status===k).length}</span>`).join('');
    list.innerHTML=`<div class="guide-counts" role="status"><b>${subset.length} 个用例</b>${counts}<small>文档核验 · 功能实测另计</small></div>`+
      (lines.filter(([g,a])=>a.length&&(!selected||selected===g.id)).map(([g,a])=>`<section class="scene-card panel"><header><h2>${esc(g.name)}</h2>
      <span>${a.length} 项</span></header>${a.map(c=>guideDetails(c,c.id===open)).join('')}</section>`).join('')||'<div class="empty panel">未找到匹配的用例，试试切换分类或重置。</div>');
  };
  const setURL=()=>replaceReportUrl('#scenes/'+area+(selected?'/'+selected:''));
  side.addEventListener('click',e=>{
    const target=e.target.closest('[data-guide-group]');
    if(!target)return;
    selected=target.dataset.guideGroup;
    setURL();draw();
    const active=$('[aria-pressed=true]',side);
    active.focus({preventScroll:true});active.scrollIntoView({block:'nearest',inline:'nearest'});
  });
  q.addEventListener('input',()=>{setURL();draw()});
  status.addEventListener('change',()=>{setURL();draw()});
  $('#guide-reset').onclick=()=>{q.value=status.value=selected='';setURL();draw();q.focus()};
  draw(entry?.id);
  if(entry){
    const active=$('.guide-case[open]',list);
    active?.scrollIntoView({block:'start'});
    if(active&&D.coverageRun)active.dispatchEvent(new Event('toggle'));
  }
}

