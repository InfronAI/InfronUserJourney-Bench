// A task owns its history. Batch ids and subject ids identify recordings across releases.
function experimentRows(t){
  const id=t.id, rows=[];
  if(D.faqRun){
    const r=D.faqRun.rows[id];
    if(!r)return [];
    return [{site:'infron',id,batch:'current',label:'完整验收',key:'current-infron',at:r.reviewedAt,
      method:'实测',status:r.status==='没问题'?'done':'issue',verdict:r.status,
      marks:r.assertions.map(a=>a.met?'+':'-').join(''),note:r.scope,limits:r.next,
      media:{...r.recording,duration:r.recording.durationMs,actions:r.recording.clicks}}];
  }
  for(const [site,clip] of Object.entries(D.runs[id]||{})){
    const actor=clip.actor||(clip.supplement?D.supplementActor:A);
    rows.push({site,id,batch:actor.id,label:clip.label||(clip.actor?'公开复核':clip.supplement?'公开查阅':'公开基准'),
      at:clip.began,method:clip.mode,status:clip.state,verdict:stateNames[clip.state],
      marks:clip.refs.map(n=>n>0?'+':n<0?'x':'?').join(''),note:clip.observation,
      limits:clip.limit||D.findings[id]?.scope||clip.scope,actor:[actor.agent,actor.model,actor.effort].filter(Boolean).join(' · '),
      media:clip});
  }
  return rows.map(r=>({...r,key:r.batch+'-'+r.site}))
    .sort((a,b)=>(Date.parse(b.at)||0)-(Date.parse(a.at)||0));
}
function subjectName(site){
  return D.products[site]?.name||site;
}
function experimentStatus(r){
  return `<span class="follow-result fr-${esc(r.status||"review")}">${esc(r.verdict)}</span>`;
}
const findingLabels={'+':'满足','-':'未满足','x':'此路径未找到','~':'部分满足','?':'未证实'};
function criterionMarks(t,r){
  if(!r.marks)return '<small>无逐项判定</small>';
  return `<span class="record-marks">${[...r.marks].map((mark,i)=>{
    const label='判据 '+(i+1)+' · '+t.criteria[i]+' · '+findingLabels[mark];
    const success=mark==='+',negative=mark==='-'||mark==='x';
    return `<span role="img" aria-label="${esc(label)}" title="${esc(label)}" class="${success?'met':negative?'unmet':'unknown'}">${i+1}${success?icon('check',13):negative?icon('x',13):mark}</span>`;
  }).join('')}</span>`;
}
function latestChart(t,rows){
  const observations=rows;
  const hasMarks=observations.some(r=>r.marks);
  const hasActions=observations.some(r=>Number.isInteger(r.media?.actions));
  const maximum=Math.max(S.trial.budget,...observations.map(r=>r.media?.actions||0));
  return `<figure class="record-chart">
    <figcaption><h3>测试对象表现</h3><span>有录像及改进建议</span></figcaption>
    <div class="chart-line chart-labels" aria-hidden="true"><span>测试对象</span><span>实验类型</span><span>结果</span><span>录制时判据</span>${hasActions?'<span>主动操作次数</span>':''}</div>
    ${observations.map(r=>{
      const n=r.media?.actions;
      return `<div class="chart-line" data-latest="${esc(r.site)}">${product(r.site)}
        <span class="chart-batch">${esc(r.label)}</span>${experimentStatus(r)}${criterionMarks(t,r)}
        ${hasActions?Number.isInteger(n)?`<span class="action-bar"><progress value="${n}" max="${maximum}" aria-label="${esc(subjectName(r.site))} 主动操作次数"></progress><b>${n} 次</b></span>`:'<small>操作数未记录</small>':''}
      </div>`;
    }).join('')}
    ${hasMarks&&faq[t.id].updated?`<details><summary>查看录制时的判据</summary>${criteriaList(t.criteria)}</details>`:''}
    <p>${hasMarks?'序号对应录制时的判据。✓ 满足，× 未满足或本次未找到，? 未证实。':'本次记录仅提供整体结论，可展开查看核验范围。'}${hasActions?'操作数含检索，阅读另计。录像时长含阅读和决策时间。':''}</p>
  </figure>`;
}
function experimentEntry(t,r){
  const name=esc(subjectName(r.site)), key=esc(r.key), film=r.media;
  const timestamp=r.at?time(r.at):'未记录时间';
  return `<tbody data-entry="${key}" data-status="${esc(r.status)}">
    <tr class="entry-row">
      <th scope="row">${product(r.site)}</th><td class="entry-batch">${esc(r.label)}</td>
      <td class="entry-time">${esc(timestamp)}</td><td class="entry-method">${esc(r.method)}</td>
      <td class="entry-result">${experimentStatus(r)}</td>
      <td class="entry-control"><button class="btn tinted" data-open-record aria-controls="log-${key}" aria-expanded="false"
        aria-label="${name} · ${esc(r.label)} · 预览录像">${icon('play',14)}预览 ${clock(film.duration)}${icon('down',13)}</button></td>
    </tr>
    <tr class="entry-body" hidden><td colspan="6">
      <div class="record-detail" id="log-${key}">
        <header class="record-heading"><h3>${product(r.site)}<span>${esc(r.label)} · ${film.steps.length} 步${Number.isInteger(film.actions)?' · '+film.actions+' 次操作':''}</span></h3>
          <div class="record-tools"><button class="text-btn" data-close-record>${icon('x',16)}收起</button></div></header>
        <div data-preview></div>
        <footer>${esc(r.actor)} · 开始 ${esc(timestamp)}（北京） </footer>
      </div>
    </td></tr></tbody>`;
}
function recordResults(t,rows,total){
  const count=rows.length;
  const summary=`<div class="record-count" role="status">显示 ${rows.length} / ${total} 条记录 · ${count} 段录像</div>`;
  if(!rows.length)return summary+'<p class="no-records">当前筛选下没有记录。请调整测试对象。</p>';
  return latestChart(t,rows)+summary+
    `<table class="record-table" aria-label="${t.id} 实验记录，按时间从新到旧">
     <thead><tr><th scope="col">测试对象</th><th scope="col">实验类型</th><th scope="col">时间（北京）</th>
     <th scope="col">验证方式</th><th scope="col">结果</th><th scope="col">实验详情</th></tr></thead>
     ${rows.map(r=>experimentEntry(t,r)).join('')}</table>`;
}
function experimentLog(t,rows=experimentRows(t)){
  if(!rows.length)return '';
  const subjects=new Map(rows.map(r=>[r.site,subjectName(r.site)]));
  return `<section class="panel experiment-log" data-history="${t.id}" aria-labelledby="history-title">
    <header class="record-header"><div><h2 id="history-title" tabindex="-1">实验记录</h2>
      <p>${subjects.size} 个测试对象 · 按时间从新到旧</p></div>
      <div class="record-filters">
        ${select('record-subject','筛选测试对象',[['','全部测试对象'],...subjects],'')}
        <button type="button" data-reset-records class="text-btn">${icon('reset',14)}重置</button>
      </div>
    </header>
    <div data-history-results>${recordResults(t,rows,rows.length)}</div>
  </section>`;
}
function stopPreview(log){
  const open=$('[data-open-record][aria-expanded=true]',log);
  if(!open)return;
  onLeave();onLeave=()=>{};
  const entry=open.closest('[data-entry]');
  $('[data-preview]',entry).replaceChildren();
  $('#preview-record',entry)?.remove();
  $('.entry-body',entry).hidden=true;
  open.setAttribute('aria-expanded','false');
}
function filterHistory(log,reset=false){
  stopPreview(log);
  const subject=$('#record-subject',log);
  if(reset)subject.value='';
  const t=tasks[log.dataset.history],rows=experimentRows(t);
  const filtered=rows.filter(r=>!subject.value||r.site===subject.value);
  $('[data-history-results]',log).innerHTML=recordResults(t,filtered,rows.length);
  replaceReportUrl('#task/'+t.id+'/records');
}
function openExperiment(log,key,step,auto=false,legacy=false){
  const t=tasks[log.dataset.history], rows=experimentRows(t), row=rows.find(r=>r.key===key);
  const visible=new Map($$('[data-entry]',log).map(e=>[e.dataset.entry,e]));
  const entry=visible.get(key);
  if(!entry||!row)return;
  const toggle=$('[data-open-record]',entry),closing=toggle.getAttribute('aria-expanded')==='true';
  stopPreview(log);
  const root='#task/'+t.id+'/records';
  if(closing){
    replaceReportUrl(root);toggle.focus({preventScroll:true});
    toggle.scrollIntoView({block:'nearest'});return;
  }
  // The task panel and the history table share a single active video.
  const current=$('[data-run-player]');
  if(current&&$('#run-movie',current)){
    onLeave();onLeave=()=>{};
    current.closest('.run-panel').open=false;
    current.replaceChildren();
  }
  toggle.setAttribute('aria-expanded','true');
  $('.entry-body',entry).hidden=false;
  const route=legacy?'#watch/'+row.site+'/'+t.id:root+'/'+key;
  const position=Math.max(1,Math.min(row.media?.steps.length||1,parseInt(step,10)||1));
  if(!legacy)replaceReportUrl(route+(step&&row.media?'/'+position:''));
  if(visible.size>1){
    const choices=rows.filter(r=>visible.has(r.key)&&r.key!==key).map(r=>
      [r.key,subjectName(r.site)+' · '+r.label+' · '+clock(r.media.duration)]);
    $('.record-tools',entry).insertAdjacentHTML('afterbegin',
      select('preview-record','切换实验记录',[['','切换记录'],...choices],''));
  }
  if(row.media){
    $('[data-preview]',entry).innerHTML=player(row.media,position);
    startPlayer(row.media,position,auto,!!step,route);
  }
  $('[data-close-record]',entry).focus({preventScroll:true});
  $('.record-detail',entry).scrollIntoView({block:'start'});
}
