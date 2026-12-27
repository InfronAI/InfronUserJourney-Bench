const matches=(s)=>!filters.term||s.toLowerCase().includes(filters.term.trim().toLowerCase());
function taskMatch(t){
  const p=people[t.role],s=sceneOf(t.id);
  return (!filters.who||t.role===filters.who)&&(!filters.phase||t.phase===filters.phase)&&(!filters.status||t.outcome===filters.status)&&
    matches([t.title,t.id,t.goal,t.via,t.path,p.actor,p.name,s.name,...t.criteria].join(' '));
}
function probeMatch(t){return matches([t.id,t.title,t.goal,t.role,t.url].join(' '));}
function roleFilter(){
  return dropdown('who','按角色筛选',[['','全部角色'],...D.roles.map(p=>[p.id,p.name+' · '+p.actor])],filters.who);
}
function phaseFilter(){
  return dropdown('phase','按访问阶段筛选',[['','全部访问阶段'],...Object.entries(phase)],filters.phase);
}
function scenesFilter(){
  return dropdown('scene','按场景筛选',[['','全部场景'],...D.scenarios.map(s=>[s.id,s.name])],filters.scene);
}
function checklist(t){
  return `<div class="criteria"><h4>完成条件 <small>${isOR?'实测记录':'初测记录'}</small></h4>${t.criteria.map((c,i)=>{
    const r=t.results[i];
    if(!r)return `<div class="condition unknown"><i>${icon('info',14)}</i><span>${esc(c)}</span><small>${t.outcome==='pending'?'待测':'未核对'}</small></div>`;
    return `<a href="${stepPath(t.id,Math.abs(r))}" class="condition ${r>0?'good':'bad'}"><i>${icon(r>0?'check':'x',14)}</i><span>${esc(c)}</span><small>${r>0?'满足':'未满足'} · 第 ${Math.abs(r)} 步 ${icon('right',13)}</small></a>`;
  }).join('')}</div>`;
}
function expanded(t){
  const p=people[t.role];
  return `<div class="task-expand"><div class="detail-cols"><div>
    <h4>${esc(p.actor)} · ${esc(p.name)}</h4><p>${esc(p.context)}${esc(p.style)}</p>
    <h4>本次从哪里开始</h4><p>${esc(t.via)} · ${device(t)}</p>${t.steps.length?`<code class="path">${esc(t.path)}</code>`:'<small>尚未进入任务页面</small>'}
    ${t.prior?`<p class="prior"><a href="#task/${t.prior}">上次任务 ${t.prior} ${icon('right',13)}</a> ${esc(t.memory)}</p>`:''}
    </div>${checklist(t)}</div>
    <p class="review"><strong>${reviewName}</strong> ${esc(t.review)}</p>
    <div class="flex links">${t.movie||t.steps.length?timeTag(t):''}${t.steps.length?`<a href="${stepPath(t.id,1)}">${icon('pic',16)} ${evidenceName} · ${t.steps.length} 步</a>`:''} ${subtaskLink(t)}
    <a href="#task/${t.id}">完整任务与记录 ${icon('right',15)}</a></div></div>`;
}
function row(t){
  const p=people[t.role];
  return `<article class="task-row" id="row-${t.id}">
    <div class="task-core">
      <button class="task-title" data-act="expand" data-id="${t.id}" aria-expanded="false" aria-controls="more-${t.id}">
        ${icon('right',17)}<span><span class="row-top"><em>${t.id}</em><strong>${esc(t.title)}</strong></span>
        <span class="task-goal">${esc(t.goal)}</span></span>
      </button>
      <div class="row-role">${roleName(p)}</div>
      <div class="row-phase">${phase[t.phase]}<small>${device(t)}</small></div>
      ${mark(t)}<div class="action">${timeTag(t)}</div>
    </div><div id="more-${t.id}" hidden></div></article>`;
}
function probeRow(t){
  return `<article class="task-row probe-row"><div class="task-core">
    <a class="task-title" href="#probe/${t.id}">${icon('right',17)}<span><span class="row-top"><em>${t.id}</em><strong>${esc(t.title)}</strong></span>
    <span class="task-goal">${esc(t.goal)}</span></span></a><div class="row-role">${esc(t.role)}</div>
    <span class="row-phase">${t.runs.length} 条记录</span>
    <a class="btn" href="#probe/${t.id}">查看证据 ${icon('right',15)}</a></div></article>`;
}
function renderScenes(){
  const isTasks=mode==='tasks',count=D.probes.length;
  const tabs=!count?'':`<div class="switch" aria-label="任务类别"><a href="#scenes" ${isTasks?'aria-current="page"':''}>角色任务 <b>${D.tasks.length}</b></a><a href="#checks" ${isTasks?'':'aria-current="page"'}>专项检查 <b>${count}</b></a></div>`;
  app.innerHTML=head(D.product+' 测试场景',isTasks?`${D.scenarios.length} 个场景 · ${D.roles.length} 个模拟角色 · ${D.tasks.length} 项任务 · ${filmTasks.length} 段录像${isOR&&D.stats.outcomes.blocked?' · '+D.stats.outcomes.blocked+' 项条件受限':''}${D.stats.outcomes.pending?' · '+D.stats.outcomes.pending+' 项待测':''}`:'检查公开页面上的具体交互。历史批次按脚本和外部提交分别保留。',`<div class="head-tools">${experiment()}${tabs}</div>`)+`
  <div class="scenario-layout">
    <aside class="rail panel" aria-label="切换场景" id="rail"></aside>
    <section class="scenario-body" aria-label="任务列表">
    <div id="scene-intro"></div>
    <div class="filters">${queryBox(isTasks?'搜索全部任务、角色或编号':'搜索检查项、角色或编号',filters.term)}
    ${isTasks?roleFilter()+phaseFilter()+dropdown('status','按任务结果筛选',[['','全部结果'],...Object.entries(D.outcomes).filter(([k])=>D.tasks.some(t=>t.outcome===k))],filters.status):''}${btn('reset',icon('reset',16)+' 重置','text-btn')}</div>
    <div id="rows"></div></section>
  </div>`;
  refreshScenes();
}
function refreshScenes(){
  const isTasks=mode==='tasks',href=isTasks?'#scenes/':'#checks/',match=isTasks?taskMatch:probeMatch,library=isTasks?tasks:probes;
  const groups=D.scenarios.filter(s=>s[mode].length),active=scenes[scene];
  const getItems=s=>s[mode].map(k=>library[k]).filter(match);
  const count=groups.reduce((a,s)=>a+getItems(s).length,0);
  const rail=(id,name,symbol,n)=>`<a href="${href}${id}" class="rail-link" ${scene===id?'aria-current="page"':''}>
    ${icon(symbol,18)}<span>${esc(name)}</span><b>${n}</b></a>`;
  $('#rail').innerHTML=`<h2>按场景查看</h2>${dropdown('scene-pick','选择场景',[['all',(isTasks?'全部任务':'全部检查')+'（'+count+'）'],...groups.map(g=>[g.id,g.name+'（'+getItems(g).length+'）'])],scene)}<div class="rail-items">${rail('all',isTasks?'全部任务':'全部检查','grid',count)}
    ${groups.map(s=>rail(s.id,s.name,s.icon,getItems(s).length)).join('')}</div>`;
  const items=active?getItems(active):groups.flatMap(getItems);
  $('#scene-intro').innerHTML=`<div class="intro"><div><h2>${esc(active?.name||(isTasks?'全部任务':'全部专项检查'))}<span class="count">${items.length}</span></h2>
    <p>${esc(active?.story||(isTasks?'按场景分组查看所有任务。':'按场景查看所有专项检查。'))}</p></div>
    ${isTasks&&items.length?`<div class="scene-counts">${new Set(items.map(t=>t.role)).size} 个角色 · ${items.filter(t=>t.movie).length} 段录像</div>`:''}</div>`;
  let html='';
  for(const s of active?[active]:groups){
    const list=getItems(s);
    if(!list.length)continue;
    html+=`<div class="group">${active?'':`<a class="subgroup" href="${href}${s.id}">${icon(s.icon,17)}${esc(s.name)} <span>${list.length}</span>${icon('right',14)}</a>`}
      <div class="panel task-table ${isTasks?'':'probe-table'}">
      <div class="task-head task-core"><span>${isTasks?'任务与目标':'检查项与目标'}</span><span>测试角色</span>
      ${isTasks?'<span>访问阶段</span><span>任务结果</span><span>操作证据</span>':'<span>历史运行</span><span>证据</span>'}</div>
      ${list.map(isTasks?row:probeRow).join('')}</div></div>`;
  }
  $('#rows').innerHTML=html||noResults();
}
function probeDetail(t){
  app.innerHTML=`<a class="crumb" href="#checks/${sceneOf(t.id).id}">${icon('back')}${esc(sceneOf(t.id).name)}</a>
    ${head(esc(t.title),esc(t.id+' · '+t.role))}
    <article class="panel padded"><h3>检查目标</h3><p>${esc(t.goal)}</p><code class="path">${esc(t.url)}</code></article>
    <p class="explain">以下是历史运行的步骤记录和末帧截图。历史批次没有连续录像，答案通过不代表已验证操作。</p>
    ${t.runs.map((r,n)=>`<section class="panel padded separated">
    <h2>${r.source==='live-web-agent'?'外部提交':'浏览器脚本'} <small>${when(r.started_utc)} · ${r.evaluation.passed_assertions} / ${r.evaluation.total_assertions} 项断言符合</small></h2>
    <div class="probe-columns"><ol class="proof-list">${r.steps.map(s=>`<li><time>${clock(s.ms||0)}</time>${esc(s.detail||s.action)}</li>`).join('')}</ol>
    ${r.screenshot_rel?`<a class="snapshot" href="${esc(r.screenshot_rel)}" target="_blank" rel="noopener"><img alt="末帧截图，打开原图" src="${esc(r.screenshot_rel)}"></a>`:''}</div>
    <details><summary>结构化日志</summary>${jsonView(r)}</details></section>`).join('')}
    <a class="crumb" href="batches.html#explorer">打开原批次看板 ${icon('right')}</a>`;
}
