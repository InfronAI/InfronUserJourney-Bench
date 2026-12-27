// One catalog entry per task. Each subject keeps its own batch, timestamp and evidence.
function journalGroup(t,rows){
  const latest=rows[0],mixed=rows.some(r=>r.batch!==latest.batch);
  return {key:t.id+'/'+latest.batch,t,scene:scenes[t.scene],
    label:mixed?'各对象最近记录':latest.label,rows,stamp:Date.parse(latest.at)||0};
}
function journalIndex(){
  const index=[];
  for(const t of C.tasks){
    const rows=experimentRows(t).map(r=>({...r,name:subjectName(r.site)}));
    if(rows.length)index.push(journalGroup(t,rows));
  }
  const order=new Map(C.scenes.map((scene,i)=>[scene.id,i]));
  return index.sort((a,b)=>order.get(a.scene.id)-order.get(b.scene.id)||
    b.stamp-a.stamp||a.t.id.localeCompare(b.t.id));
}
const journal=journalIndex();
// A reproduced error can be fully evidenced. Count the recording once in either case.
const hasIssue=r=>!!r.media.incident||r.status!=='done'||[...r.marks].some(mark=>mark!=='+');
const maxIssues=Math.max(0,...journal.map(g=>g.rows.filter(hasIssue).length));
const journalResults=[['','全部结果'],['issues','只看有问题'],['errors','发生调用异常'],['met','全部满足']];
const isExploration=result=>result==='explore'||result.startsWith('explore-');
const journalSources=[['explore',D.regression?'走查全部':'连续探索'],...(D.regression?[['explore-issues','走查 · 有问题或受限'],['explore-errors','走查 · 请求未达标'],['explore-gaps','走查 · 验证受限'],['explore-calls','走查 · 有真实请求'],...(D.regression.teamEvidence?[['explore-team','走查 · 团队与支付']]:[])]:[]),['retest','功能核验'],['live','有平台证据'],['filmed','现场调用录像'],['console','后台只读']];
const unmetCounts=[...new Set(Object.values(D.regression?.rows||{}).filter(r=>r.recorded&&r.unmet.length).map(r=>r.unmet.length))].sort((a,b)=>a-b)
  .map(n=>['explore-count-'+n,n+' 笔请求未达标']);
