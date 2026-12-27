// The execution plan and the observed portion of a task are intentionally separate.
const evidence=D.qaEvidence;
const explorationFor=id=>D.explorations?.[id];
const explorations=C.tasks.map(t=>explorationFor(t.id)).filter(Boolean);

const indexedFeatures=new Map();
for(const row of evidence.featureRows){
  if(!indexedFeatures.has(row.task))indexedFeatures.set(row.task,[]);
  indexedFeatures.get(row.task).push(row);
}
function featureReview(id){
  const rows=indexedFeatures.get(id)||[];
  if(!rows.length)return '';
  return `<details class="qa-branch feature-review"><summary>功能与证据 · ${rows.length} 条</summary>
    ${rows.map(row=>`<div><b>${esc(row.source)}</b><span>${esc(row.scope)}
      ${row.calls.map(k=>link('#task/'+id+'/evidence/'+k,esc(k),'idtag')).join(' ')}
      <small>${esc(row.topic)}</small></span></div>`).join('')}</details>`;
}
const areas=[...new Set(Object.values(D.journeys).map(p=>p.area))];
const hasDashboard=id=>!!evidence.controls[id]||Object.values(D.runs[id]||{}).some(r=>r.measurements);
function evidenceMatches(id,filter){
  const calls=evidence.byTask[id];
  if(!filter)return true;
  if(filter==='explore'||filter==='unexplored')return !!explorationFor(id)===(filter==='explore');
  if(filter==='this-error')return !!D.regression?.rows[id]?.unmet.length;
  if(filter==='this-receipt')return !!D.regression?.rows[id]?.requests.length;
  if(filter==='this-gap')return !!D.regression?.rows[id]?.constrained;
  if(filter==='api')return !!calls;
  if(filter==='completed')return Object.values(D.runs[id]||{}).some(r=>r.state==='done');
  if(filter==='isolated')return Object.values(D.runs[id]||{}).some(r=>r.backend?.kind==='isolated');
  if(filter==='dashboard')return hasDashboard(id);
  if(filter==='error')return !!calls&&calls.passed<calls.ids.length;
  if(filter==='missing')return !calls&&!hasDashboard(id);
  return Boolean(D.runs[id])===(filter==='tested');
}
function journeyPlan(t){
  const item=faq[t.id];
  const p=D.journeys[t.id]?{...D.journeys[t.id],steps:item.steps}:
    {...item,mode:'核验计划',area:'后台核对',technique:topicOf(t.id).name};
  const extra=evidence.extraChecks[t.id];
  return `<section class="panel qa-plan" data-journey="${t.id}">
    <header><span>17 个动作 · 1–3 分钟 · 至少 20 页、20 次点击</span>
      <button type="button" class="text-btn" data-qa-expand aria-expanded="false">展开全部</button>
    </header>
    <div class="qa-steps" role="group" aria-label="测试流程步骤">${p.steps.map((s,i)=>
      `<button type="button" data-qa-index="${i}" aria-pressed="${i===0}" aria-controls="qa-body">
         <i>${i+1}</i>${esc(s.name)}</button>`).join('')}</div>
    <ol id="qa-body" aria-live="polite">${p.steps.map((s,i)=>
      `<li ${i?'hidden':''}><b>${i===3&&D.journeys[t.id]?'Dashboard · '+esc(p.area):esc(s.name)}</b>
        <div class="qa-actions">${s.actions.map((a,j)=>`<div><small>${String(p.steps.slice(0,i).reduce((n,z)=>n+z.actions.length,0)+1+j).padStart(2,'0')}</small><span>${esc(a)}</span></div>`).join('')}</div></li>`).join('')}</ol>
    ${p.branch?`<details class="qa-branch"><summary>扩展检查 · ${esc(p.branch.title)}（${extra?esc(extra.scope):'未单独执行'}）</summary>
      <p>${esc(p.branch.action)}</p>${extra?`<p><b>复查结果</b>　${esc(extra.note)}</p>`:''}</details>`:''}
    ${featureReview(t.id)}
    <details class="qa-branch"><summary>操作边界</summary><p>${esc(p.boundary)}</p></details>
  </section>`;
}
function chooseJourneyStep(button){
  const root=button.closest('.qa-plan'),toggle=$('[data-qa-expand]',root);
  const expanded=button===toggle&&toggle.getAttribute('aria-expanded')==='false';
  if(button!==toggle)root.dataset.index=button.dataset.qaIndex;
  const active=Number(root.dataset.index||0);
  toggle.setAttribute('aria-expanded',String(expanded));
  toggle.textContent=expanded?'收起流程':'展开全部';
  $$('[data-qa-index]',root).forEach((b,i)=>b.setAttribute('aria-pressed',String(!expanded&&i===active)));
  $$('#qa-body li',root).forEach((li,i)=>li.hidden=!expanded&&i!==active);
}
function receiptDetails(id){
  const r=evidence.receipts[id],b=r.billing;
  const checks=Object.entries(r.checks||{}).map(([name,ok])=>
    `<span class="${ok?'':'qa-failed'}">${icon(ok?'check':'x',13)} ${esc(name)}</span>`).join('');
  const metrics=[['实际线路',r.providerSeen],['输出上限',r.outputLimit],['完成原因',r.finish],['实际答案',r.answer],['可见字数',r.textLength],['首个事件 ms',r.firstEventMs],
    ['首段正文 ms',r.textMs],['计费输入',b.input],['计费输出',b.output],['其中推理',r.reasoning_tokens],
    ['缓存输入',r.cached_tokens]].filter(([,n])=>n!=null);
  return `<details class="qa-call" data-call="${esc(id)}">
    <summary><b>${esc(id)}</b><span>${esc(r.model)}</span><span class="${r.status==='通过'?'':'qa-failed'}">HTTP ${r.http} · ${esc(r.status)}</span>
      <span>${r.elapsedMs} ms</span><span>$${esc(r.costUsd)}</span></summary>
    <div><p>${esc(r.label)} · ${esc(r.route)} · ${esc(time(r.at))} 北京时间 · 日志实付 $${esc(b.meteredUsd)}</p>
      <div class="qa-checks">${metrics.map(([key,n])=>`<span>${key} ${esc(n)}</span>`).join('')}</div>
      ${checks?`<div class="qa-checks">${checks}</div>`:''}
      ${r.observation?`<p>${esc(r.observation)} ${esc(r.next)}</p>`:''}
      <div class="flexline">${(r.videoEvidence||[]).map(e=>link(e.link,icon('play',13)+esc(e.taskId)+' 第 '+e.step+' 步','inline')).join('')}</div>
    </div></details>`;
}
function taskEvidence(t){
  const api=evidence.byTask[t.id],account=evidence.controls[t.id];
  const video=experimentRows(t).find(r=>r.media.measurements);
  const block=video?`<div class="qa-observation"><b>${esc(video.method)}</b><p>${esc(video.note)}</p>
    <p>${esc(video.limits)}</p>${link(recordPath(video),icon('play',14)+'查看现场录像','inline')}</div>`:
    account?`<div class="qa-observation"><b>${esc(account.method)} · ${esc(time(account.at))} 北京时间</b>
      <p>${esc(account.evidence)}</p><p>${esc(account.scope)}</p></div>`:'';
  if(!api&&!block)return '';
  const total=api?.ids.length;
  const metrics=api?[
    ['HTTP 200',api.httpOK+' / '+total],['业务通过',api.passed+' / '+total],
    ['账单匹配',api.matched+' / '+total],['实付 USD',api.costUsd]]:[];
  const summary=api?total+' 笔请求'+(api.passed<total?' · '+(total-api.passed)+' 笔未通过':''):'';
  return `<details class="panel task-fold qa-evidence" data-qa-evidence="${t.id}">
    <summary>${D.regression?'上次核验 · ':''}${esc(subjectName(evidence.subject))} 实测证据 · ${[summary,block?'后台核验':''].filter(Boolean).join(' · ')}</summary>
    <div>${api?`<dl class="qa-stats">${metrics.map(([k,v])=>`<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>
      <p>${esc(api.scope)} 仅统计关联请求，不能据此判定整项流程已通过。</p>`:''}
      ${block}${api?`<h3>逐笔回执</h3>${api.ids.map(receiptDetails).join('')}
        <div class="flexline">${download('gw/'+D.api_evidence.json,'逐笔 JSON')}${download('gw/'+D.api_evidence.book,'逐笔 Excel')}</div>`:''}
    </div></details>`;
}
function coverageTable(){
  return `<section class="panel panel-body"><h2>结果判定</h2><p>对照每条验收条件记录实际表现和证据。全部符合为「没问题」，有明确不符为「有问题」。每条结论都要有完整录像和可回看的操作步骤。缺少必要证据时保留测试场景，不生成记录。</p></section>`;
}
const voice=D.supplemental;
function voiceMatrix(){
  return `<details class="voice-matrix"><summary>查看 12 组参数对照</summary>
    <p>逐项核对预设输入和生效值。未传表示省略该字段，需从服务端确认其取值。</p>
    <div class="material-table" tabindex="0" aria-label="路由偏好参数对照"><table>
    <thead><tr><th>组别</th><th>zdr</th><th>data_collection</th><th>allow_fallbacks</th><th>判据</th></tr></thead>
    <tbody>${voice.matrix.map(({id,preferences:p,expected})=>`<tr><th scope="row">${esc(id)}</th>
      <td>${p.zdr}</td><td>${esc(p.data_collection)}</td><td>${p.allow_fallbacks??'未传'}</td>
      <td>${esc(expected)}</td></tr>`).join('')}</tbody></table></div></details>`;
}
function plannedPage(row){return taskIntro(row)}
