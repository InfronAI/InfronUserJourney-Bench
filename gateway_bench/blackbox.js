// Evidence checks are final decisions on their stated scope. They do not inherit live films.
function externalBadge(id){
  const row=D.blackbox?.rows[id];
  return row?`<small class="run-state" data-state="issues">${esc(row.status)}</small>`:'';
}
function externalDirectory(mode){
  const {rows,probe,archive}=D.blackbox,all=Object.values(rows);
  const only=mode==='site'?'site':mode==='receipts'?'receipts':'';
  const count=all.filter(r=>r.steps.length).length;
  return `<div class="directory-top"><h1>测试记录</h1><div class="flexline">
    ${D.reviewWorkbook?download('gw/Infron-review.xlsx','复查明细 · Excel'):''}
    ${download('gw/Infron-review.json','JSON')}</div></div>
    <nav class="explore-switch" aria-label="记录类型">
    ${link('#records/faq','完整记录 · '+Object.keys(recentRun.rows).length)}
    ${link('#records/blackbox','黑盒验收 · '+all.length,'','aria-current="true"')}
    ${link('#records/requests','请求与账单')}${link('#scenes/consistency','文档证据')}</nav>
    <section class="review-head panel"><div><h2>黑盒验收</h2>
    <p>只看用户能查到的证据。证据不足时判未通过，产品内部行为仍无法确定。</p></div>
    <div class="flexline"><label class="search">${icon('search')}<input id="review-search" type="search" aria-label="搜索黑盒验收" placeholder="题号、问题或依据"></label>
    ${select('review-source','证据来源',[['','全部 · '+all.length],['receipts','历史回执 · '+(all.length-count)],['site','官网查证 · '+count]],only)}</div></section>
    <details class="panel review-probe"><summary>独立密钥联调 · ${probe.tokens} token · ${probe.cost} 美元 · 对账一致</summary>
      <p>单独调用 ${esc(probe.model)} 一次，3 + 4 返回 7。Management Key 按本轮 session_id 查询，用量由 0 条变为 1 条。请求单据与管理查询的 token 和实付金额完全相符。</p>
      <p>用密钥显示名或费用页编号筛选，接口均返回 400。改用会话编号后返回 200。两把本轮临时密钥均已撤销。</p>
      <p>该笔独立核算，未计入历史的 ${archive.teamRequests} 笔团队请求。</p></details>
    <div id="review-list" aria-live="polite"></div>`;
}
function mountExternalFilter(){
  const field=$('#review-search'),picker=$('#review-source');
  function render(){
    const terms=field.value.toLowerCase().trim().split(/\s+/);
    const items=Object.values(D.blackbox.rows).filter(r=>{
      const query=[r.id,r.question,r.source,r.observed,r.missing,...r.requests.map(e=>e.id)].join(' ').toLowerCase();
      return terms.every(t=>query.includes(t))&&(!picker.value||(r.steps.length?'site':'receipts')===picker.value);
    });
    $('#review-list').innerHTML=(items.length?['receipts','site'].map(mode=>{
      const group=items.filter(r=>!!r.steps.length===(mode==='site'));
      if(!group.length)return '';
      return `<section class="scene-card panel"><header><h2>${mode==='site'?'官网查证':'历史回执'}</h2><span>${group.length} 项</span></header>
        ${group.map(r=>link('#task/'+r.id+'/check',marker(r)+`<span><b>${esc(r.question)}</b><small>${esc(r.missing)}</small></span>`+externalBadge(r.id)+icon('right',15),'review-row','data-review-id="'+r.id+'"')).join('')}</section>`;
    }).join(''):'<div class="empty panel">没有匹配的验收项目</div>');
  }
  field.oninput=render;
  picker.onchange=()=>{replaceReportUrl('#records/blackbox'+(picker.value?'/'+picker.value:''));render();};
  render();
}
function externalPanel(id){
  const row=D.blackbox?.rows[id];
  if(!row||recentRun?.rows[id])return '';
  const {film,date}=D.blackbox,web=row.steps.length>0;
  const time=at=>[Math.floor(at/60000),Math.floor(at/1000)%60].map(n=>String(n).padStart(2,'0')).join(':');
  const steps=row.steps.map(i=>film.steps[i-1]);
  const first=steps[0];
  return `<section class="panel review-detail" data-blackbox="${id}">
    <header class="flexline"><h2>${web?'官网查证':'历史回执复核'}</h2>${externalBadge(id)}<small>${date}</small></header>
    ${web?`<div class="review-playback"><video controls playsinline preload="metadata" data-review-film src="gw/${esc(film.movie)}#t=${first.at/1000}"></video>
    <div><strong>官网核对录像 · 9 项共用</strong><p>${film.pages} 页 · ${film.steps.length} 步 · ${time(film.durationMs)}</p>
      ${steps.map(s=>`<div class="review-jump"><button type="button" data-review-time="${s.at}">${time(s.at)}　${esc(s.label)}</button>${ext(s.url,'原文')}</div>`).join('')}</div></div>`:''}
    <div class="review-evidence">
      <div><b>核对依据</b><p>${esc(row.source)}</p></div>
      <div><b>实际观察</b><p>${esc(row.observed)}</p></div>
      <div class="review-gap"><b>未满足的条件</b><p>${esc(row.missing)}</p></div>
      <div><b>复查方法</b><p>${esc(row.followup)}</p></div>
    </div>
    ${row.requests.length?`<details><summary>关联历史请求 · ${row.requests.length} 笔</summary>${row.requests.map(e=>`<p>${esc(e.id)} · HTTP ${e.http} · ${esc(e.model)} · ${e.streaming?'流式':'非流式'} · ${esc(e.ref)}</p>`).join('')}</details>`:''}
    ${link('#records/blackbox/'+(web?'site':'receipts'),icon('left',14)+'返回黑盒验收','inline')}
    </section>`;
}
function mountReviewFilm(){
  const film=$('[data-review-film]'),buttons=$$('[data-review-time]');
  const sync=()=>{
    const t=film.currentTime*1000;
    const current=D.blackbox.film.steps.filter(s=>s.at<=t+35).at(-1);
    buttons.forEach(b=>b.setAttribute('aria-current',String(Number(b.dataset.reviewTime)===current?.at)));
  };
  film.ontimeupdate=sync;
  film.onseeked=sync;
  buttons.forEach(b=>b.onclick=()=>{film.currentTime=Number(b.dataset.reviewTime)/1000;sync();});
}