const issueCounts=Array.from({length:maxIssues},(_,i)=>['issues-'+(i+1),'有问题 '+(i+1)+' 次']);
const resultRoutes=new Set([...journalResults,...issueCounts,...unmetCounts,...journalSources].map(([id])=>id).filter(Boolean));
function matchesResult(r,result){
  if(!result)return true;
  if(isExploration(result)){
    if(!r.media.metrics)return false;
    if(result==='explore')return true;
    const row=D.regression.rows[r.id];
    if(result.startsWith('explore-count-'))return row.unmet.length===Number(result.slice(14));
    if(result==='explore-team')return !!row.teamChecks?.length;
    if(result==='explore-calls')return !!row.requests.length;
    if(result==='explore-errors')return !!row.unmet.length;
    if(result==='explore-gaps')return row.constrained;
    return row.unmet.length||row.partial.length||row.constrained;
  }
  if(result==='retest')return !!r.media.verification;
  if(result==='live')return !!r.media.measurements;
  if(result==='filmed')return !!r.media.measurements?.newCalls.length;
  if(result==='console')return r.media.label==='后台只读';
  if(result==='errors')return !!r.media.incident;
  return result==='met'?!hasIssue(r):hasIssue(r);
}
function journalScope(scope){
  return Object.hasOwn(tasks,scope)||Object.hasOwn(scenes,scope)||Object.hasOwn(topicById,scope)?scope:'';
}
function recordsPage(scope,result=''){
  const chosen=journalScope(scope);
  const reviewing=isExploration(result);
  const choices=[['','全部问题分类'],...recordTopics.filter(s=>s.tasks.some(id=>explorationFor(id)||D.runs[id])).map(s=>[s.id,s.name])];
  if(Object.hasOwn(scenes,chosen))choices.splice(1,0,[chosen,scenes[chosen].name]);
  if(Object.hasOwn(tasks,chosen))choices.splice(1,0,[chosen,'测试项 '+chosen]);
  const subjects=[...new Set(journal.flatMap(group=>group.rows.map(r=>r.name)))];
  return `<div class="directory-top"><h1>测试记录</h1>
    <div class="journal-search">
      <label class="search">${icon('search',18)}<input type="search" id="journal-query" placeholder="搜索测试项、对象或请求编号" aria-label="搜索测试记录"></label>
      <button class="btn" id="journal-options" aria-expanded="${!!chosen||!!result&&result!=='explore'}">${icon('list',15)}筛选</button>
      ${select('journal-scene','筛选问题分类',choices,chosen)}
      ${select('journal-subject','筛选测试对象',[['','全部对象'],...subjects.map(v=>[v,v])],'')}
      <select id="journal-result" aria-label="筛选测试结果、问题次数或来源">
        ${reviewing?`${opt(journalSources.filter(([k])=>isExploration(k)),result)}
          ${unmetCounts.length?`<optgroup label="走查未达标的直接请求数">${opt(unmetCounts,result)}</optgroup>`:''}`:
          `${opt(journalResults,result)}
          ${issueCounts.length?`<optgroup label="同一测试项的问题次数">${opt(issueCounts,result)}</optgroup>`:''}
          <optgroup label="记录来源">${opt(journalSources.filter(([k])=>!isExploration(k)),result)}</optgroup>`}
      </select>
      <button data-clear-journal class="text-btn" aria-label="重置记录筛选">${icon('reset',15)}重置</button>
    </div></div>
    <nav class="explore-switch" aria-label="记录类型">
      ${D.faqRun?link('#records/faq','问题核验 · '+Object.keys(faq).length):''}
      ${link('#records/explore',(D.regression?'走查录像 · ':'连续探索 · ')+explorations.length,'',isExploration(result)?'aria-current="true"':'')}
      ${link('#records/all',(D.regression?'上次核验 · ':'功能核验 · ')+journal.length,'',isExploration(result)?'':'aria-current="true"')}
          ${D.regression&&isExploration(result)?link('gw/Infron-Regression-120.xlsx',icon('download',14)+'回归明细','inline','download'):''}
    </nav>
    <div class="journal">
      <section class="panel journal-catalog" aria-label="实验列表">
        <header><b id="journal-count" role="status"></b>
          <small id="journal-rule" hidden>调用异常、未满足或待复核的记录，每条计 1 次</small>
        </header>
        <div id="journal-list"></div>
      </section>
      <section class="panel journal-preview" aria-label="实验详情" tabindex="-1"></section>
    </div>`;
}
function journalFilter(){
  return {
    scope:$('#journal-scene').value,
    query:$('#journal-query').value.trim().toLowerCase().split(/\s+/),
    name:$('#journal-subject').value,
    result:$('#journal-result').value,
  };
}
function matchesQuery(f,t,scene,label,r){
  const fresh=r.media.metrics&&D.regression?.rows[t.id];
  const hay=[...(fresh?[fresh.status,...fresh.requests.flatMap(n=>{
    const e=D.regression.receipts[n];return [n,e.model,e.route,'HTTP '+e.http,e.label,e.status];
  }),...fresh.checks.map(c=>c.observation),...(fresh.teamChecks||[]).flatMap(key=>{const e=D.regression.teamEvidence[key];return [e.actor,e.title,e.observation]})]:[]),t.id,question(t.id),topicOf(t.id).name,t.title,scene.name,C.tracks[scene.track],label,r.label,r.name,r.method,r.media.incident,D.missions[t.id].question,
    ...(r.media.metrics?r.media.steps.flatMap(s=>[s.label,s.screen,s.page,s.result]):[]),
    ...Object.keys(r.media.requests||{}),...Object.values(r.media.requests||{}).map(x=>'HTTP '+x.http)].join(' ').toLowerCase();
  return f.query.every(word=>hay.includes(word));
}
function matchingExperiments(f){
  const count=f.result.startsWith('issues-')?Number(f.result.slice(7)):0;
  const entries=isExploration(f.result)?explorationGroups():journal;
  return entries.flatMap(({t,scene,label,rows})=>{
    if(f.scope&&f.scope!==t.id&&f.scope!==t.scene&&f.scope!==topicOf(t.id).id)return [];
    const matches=rows.filter(r=>(!f.name||r.name===f.name)&&matchesQuery(f,t,scene,label,r)
      &&matchesResult(r,f.result));
    if(!matches.length||count&&matches.length!==count)return [];
    return [journalGroup(t,matches)];
  });
}
function explorationGroups(){
  return explorations.map(m=>{
    const t=tasks[m.task],prior=journal.find(g=>g.t.id===m.task)?.rows.find(r=>r.site===m.product);
    const row=D.regression?.rows[t.id];
    return journalGroup(t,[{id:t.id,site:m.product,name:subjectName(m.product),batch:m.actor.id,
      actor:m.actor.agent,key:m.actor.id+'-'+m.product,at:m.began,method:m.mode,label:row?.status||m.label,
      note:m.observation,limits:m.limit,status:'review',verdict:'已探索',marks:null,media:m,
      reference:prior?recordPath(prior):null,receipts:Object.entries(prior?.media.requests||{}).flatMap(([id,request])=>
        request.steps.map(n=>({id,n,screen:prior.media.steps[n-1].screen})))}]);
  });
}
function journalPath(scope,result,group,row=group?.rows[0]){
  const base='#records'+(result?'/'+result:'');
  return group?base+'/'+(scope||'all')+'/'+group.t.id+'/'+row.batch+'/'+row.site:base+(scope?'/'+scope:!result?'/all':'');
}
function journalItem(group,scope,result){
  const {t,rows,stamp}=group,films=rows.length;
  const singleTask=scope===t.id;
  const failures=rows[0].media.metrics&&D.regression?.rows[t.id]?.unmet.length;
  const summary=rows.length>1?rows.length+' 个对象':rows[0].name;
  const line=singleTask?rows.map(r=>r.name).join(' · '):(rows.length===1&&rows[0].media.measurements?rows[0].method:group.label)+' · '+summary;
  const when=stamp?time(stamp):'';
  return `<a href="${esc(journalPath(scope,result,group))}" class="journal-item" data-experiment="${esc(group.key)}">
    <span class="journal-title">${singleTask?'':marker(t)}<b>${esc(singleTask?group.label:question(t.id))}</b>${icon('right',14)}</span>
    <span class="journal-line"><span>${esc(line)}</span>
      ${failures?`<span class="issue-count">${failures} 笔未达标</span>`:result.startsWith('issues')?`<span class="issue-count">${films} 次有问题</span>`:`<span class="film-count">${icon('video',14)}${films} 段</span>`}
      ${stamp?`<time title="${when} 北京时间" datetime="${new Date(stamp).toISOString()}">${when.slice(5)}</time>`:''}</span>
  </a>`;
}
function journalList(groups,scope,active=groups.length?topicOf(groups[0].t.id).id:'',searching=false,result=''){
  const sections=new Map();
  for(const group of groups){
    const topic=topicOf(group.t.id);
    if(!sections.has(topic))sections.set(topic,[]);
    sections.get(topic).push(group);
  }
  return topics.filter(group=>sections.has(group)).map(group=>[group,sections.get(group)]).map(([scene,items])=>`<details class="journal-scene" data-journal-scene="${scene.id}" ${searching||scene.id===active?'open':''}>
    <summary>${icon(scene.icon,16)}<b>${esc(scene.name)}</b><small>${items.length} 项</small>${icon('down',15)}</summary>
    ${items.map(group=>journalItem(group,scope,result)).join('')}
  </details>`).join('');
}
function journalCriteria(t,r){
  if(!r.marks)return '';
  return `<ol class="journal-criteria">${[...r.marks].map((m,i)=>{
    const ref=Math.abs(r.media?.refs?.[i]||0);
    return `<li><div><span class="${m==='+'?'met':''}">${esc(findingLabels[m])}</span>${esc(t.criteria[i])}
      ${ref?btn('landmark','第 '+ref+' 步 '+icon('play',11),'text-btn',`data-seek="${ref}"`):''}</div></li>`;
  }).join('')}</ol>`;
}
function journalAdvice(t,r){
  const issues=r.media.friction||[];
  return `<details class="journal-advice" open><summary>改进建议${issues.length>1?' · '+issues.length:''}</summary>
    ${issues.map(item=>`<article>${btn('landmark',icon('play',13)+'第 '+item.step+' 步 · '+clock(r.media.steps[item.step-1].ms),'text-btn',`data-seek="${item.step}"`)}
      <p>${esc(item.detail)}</p><p><b>建议</b>　${esc(item.fix)}</p></article>`).join('')}
    ${r.media.fix?`<p>${esc(r.media.fix)}</p>`:''}
    ${!r.media.actor&&D.findings[t.id]?.test?`<p><b>验收</b>　${esc(D.findings[t.id].test)}</p>`:''}
  </details>`;
}
function journalReceipts(film){
  if(!film.requests)return '';
  const budget=film.product===D.qaEvidence?.subject&&D.qaEvidence.budget;
  return `<section class="journal-receipts" aria-label="请求与费用">
    <h3>请求与费用</h3>
    ${Object.entries(film.requests).map(([id,call])=>`<div data-receipt="${esc(id)}">
      <b>${esc(id)}</b><span>HTTP ${esc(call.http)}</span>
      <span class="${call.status==='通过'?'':'attention'}">${esc(call.status)}</span>
      <span>$${esc(call.costUsd)}</span>
      <div>${call.steps.map(n=>btn('landmark',icon('play',12)+'第 '+n+' 步','text-btn',
        `data-seek="${n}" title="${esc(film.steps[n-1].label)}"`)).join('')}</div>
    </div>`).join('')}
    ${Number(budget?.unattributedUsd)>0?`<details class="budget-note">
      <summary>同期账户余额另减少 $${esc(budget.unattributedUsd)}，原因待核</summary>
      <p>该批次 ${budget.matchedLogs} 笔调用按日志合计 $${esc(budget.spentUsd)}，账户余额共减少 $${esc(budget.balanceChangeUsd)}。差额没有与该批请求匹配，单独列示。</p>
      ${download('gw/'+D.api_evidence.book,'下载逐笔对账表')}
    </details>`:''}
  </section>`;
}
function journalVerification(film){
  const v=film.verification;
  if(!v)return '';
  return `<details class="journal-verification"><summary>七步核验</summary>
    <ol>${v.steps.map((s,i)=>`<li><div><strong>${i+1}　${esc(s.name)}</strong>
      <small class="${['部分','受限'].includes(s.source)?'attention':''}">${esc(s.source)}</small>
      ${s.step?btn('landmark','录像第 '+s.step+' 步 '+icon('play',11),'text-btn',`data-seek="${s.step}"`):''}
      </div><p>${esc(s.result)}</p></li>`).join('')}</ol></details>`;
}
function journalPreview(group,r,position){
  const {t,rows}=group,film=r.media;
  if(film.metrics)return explorationPreview(group,r,position);
  const stamp=r.at?time(r.at)+' 北京时间':'未记录时间';
  const actors=rows.map(item=>{
    const name=sites.includes(item.site)?product(item.site):esc(item.name);
    if(rows.length===1)return `<b data-single-subject="${esc(item.site)}">${name}</b>`;
    return `<button data-subject="${esc(item.site)}" aria-pressed="${item===r}">${name}</button>`;
  }).join('');
  return `<div class="record-detail journal-detail">
    <button type="button" data-journal-back class="text-btn">${icon('left',16)}返回测试记录</button>
    <div class="journal-meta"><span>实验详情　/　${esc(topicOf(t.id).name)}</span><div class="flexline">${compareLink(t,r)}${link('#task/'+t.id,'查看测试项'+icon('right',14),'inline')}</div></div>
    <h2>${marker(t)} ${esc(question(t.id))}</h2>
    <p class="experiment-info">${esc(r.label)} · ${esc(stamp)}</p>
    ${explorationFor(t.id)?clip(explorationFor(t.id),0,'查看连续探索 · '+clock(explorationFor(t.id).duration),'inline'):''}
    <div class="subjects" role="group" aria-label="此测试项的对象">${actors}</div>
    <div class="journal-result">${experimentStatus(r)}${film.incident?`<span class="issue-count">${esc(film.incident)}</span>`:''}${film.verification?.steps.some(s=>['部分','受限'].includes(s.source))?'<span class="issue-count">流程待补证</span>':''}<span>${esc(r.method===r.label?'':r.method)}</span>
      ${film?`<button type="button" class="preview-steps" aria-label="查看操作步骤" data-show-steps>${icon('list',15)} ${film.steps.length} 步 · ${clock(film.duration)} ${icon('down',13)}</button>`:''}</div>
    ${sourceJumps(film)}
    ${player(film,position,true)}
    <div class="journal-notes">
      ${journalVerification(film)}
      ${journalReceipts(film)}
      ${journalAdvice(t,r)}
      <h3>核验结果</h3><p>${esc(r.note)}</p>
      ${journalCriteria(t,r)}
      <details><summary>核验范围与实验条件</summary>
        <p>${esc(r.limits)}</p><h4>任务目标</h4><p>${esc(t.goal)}</p>
        <h4>${role(t)} · ${phase(t)}</h4><p>${esc(film.captureNote||S.access[t.access])}</p>
        ${!r.marks?criteriaList(t.criteria):''}
        ${r.actor?`<p>${esc(r.actor)}</p>`:''}</details>
      <div class="flexline evidence-actions">
        <button class="text-btn" data-export="group" data-key="${esc(group.key)}">${icon('download',14)}本项记录 JSON</button>
        ${download('gw/'+film.movie,'录像 MP4')}
      </div>
    </div>
  </div>`;
}

