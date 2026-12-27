const exercises=X.playground;
const interactiveCases=exercises;
function recoveryOutcome(key,choice){
  const row=interactiveCases[key]?.cases[choice];
  if(!row)return '<p>组合无效，请重新选择。</p>';
  const status=Object.hasOwn(exercises,key)?{ok:'允许继续',stop:'停止',review:'先核实结果'}[row.state]:'本地对照';
  return `<div class="decision decision-${row.state}">
    <div class="decision-heading"><span>${status}</span><h3>${esc(row.title)}</h3></div>
    <ol class="recovery-line">${row.timeline.map(([at,detail])=>
      `<li><b>${esc(at)}</b><span>${esc(detail)}</span></li>`).join('')}</ol>
    <p>${esc(row.reason)}</p></div>`;
}
function recoveryPanel(key,compact=false){
  const q=interactiveCases[key],task=tasks[key];
  const initial=q.controls.map(v=>v.selected).join('-');
  return `<section class="panel panel-body expansion-block recovery-demo" data-demo="${key}">
    <div class="heading"><div><h2>${compact?'调整条件，查看结果':marker(task)+esc(task.title)}</h2>
      <p>本地模拟 · 无网络请求与实际费用</p></div>
</div>
    <div class="lab-grid">
      <div class="recovery-control"><p>${esc(q.prompt)}</p>
        ${q.controls.map((c,i)=>`<label>${esc(c.name)}<select data-policy="${i}" autocomplete="off">
          ${c.options.map((option,n)=>`<option value="${n}"${c.selected===n?' selected':''}>${esc(option)}</option>`).join('')}
        </select></label>`).join('')}
        <button type="button" class="btn" data-policy-default>${icon('reset',14)}恢复初始条件</button>
      </div>
      <div class="recovery-outcome" role="status" aria-live="polite" aria-atomic="true">${recoveryOutcome(key,initial)}</div>
    </div>
  </section>`;
}
function updateRecovery(scope,reset=false){
  const key=scope.dataset.demo;
  const values=$$('select[data-policy]',scope).map((item,i)=>{
    if(reset)item.value=String(interactiveCases[key].controls[i].selected);
    return item.value;
  });
  $('.recovery-outcome',scope).innerHTML=recoveryOutcome(key,values.join('-'));
}
