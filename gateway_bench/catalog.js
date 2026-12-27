function setCatalogScope(id){
  const f=defaultFilters();
  if(id==='recorded')f.status='tested';
  if(Object.hasOwn(topicById,id))f.track=id;
  else if(Object.hasOwn(C.tracks,id))f.scope=id;
  filters.scenes=f;
}
function modelMaterial(t){
  const entry=X.materials[t.id];
  if(!entry?.materials)return '';
  return `<section class="panel panel-body expansion-block"><h2>合成回执</h2><p>${esc(entry.notice)}</p>${entry.materials.map(group=>
    `<div class="material-table" tabindex="0" aria-label="${esc(group.name)}"><table><thead><tr>${group.columns.map(v=>`<th>${esc(v)}</th>`).join('')}</tr></thead>
    <tbody>${group.rows.map(row=>`<tr>${row.map(v=>`<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`).join('')}</section>`;
}
function faultExercise(t){
  const item=X.examples[t.id];
  if(!item)return '';
  return `<section class="panel panel-body expansion-block"><h2>${esc(item.title)}</h2>
    <p>合成样本 · 在本地练习，真实站点表现另行取证。</p><pre>${esc(item.sample)}</pre>
    <details class="walkthrough"><summary>查看排查顺序和修复后的核对方法</summary>
      <div class="labeled"><b>定位原因</b><p>${esc(item.inspect)}</p></div>
      <div class="labeled bar"><b>恢复与复核</b><p>${esc(item.resolve)}</p></div>
    </details></section>`;
}
function mediaGuide(t,g){
  if(!g.siteNotes)return '';
  return `<section class="panel panel-body expansion-block media-guide">
    <h2>${t.id==='M12'?'三站视频输入与采样':'三站图片尺寸与交付方式'}</h2>
    <p>主持人参考 · ${esc(X.notes.mediaReviewed)} 核对的公开资料。未提交媒体任务，另行记录站内查找过程。</p>
    <div class="field-grid">${Object.entries(g.siteNotes).map(([site,m])=>
      `<article data-media-guide="${esc(t.id)}-${esc(site)}">${product(site)}<h3>${esc(m.title)}</h3>
      <p>${esc(m.setup)}</p><p>${esc(m.check)}</p><p class="field-limit">${esc(m.limit)}</p>
      <div class="field-links flexline">${m.links.map(([label,url])=>ext(url,label)).join('')}</div></article>`).join('')}</div></section>`;
}
function guideNotes(t){
  const g=X.notes.guides[t.id];
  if(!g)return '';
  const source=(url,i)=>url.startsWith('https://forum.')?'历史社区答复':(new URL(url).hostname.replace(/^www\./,'')+' · 官方说明'+(g.links.length>1?' '+(i+1):''));
  return `<section class="panel panel-body expansion-block"><h2>${esc(g.title)}</h2>
    <p>${esc(g.setup)}</p><pre>${esc(g.sample)}</pre><div class="labeled"><b>验证与排障</b><p>${esc(g.check)}</p></div>
    ${g.reference?`<div class="lab-data" data-model-ref="${esc(t.id)}"><b>接口示例与范围</b><p>${esc(g.reference)}</p></div>`:''}
    <div class="flexline"><small>主持人参考 · 按安装版本和网关支持范围核对</small>
    ${g.links.map((url,i)=>ext(url,source(url,i))).join('')}</div></section>${mediaGuide(t,g)}`;
}
function criteriaList(items){
  return `<ol class="criteria">${items.map((v,i)=>`<li><i>${i+1}</i><span>${esc(v)}</span></li>`).join('')}</ol>`;
}
function reviewForm(t){
  return `<form class="panel panel-body review-form" data-task="${t.id}" autocomplete="off">
    <h2>报错友好性评估 <small>人工记录 · 每项 0 到 2 分</small></h2>
    <p>只评用户实际看见的内容。未验证的维度保持未选，不计总分。这里的选择只用于本页，离开前可导出，不会改写平台成绩。</p>
    <div class="rubric-grid">${X.diagnostics.rubric.map(([name,...levels],i)=>`<fieldset><legend>${esc(name)}</legend>${levels.map((text,j)=>
      `<label><input type="radio" name="dim${i}" value="${j}"><span>${j} · ${esc(text)}</span></label>`).join('')}</fieldset>`).join('')}</div>
    <div class="review-fields">
    <label>验证对象${select('review-site','验证对象',[['','请选择'],...siteOpts.slice(1),['local','本地模拟']],'')}</label>
    <label>修复用时（秒）<input type="number" id="review-time" step="1" min="0" max="86400" placeholder="未记录"></label>
    <label>实际请求次数<input type="number" id="review-attempts" step="1" min="0" max="10000" placeholder="未记录"></label>
    <label>恢复结果${select('review-state','恢复结果',[['','未验证'],['recovered','已复核恢复'],['stopped','按规则停止'],['failed','故障仍在'],['blocked','条件受限']],'')}</label></div>
    <div class="flexline"><output aria-live="polite">已评 0 / 5 项</output>${btn('score-save',icon('download')+'导出记录','btn primary')}${btn('score-reset','清空本页评分','btn')}</div>
    </form>`;
}
function readScore(form){
  const scores=X.diagnostics.rubric.map(([name],i)=>{
    const r=$(`input[name="dim${i}"]:checked`,form);
    return {name,value:r?Number(r.value):null};
  });
  const readNumber=id=>$(id,form).value===''?null:$(id,form).valueAsNumber;
  return {revision:X.revision,task:form.dataset.task,kind:'manual-review',site:$('#review-site',form).value||null,
    status:$('#review-state',form).value||null,seconds:readNumber('#review-time'),requests:readNumber('#review-attempts'),
    scores,total:scores.every(s=>s.value!==null)?scores.reduce((sum,s)=>sum+s.value,0):null};
}
function updateScore(form){
  const record=readScore(form);
  $('output',form).textContent=record.total===null?`已评 ${record.scores.filter(s=>s.value!==null).length} / 5 项`:`报错友好性 ${record.total} / 10 分`;
}
function saveScore(form){
  if(!form.reportValidity())return;
  const data=readScore(form);
  const file=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  const a=document.createElement('a');a.href=file;a.download=`JourneyBench-${data.task}-${data.site||'draft'}.json`;
  a.click();setTimeout(()=>URL.revokeObjectURL(file),1000);
}
function expansionPage(t){
  const sim=Object.hasOwn(exercises,t.id)?recoveryPanel(t.id,true):'';
  return taskFold('练习材料与操作示例',sim+modelMaterial(t)+modelExample(t)+faultExercise(t),'task-exercise')+
    (t.id.startsWith('F')||t.id.startsWith('T')?taskFold('排障体验评分',reviewForm(t),'task-rating'):'')+
    taskResources(t,guideNotes(t));
}