function teamEvidence(row,batch){
  if(!row.teamChecks?.length)return '';
  const list=row.teamChecks.map(key=>batch.teamEvidence[key]);
  const roles=list.filter(e=>e.facts?.links);
  const matrix=roles.length===3?`<table class="access-grid">
    <caption>各角色的侧栏入口</caption>
    <thead><tr><th>入口</th>${roles.map(e=>`<th scope="col">${esc(e.actor)}</th>`).join('')}</tr></thead>
    <tbody>${[['team/members','成员'],['apiKeys','密钥'],['logs','日志'],['activity','用量'],['credits','账单'],['budgets','预算'],['team/settings','团队设置'],['team/notifications','通知']].map(([id,label])=>
      `<tr><th scope="row">${label}</th>${roles.map(e=>`<td>${e.facts.links.includes(id)?(id==='budgets'&&e.actor==='Billing manager'?'只读':'可见'):'未显示'}</td>`).join('')}</tr>`).join('')}</tbody>
    </table>`:'';
  return `<details class="team-evidence" open><summary>隔离团队实测 · ${list.length} 条</summary>
    ${D.faqRun?.dashboardRetry&&row.teamChecks.includes('auth-busy')?`<p>后续已完成撤权，隔离团队保留原月预算。${link('#task/G27/check','查看撤权复测','inline')}</p>`:''}
    <p>录像之外的操作，按北京时间排列。菜单可见范围仅反映界面权限。</p>${matrix}
    ${list.map(e=>`<article><header><b>${esc(e.title)}</b><small>${esc(e.actor)} · ${esc(time(e.at))}</small></header><p>${esc(e.observation)}</p>
      ${e.image?`<details><summary>查看脱敏截图</summary><a target="_blank" rel="noopener" href="gw/${esc(e.image)}"><img loading="lazy" alt="${esc(e.title)}" src="gw/${esc(e.image)}"></a></details>`:''}</article>`).join('')}
    </details>`;
}

