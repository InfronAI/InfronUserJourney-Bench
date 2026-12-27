// A comparison is a selection of existing observations, identified by task, batch and subject.
const sourceKey=r=>encodeURIComponent(r.batch)+'~'+encodeURIComponent(r.site);
const comparisonRows=t=>journal.filter(g=>g.t.id===t.id).flatMap(g=>g.rows);
const comparePath=(t,rows)=>'#compare/'+t.id+'/'+rows.map(sourceKey).join(',');
const recordPath=r=>'#records/all/'+r.id+'/'+r.batch+'/'+r.site;
const recordTime=r=>r.at?time(r.at):'时间未记录';
function compareLink(t,r){
  if(comparisonRows(t).length<2)return '';
  return link(r?comparePath(t,[r]):'#compare/'+t.id,icon('branch',15)+'Compare',r?'inline':'btn');
}
function nextSource(pool,picks){
  const options=pool.filter(r=>!picks.includes(r));
  const other=options.filter(r=>!picks.some(p=>p.name===r.name));
  return other.find(r=>r.batch===picks[0]?.batch)||other[0]||options[0];
}
function sourceChoices(pool,preferred){
  const picks=preferred.slice();
  if(!picks.length&&pool.length)picks.push(pool.find(r=>pool.some(q=>q.batch===r.batch&&q.name!==r.name))||pool[0]);
  if(picks.length===1&&pool.length>1)picks.push(nextSource(pool,picks));
  return picks;
}
function sourceEditor(pool,picks){
  const subjects=[...new Set(pool.map(r=>r.name))].map(v=>[v,v]);
  return picks.map((r,i)=>{
    return `<div class="source-row" data-source="${esc(sourceKey(r))}">
      <b class="choice-index">${i+1}</b>
      <label>测试对象${select('subject-'+i,'对象 '+(i+1),subjects,r.name)}</label>
      <div class="selected-record"><small>${esc(r.label)} · 北京时间</small><span>${recordTime(r)}</span></div>
      ${picks.length>2?btn('remove-source',icon('x',16),'text-btn',`aria-label="移除对象 ${i+1}" data-index="${i}"`):''}
    </div>`;
  }).join('');
}
function sourceAlert(pool,picks){
  if(!pool.length)return '这个测试项尚无实验记录。';
  if(pool.length<2)return '该测试项只有一个对象。补齐第二个对象的同项后台记录后即可对比。';
  if(new Set(picks).size!==picks.length)return '选中了相同的记录，请更换对象。';
  return '';
}
function compareEditor(t,pool,picks){
  const hasPairs=journal.some(g=>g.rows.length>1);
  const options=recordTopics.map(s=>{
    const ids=s.tasks.filter(id=>id===t.id||comparisonRows(tasks[id]).length>=(hasPairs?2:1));
    return ids.length?`<optgroup label="${esc(s.name)}">${opt(ids.map(id=>[id,id+'　'+question(id)]),t.id)}</optgroup>`:'';
  }).join('');
  const alert=sourceAlert(pool,picks);
  return `<section class="panel panel-body compare-editor" aria-label="选择对比记录">
    <label class="task-select">测试项<select id="compare-task">${options}</select></label>
    <div class="sources">${sourceEditor(pool,picks)}</div>
    <div class="source-actions">
      ${btn('add-source','＋ 添加对象','text-btn',picks.length>=pool.length?'hidden':'')}
      <span role="status">${alert}</span>
      ${btn('generate',icon('branch',16)+'生成对比','btn primary',alert?'disabled':'')}
    </div></section>`;
}
function updateComparison(el){
  const t=tasks[$('#compare-task').value],pool=comparisonRows(t);
  if(el.id==='compare-task'){
    replaceReportUrl('#compare/'+t.id);
    $('.compare-editor').outerHTML=compareEditor(t,pool,sourceChoices(pool,[]));
    $('#compare-task').focus({preventScroll:true});
    return;
  }
  const picks=$$('.source-row').map(e=>pool.find(r=>sourceKey(r)===e.dataset.source));
  if(el.id.startsWith('subject-')){
    const i=Number(el.id.split('-')[1]);
    const chosen=pool.find(r=>r.name===el.value),other=picks.indexOf(chosen);
    if(other!==-1)picks[other]=picks[i];
    picks[i]=chosen;
  }
  const act=el.dataset.act;
  if(act==='generate'){
    if(!sourceAlert(pool,picks))location.hash=comparePath(t,picks);
    return;
  }
  if(act==='remove-source')picks.splice(Number(el.dataset.index),1);
  if(act==='add-source'&&picks.length<pool.length)picks.push(nextSource(pool,picks));
  $('.sources').innerHTML=sourceEditor(pool,picks);
  const alert=sourceAlert(pool,picks);
  $('.source-actions [role=status]').textContent=alert;
  $('[data-act=generate]').disabled=!!alert;
  $('[data-act=add-source]').hidden=picks.length>=pool.length;
  const target=act?'subject-'+(picks.length-1):el.id;
  $('#'+target)?.focus({preventScroll:!act});
}
function compareBars(picks,key,label,format,read=r=>r.media?.[key]){
  const values=picks.map(read);
  if(!values.some(Number.isFinite))return '';
  const max=Math.max(1,...values.filter(Number.isFinite));
  return `<figure class="panel panel-body metric-chart" data-metric="${key}">
    <figcaption>${label}</figcaption>
    ${picks.map((r,i)=>`<div>
      <span>${i+1}　${esc(r.name)}</span>${Number.isFinite(values[i])?
        `<progress aria-label="${esc(r.name)} ${label}" value="${values[i]}" max="${max}"></progress><b>${format(values[i])}</b>`:
        '<small>未记录</small>'}</div>`).join('')}
  </figure>`;
}
function comparisonResults(t,picks){
  const mixed=new Set(picks.map(r=>r.batch)).size>1;
  const bars=compareBars(picks,'actions','主动操作',v=>v+' 次')+
    compareBars(picks,'duration','录像时长',v=>(v/1000).toFixed(1)+' 秒');
  const sources=picks.map((r,i)=>`<th scope="col"><b class="choice-index">${i+1}</b> ${esc(r.name)}
      <small>${esc(r.label)}</small><small>${recordTime(r)}</small>
      ${link(recordPath(r),icon('play',13)+'查看录像','inline')}</th>`).join('');
  const criteria=t.criteria.map((c,i)=>`<tr><th scope="row">${i+1}　${esc(c)}</th>
    ${picks.map(r=>{
      const mark=r.marks?.[i],ref=Math.abs(r.media?.refs?.[i]||0);
      const cell=`<span class="criterion-result ${mark==='+'?'ok':mark==='-'||mark==='x'?'no':''}">${esc(findingLabels[mark]||'无逐项判定')}</span>`;
      return `<td>${ref?link(recordPath(r)+'/'+ref,cell+icon('play',11),'cell-link',`title="回看第 ${ref} 步"`):cell}</td>`;
    }).join('')}</tr>`).join('');
  return `<section class="compare-results">
    <div class="compare-meta"><h2>${marker(t)} ${esc(question(t.id))}</h2>
      <div class="flexline">${btn('adjust','调整配置','btn')}<button class="text-btn" data-export="compare">${icon('download',15)}JSON</button></div></div>
    ${mixed?'<p class="cross-batch">所选记录来自不同批次，请核对各自的实验条件。</p>':''}
    <div class="panel matrix" tabindex="0" role="region" aria-label="完成条件对照">
      <table><thead><tr><th scope="col">测试对象<small>北京时间</small></th>${sources}</tr></thead>
      <tbody><tr><th scope="row">核验结果</th>${picks.map(r=>`<td>${experimentStatus(r)}</td>`).join('')}</tr>
        ${criteria}
      </tbody></table>
    </div>
    ${bars?`<div class="metric-pair">${bars}</div>`:''}
    <details class="panel task-fold"><summary>实验条件与核验依据</summary><div>${picks.map((r,i)=>
      `<article class="evidence-row"><b>${i+1}　${esc(r.name)} · ${esc(r.method)}</b>
        <p>${esc(r.note)}</p><small>${esc(r.limits)}</small></article>`).join('')}</div></details>
  </section>`;
}
function comparePage(task,raw='',editing=false){
  const t=task||C.tasks.find(t=>comparisonRows(t).length>1)||C.tasks[0],pool=comparisonRows(t);
  const preferred=raw?raw.split(',').map(id=>pool.find(r=>sourceKey(r)===id)):[];
  const valid=preferred.every(Boolean)&&new Set(preferred).size===preferred.length;
  const picks=sourceChoices(pool,valid?preferred:[]);
  const ready=valid&&preferred.length>1&&!editing;
  return `<div class="compare-wrap">
    <div class="directory-top"><h1>Compare</h1>${ready?link('#compare','＋ 新建对比','btn'):''}</div>
    ${!valid?'<p class="cross-batch">找不到对应的实验记录，请重新选择。</p>':''}
    ${ready?comparisonResults(t,picks):compareEditor(t,pool,picks)}
  </div>`;
}