function regressionDetails(id){
  const batch=D.regression,row=batch?.rows[id];
  if(!row)return '';
  const showCall=n=>{
    const e=batch.receipts[n],log=e.dashboard,usage=e.activity;
    const text=log.queriesUnsupported?'上游不支持 queries':e.answer??(e.rankIndices?'原文索引 '+e.rankIndices.join(' · '):e.textLength===0?'没有可见正文':'');
    return `<details class="regression-call" data-call="${esc(n)}">
      <summary><b>${esc(n)}</b> ${esc(e.model)} · HTTP ${e.http} · <span class="${e.pass?'':'attention'}">${esc(e.status)}</span> · $${esc(e.meteredUsd)}</summary>
      <p>${esc(e.label)} · ${esc(e.route)} · ${esc(time(e.at))} 北京时间</p>
      ${text?`<p class="regression-output">${esc(text)}</p>`:''}
      ${e.scores?'<p>分数　'+esc(e.scores.join(' · '))+'</p>':''}
      <div class="qa-checks">${Object.entries(e.checks||{}).map(([test,ok])=>`<span class="${ok?'':'attention'}">${ok?'✓':'×'} ${esc(test)}</span>`).join('')}</div>
      <div class="qa-checks">${[['上限',e.outputLimit],['推理',e.reasoning_tokens],['正文长度',e.textLength],['首段 ms',e.textMs],['总耗时 ms',e.elapsedMs],['结束原因',e.finish],['后台重试',log.fields['Retry Count']],['后台错误码',log.fields['Error Code']]].filter(([,v])=>v!=null&&v!=='-').map(([key,v])=>`<span>${key} ${esc(v)}</span>`).join('')}</div>
      <p>Logs · ${esc(log.fields.Provider||e.providerSeen)}　$${esc(log.fee)} · 编号和费用已核对</p>
      ${usage?`<p>Activity · ${esc(usage.n)} 次成功　${esc(usage.tokens)} token　$${esc(usage.cost)}</p>`:''}
      <a href="gw/${esc(log.image)}" target="_blank" rel="noopener"><img loading="lazy" alt="${esc(n)} 的后台日志详情，已脱敏" width="1440" height="900" src="gw/${esc(log.image)}"></a>
    </details>`;
  };
  return `<section class="regression-evidence" aria-label="走查功能证据">
    ${row.requests.length?`<h3>走查真实请求 · ${row.requests.length} 笔</h3>${row.requests.map(showCall).join('')}`:''}
    ${row.other.length?`<details><summary>交叉参考 · ${row.other.length} 笔</summary><p>下列回执不计入此项的直接请求。</p>${row.other.map(showCall).join('')}</details>`:''}
    ${teamEvidence(row,batch)}
    ${row.clientFrames?.length?`<details><summary>隔离客户端截图 · ${row.clientFrames.length} 张</summary>${row.clientFrames.map(f=>`<p>${esc(f.title)}</p><a target="_blank" rel="noopener" href="gw/${esc(f.path)}"><img alt="${esc(f.title)}" loading="lazy" src="gw/${esc(f.path)}"></a>`).join('')}</details>`:''}
    ${row.checks.length?`<details><summary>补充检查 · ${row.checks.length} 条</summary>
      ${row.checks.map(x=>`<div class="regression-check"><b>${esc(x.kind)}${x.parts.length?' · '+x.parts.filter(Boolean).length+'/'+x.parts.length:''}</b><p>${esc(x.observation)}</p></div>`).join('')}</details>`:''}
  </section>`;
}

function explorationPreview({t},r,position){
  const m=r.media,v=m.metrics;
  return `<div class="record-detail journal-detail exploration-detail">
    <button type="button" data-journal-back class="text-btn">${icon('left',16)}返回测试记录</button>
    <div class="journal-meta"><span>${role(t)}　/　${esc(topicOf(t.id).name)}</span>
      ${link('#task/'+t.id,'查看测试项'+icon('right',14),'inline')}</div>
    <h2>${marker(t)} ${esc(question(t.id))}</h2>
    <p class="mission-quote">${esc(D.missions[t.id].question)}</p>
    <div class="journal-result">
      <b data-single-subject="${esc(r.site)}">${esc(r.name)}</b><span>自动化走查</span>${D.regression?'<span>'+esc(r.label)+'</span>':''}<span>${clock(m.duration)}</span>
      <span>${v.pages} 个页面</span><span>${v.clicks} 次点击</span>${v.searches?'<span>'+v.searches+' 次搜索</span>':''}<span>${v.revisits} 次回访</span>
      <button type="button" class="preview-steps" aria-label="查看操作步骤" data-show-steps>${icon('list',15)} 逐步查看</button>
    </div>
    <div class="qa-jumps" role="group" aria-label="按探索进度定位">
      ${Object.entries(m.landmarks).map(([name,n])=>btn('landmark',esc(name),'qa-jump',`data-seek="${n}"`)).join('')}
    </div>
    ${player(m,position,true)}
    <div class="journal-notes">
      <h3>查到的结果</h3><p>${esc(m.observation)}</p>
      <p class="qa-limits">${esc(m.limit)}</p>
      ${regressionDetails(t.id)}
      ${r.receipts.length?`<div class="flexline"><b>同题历史回执</b>
        ${r.receipts.map(({id,n,screen})=>link(r.reference+'/'+n,icon('play',12)+esc(id)+' · '+esc(screen||'第 '+n+' 步'),'inline')).join('')}
      </div>`:''}
      ${journalAdvice(t,r)}
      <details><summary>访问路径 · 后台 ${v.dashboard} 页 · 文档 ${v.docs} 页${v.marketplace?' · 模型市场 '+v.marketplace+' 页':''}</summary>
        <p>${esc(time(m.began))} 北京时间 · ${esc(r.actor)} · ${esc(m.actor.browser)} · 自动化只读走查，路径预先规划。</p>
        <p>按访问路径去重，页内切换计点击。滚动、回访和来回切换标签页不增加页面数。个人信息与交易内容已遮挡。</p>
        <ol class="visit-path">${m.steps.map(s=>`<li>${btn('landmark',clock(s.ms)+'　'+esc(s.screen),'text-btn',`data-seek="${s.seq}"`)}
          <span>${esc(s.label)}</span></li>`).join('')}</ol>
      </details>
      <div class="flexline evidence-actions">
        ${r.reference?link(r.reference,'查看同题上次核验','inline'):''}
        ${download('gw/'+m.record,'本次探索 JSON')}${download('gw/'+m.movie,'录像 MP4')}
      </div>
    </div></div>`;
}

function clearJournalPreview(){
  onLeave();onLeave=()=>{};
  $('.journal-preview').replaceChildren();
}
function selectJournal(group,site,step,open=false,write=true){
  clearJournalPreview();
  const root=$('.journal'),preview=$('.journal-preview'),f=journalFilter();
  const row=group.rows.find(r=>r.site===site)||group.rows[0];
  const route=journalPath(f.scope,f.result,group,row);
  const position=Math.min(row.media.steps.length,Math.max(1,parseInt(step,10)||1));
  const active=$$('[data-experiment]').find(a=>a.dataset.experiment===group.key);
  $('#journal-list [aria-current]')?.removeAttribute('aria-current');
  active?.setAttribute('aria-current','true');
  root.dataset.selected=group.key;
  if(open)root.dataset.open='true';
  if(write)replaceReportUrl(route);
  preview.innerHTML=journalPreview(group,row,position);
  preview.scrollTop=0;
  startPlayer(row.media,position,false,!!step,route);
  if(open&&getComputedStyle($('[data-journal-back]')).display!=='none'){
    preview.focus({preventScroll:true});
    window.scrollTo({top:0,behavior:'instant'});
  }
}
function showJournal({id,batch,site,step,reset=false,initial=false}={}){
  if(reset){
    for(const el of $$('.journal-search input,.journal-search select')){
      el.value=el.id==='journal-result'&&isExploration(el.value)?'explore':'';
    }
  }
  const f=journalFilter(),groups=matchingExperiments(f);
  const exploring=isExploration(f.result);
  for(const tab of $$('.explore-switch a')){
    if(tab.hash===(exploring?'#records/explore':'#records/all'))tab.setAttribute('aria-current','true');
    else tab.removeAttribute('aria-current');
  }
  for(const option of $$('#journal-scene option')){
    option.hidden=exploring&&!!option.value&&!option.selected&&!explorations.some(v=>
      tasks[v.task].scene===option.value||topicOf(v.task).id===option.value||v.task===option.value);
  }
  const count=[f.scope,f.name,f.result!=='explore'&&f.result].filter(Boolean).length;
  $('#journal-options').innerHTML=icon('list',15)+'筛选'+(count?' · '+count:'');
  const root=$('.journal'),list=$('#journal-list');
  root.dataset.open='false';
  const films=groups.reduce((n,g)=>n+g.rows.length,0);
  $('#journal-count').textContent=groups.length+' 个测试项 · '+films+' 段录像';
  $('#journal-rule').hidden=!f.result.startsWith('issues');
  if(!initial)replaceReportUrl(journalPath(f.scope,f.result));
  const selected=groups.find(g=>g.t.id===id&&g.rows.some(r=>r.batch===batch&&(!site||r.site===site)));
  list.innerHTML=journalList(groups,f.scope,selected?topicOf(selected.t.id).id:undefined,f.query.some(Boolean)||!!f.name||!!f.result&&f.result!=='explore',f.result);
  list.scrollTop=0;
  root.classList.toggle('journal-empty',!groups.length);
  if(!groups.length){
    clearJournalPreview();
    delete root.dataset.selected;
    list.innerHTML=`<div class="empty"><h3>没有匹配的实验</h3><button class="btn" data-clear-journal>清除筛选</button></div>`;
    return;
  }
  if(id&&(!selected||site&&!selected.rows.some(r=>r.site===site))){
    clearJournalPreview();
    delete root.dataset.selected;
    $('.journal-preview').innerHTML=`<div class="empty"><h3>这条记录已移除</h3><button class="btn" data-clear-journal>查看现有记录</button></div>`;
    root.dataset.open='true';
    return;
  }
  const group=selected||groups[0];
  const explicit=!!selected||initial&&Object.hasOwn(tasks,f.scope);
  if(!explicit&&window.matchMedia?.('(max-width:810px)').matches){
    clearJournalPreview();
    delete root.dataset.selected;
    return;
  }
  selectJournal(group,site||selected?.rows.find(r=>r.batch===batch)?.site,step,explicit,false);
  if(selected)$('#journal-list [aria-current]')?.scrollIntoView({block:'nearest'});
}
function journalClick(e){
  if(e.target.closest('[data-show-steps]')){
    const timeline=$('.journal-preview .timeline');
    timeline.open=true;
    $('summary',timeline).focus({preventScroll:true});
    const active=$('[aria-current]',timeline);
    active?.scrollIntoView({block:'nearest'});
    return;
  }
  if(e.target.closest('#journal-options')){
    const button=$('#journal-options');
    button.setAttribute('aria-expanded',String(button.getAttribute('aria-expanded')!=='true'));
    return;
  }
  if(e.target.closest('[data-clear-journal]')){
    showJournal({reset:true});return;
  }
  const root=$('.journal');
  const item=e.target.closest('[data-experiment]'),button=e.target.closest('[data-subject]');
  if(item||button){
    if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
    e.preventDefault();
    const group=matchingExperiments(journalFilter()).find(g=>g.key===(item?.dataset.experiment||root.dataset.selected));
    if(item)root.dataset.offset=String(window.scrollY);
    selectJournal(group,button?.dataset.subject,null,true);
    if(button)$('.subjects [aria-pressed=true]').focus({preventScroll:true});
    return;
  }
  if(e.target.closest('[data-journal-back]')){
    root.dataset.open='false';
    clearJournalPreview();
    const f=journalFilter();
    replaceReportUrl(journalPath(f.scope,f.result));
    window.scrollTo({top:Number(root.dataset.offset)||0,behavior:'instant'});
    $('#journal-list [aria-current]')?.focus({preventScroll:true});
  }
}

// Keep the same task / batch / subject keys in JSON, comparison links and the record browser.
function exportRows(groups){
  return groups.flatMap(({scene,t,rows})=>rows.map(r=>{
    return {sceneId:scene.id,scene:scene.name,track:scene.track,taskId:t.id,task:t.title,
      batch:r.batch,subjectId:r.site,subject:r.name,at:r.at||null,method:r.method,
      experiment:r.label,actor:r.actor,verdict:r.verdict,status:r.status||null,
      criteria:t.criteria.map((criterion,i)=>({criterion,mark:r.marks?.[i]||null,
        result:findingLabels[r.marks?.[i]]||null,step:Math.abs(r.media.refs[i]||0)||null})),
      note:r.note,limits:r.limits,actions:r.media?.actions??null,durationMs:r.media?.duration??null,
      suggestions:[...r.media.friction.map(f=>f.fix),r.media.fix].filter(Boolean),media:r.media,link:recordPath(r)};
  }));
}
function downloadRecords(button){
  let groups=journal,label='records';
  if(button.dataset.export==='group'){
    groups=matchingExperiments(journalFilter()).filter(g=>g.key===button.dataset.key);
    label=button.dataset.key.replace('/','-');
  }else if(button.dataset.export==='compare'){
    const [,task,raw]=location.hash.split('/');
    const entries=journal.filter(g=>g.t.id===task);
    groups=raw.split(',').map(id=>{
      const g=entries.find(g=>g.rows.some(r=>sourceKey(r)===id));
      return {...g,rows:g.rows.filter(r=>sourceKey(r)===id)};
    });
    label='compare-'+task;
  }
  const blob=new Blob([JSON.stringify(exportRows(groups),null,2)],{type:'application/json;charset=utf-8'});
  const a=document.createElement('a');
  a.href=URL.createObjectURL(blob);
  a.download='JourneyBench-'+label+'.json';
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
}
function sourceJumps(film){
  const jumps=[];
  for(const part of film.segments||[]){
    const src=part.source||'';
    const [key,type]=src.split('-');
    const observed=film.measurements?.newCalls||[];
    const ref=key===film.task&&observed.length===1?observed[0].id:key;
    const consoleName=src==='console-budget-confirm'?'刷新核对预算':
      src==='console-history'?'交易记录与发票':film.measurements?.console?.[src.slice(8)]?.name;
    const name=src==='public'?'前台操作':type==='live'?'发送请求':type==='audit'?'本地复查':
      type==='logs'?'Logs · '+ref:type==='activity'?'Activity · '+ref:
      key==='console'?consoleName:'';
    const s=film.steps.find(s=>s.ms===part.start);
    if(!s||!name)continue;
    jumps.push(btn('landmark',esc(name),'qa-jump',`data-seek="${s.seq}"`));
  }
  if(jumps.length<2)return film.backend?.kind==='isolated'?'<p class="qa-limits">本地核验台回读隔离材料，未录制线上操作。</p>':'';
  return `<div class="qa-jumps" role="group" aria-label="按证据来源定位">${jumps.join('')}</div>`;
}
