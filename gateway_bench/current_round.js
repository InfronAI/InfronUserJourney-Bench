// Current-round sources stay separate from complete, independently recorded judgements.
function roundMovie(name,film){
  const jump=film.steps.map(s=>link('gw/'+film.movie+'#t='+Math.floor(s.ms/1000),
    clock(s.ms)+'　'+esc(s.label),'inline','data-seek="'+s.ms+'"')).join('');
  return '<details class="panel panel-body round-film"><summary>'+esc(film.title)+' · '+clock(film.durationMs)+
   ' · '+film.steps.length+' 步</summary><div class="run-stage"><video controls preload="none" playsinline style="width:100%;height:auto" src="gw/'+esc(film.movie)+
   '"></video><div class="round-steps">'+jump+'</div></div></details>';
}
function previewFields(sample){
  const {sent,observed,path,hasRequest}=sample;
  const unknown=hasRequest?'未提取':'无预览';
  const fields=Array.from(new Set([...Object.keys(sent),...Object.keys(observed)]))
    .filter(k=>!k.startsWith('debug_')||Object.hasOwn(observed,k));
  const value=(source,key)=>Object.hasOwn(source,key)?esc(JSON.stringify(source[key])):'未传';
  const rows=fields.map(key=>{
    const state=!path?unknown:sample.matched.includes(key)?'一致':sample.missing.includes(key)?'预览省略':
      sample.added.includes(key)?'预览新增':'有变化';
    const actual=!path?'—':Object.hasOwn(observed,key)?value(observed,key):'未出现';
    return '<tr'+(path&&state!=='一致'?' class="target-node"':'')+'><td><code>'+esc(key)+'</code></td><td>'+
      value(sent,key)+'</td><td>'+actual+'</td><td>'+state+'</td></tr>';
  }).join('');
  const meta=sample.mode+' · '+sample.output;
  const jump=sample.step?'<button type="button" class="run-jump" data-frame-seq="'+esc(String(sample.step))+'">定位日志录像 · 第 '+esc(String(sample.step))+' 步</button>':'';
  return '<div class="preview-output"><span>照抄 <code>693#END</code>　→　'+esc(meta)+'</span>'+jump+'<small>编号摘要 '+esc(sample.ref)+'</small></div>'+
    (path?'':'<p>'+(hasRequest?'已返回预览，本次采集器未提取字段。相同设置已另行复核。':'本次响应未返回请求预览，无法比较字段。')+'</p>')+
    '<div class="run-table-wrap"><table><thead><tr><th>字段</th><th>客户端发送</th><th>网关预览</th><th>对照结果</th></tr></thead><tbody>'+rows+'</tbody></table></div>';
}
function requestPreview(data){
  if(!data?.samples?.length)return '';
  const items=data.samples;
  const selected=items.find(v=>v.step&&v.path&&v.sent.stream===false&&v.sent.stop?.length===1)??items.find(v=>v.path)??items[0];
  const flag=k=>{
    const group=items.filter(v=>v.sent[k]===true);
    return '<code>'+k+'</code>　'+group.filter(v=>v.hasRequest).length+' / '+group.length+' 次返回预览';
  };
  const options=items.map(v=>'<option value="'+esc(v.id)+'"'+(v===selected?' selected':'')+'>'+esc(v.id+' · '+v.label)+'</option>').join('');
  return '<details class="proof-more request-preview" open><summary>参数转换对照 · '+items.length+' 笔</summary>'+
    '<div class="preview-flags"><span>'+flag('debug_preview')+'</span><span>'+flag('debug_request')+'</span></div>'+
    '<p>从 <code>'+esc(data.path)+'</code> 提取了 '+data.parsed+' 份字段。仅显示合成请求的指定参数。</p>'+
    '<label>查看样本 <select data-preview-pick>'+options+'</select></label>'+
    '<div data-preview-fields aria-live="polite">'+previewFields(selected)+'</div></details>';
}
document.addEventListener('change',event=>{
  const pick=event.target.closest?.('[data-preview-pick]');
  if(!pick)return;
  const id=pick.closest('[data-run-panel]').dataset.runPanel;
  const item=D.faqRun.rows[id]?.observations?.requestPreview?.samples.find(s=>s.id===pick.value);
  if(item)pick.closest('.request-preview').querySelector('[data-preview-fields]').innerHTML=previewFields(item);
});
function roundProof(row){
  const current=new Map(D.currentRound.requests.map(r=>[r.ref,r]));
  const started=Date.parse(row.recording.began),ended=started+row.recording.durationMs;
  const moment=r=>Date.parse(r.at)<started?'录制前':Date.parse(r.at)>ended?'录制后':'录制期间';
  const samples=(row.receipts||[]).map(r=>{
    const measured=current.get(r.ref);
    const output=row.id==='G16'?'':measured?.output;
    const fields=[moment(r)+'发起 · '+time(r.at),output, r.finish, measured?.total_tokens!=null?measured.total_tokens+' token':''].filter(Boolean);
    return '<tr><td>'+esc(r.id)+'</td><td>'+esc(r.model)+'</td><td>'+esc(r.http)+'</td><td>'+
    esc(r.meteredUsd??'—')+'</td><td>'+esc(r.ref||'—')+'</td><td>'+esc(r.rankIndices?(fields[0]+'　返回顺序 '+r.rankIndices.join('、')+'　分数 '+r.scores.join('、')):fields.join(' · ')||r.output||r.label||'')+'</td></tr>'}).join('');
  const policies=row.observations?.matrix?.rows;
  const onlyReview=row.receipts?.length&&row.receipts.every(r=>Date.parse(r.at)<started);
  const context=onlyReview?'模型请求在录制前发出。录像展示产品操作与后台复核，客户端时间和结果见下表。':'客户端时间和结果按请求编号关联。';
  const grid=policies?'<details class="proof-more" open><summary>路由条件和最终供应商</summary><div class="run-table-wrap"><table><thead><tr><th>样本</th><th>zdr</th><th>data_collection</th><th>allow_fallbacks</th><th>HTTP</th><th>供应商</th></tr></thead><tbody>'+
   policies.map(v=>'<tr>'+[v.id,v.policy.zdr,v.policy.data_collection,v.policy.allow_fallbacks??'未传',v.http,v.endpoint].map(x=>'<td>'+esc(String(x))+'</td>').join('')+'</tr>').join('')+'</tbody></table></div></details>':'';
  const more=(title,head,body)=>{
    if(!body?.length)return '';
    const cells=(values,tag)=>'<tr>'+values.map(v=>'<'+tag+'>'+esc(String(v??'—'))+'</'+tag+'>').join('')+'</tr>';
    return '<details class="proof-more"><summary>'+esc(title)+'</summary><div class="run-table-wrap"><table><thead>'+cells(head,'th')+'</thead><tbody>'+body.map(r=>cells(r,'td')).join('')+'</tbody></table></div></details>';
  };
  const io=more('合成输入和响应对照',['样本','输入摘要','参数','实际结果','终态'],
    (row.receipts||[]).map(r=>current.get(r.ref)).filter(e=>e?.inputBrief).map(e=>
      [e.id,e.inputBrief,JSON.stringify(e.configuration??e.routing),e.output,e.finish]));
  const details=more('Dashboard 日志核对',['样本','命中行数','重试次数','用量','实扣 USD','编号摘要'],
    row.observations?.dashboard?.map(v=>[v.sample,v.matches,v.retries,v.tokens,v.price,v.ref]));
  const decisions=more('Dashboard 路由决策',['样本','地区','ZDR','数据收集','允许回退','策略过滤前 → 后','重试'],
    row.observations?.decisionDetails?.map(v=>[v.sample,v.region,v.zdr,v.collection,v.fallback,v.policy?.join(' → '),v.retry]));
  const cache=more('每次缓存命中与费用',['样本','输入','命中','命中率','实扣 USD','复算差额 USD'],
    row.observations?.cache?.map(v=>[v.id,v.input,v.hit,(100*v.hit/v.input).toFixed(2)+'%',v.usd,v.difference]));
  const settled=row.observations?.settled;
  const fees=settled?'<details class="proof-more" open><summary>分批和整批的费用对照 · USD</summary><div class="run-table-wrap"><table><thead><tr><th>请求</th><th>输入量</th><th>prompt_cost</th><th>tools_cost</th><th>实扣</th></tr></thead><tbody>'+
    (row.receipts||[]).filter(r=>settled[r.id]).map(r=>{const fee=settled[r.id];return '<tr><td>'+esc(r.id)+'</td><td>'+esc(fee.prompt_tokens)+'</td>'+
    ['prompt_cost','tools_cost','real_cost_usd'].map(key=>'<td>'+esc(Number(fee[key]).toFixed(6))+'</td>').join('')+'</tr>'}).join('')+'</tbody></table></div></details>':'';
  return requestPreview(row.observations?.requestPreview)+(row.directory?retestedNodes(row.directory):'')+io+grid+decisions+cache+fees+details+
    (row.checks?.length?'<details class="proof-more"><summary>逐笔复算</summary>'+row.checks.map(r=>'<p>'+esc(r.note)+'</p>').join('')+'</details>':'')+
    (samples?'<details class="proof-more"><summary>本题请求与回执 · '+row.receipts.length+'</summary><p>'+context+'</p>'+roundTable(samples)+'</details>':'');
}
function roundTable(rows){
  return '<div class="run-table-wrap"><table><thead><tr><th>样本</th><th>模型</th><th>HTTP</th><th>实扣 USD</th><th>编号摘要</th><th>实测</th></tr></thead><tbody>'+rows+'</tbody></table></div>';
}
function roundProgress(){
  const b=D.currentRound,info=b.billing,logs=b.requests;
  const total=Object.keys(D.faq.items).length,finished=Object.keys(D.faqRun.rows).length;
  const stats=['Infron',esc(time(b.start))+' 开始',finished+' / '+total+' 项已验收',logs.length+' 笔网关请求'];
  if(info)stats.push(esc(info));
  const films=Object.entries(b.films).map(([n,f])=>roundMovie(n,f)).join('');
  const rows=logs.map(x=>'<tr><td>'+esc(x.id)+'</td><td>'+esc(x.model)+'</td><td>'+esc(x.http)+'</td><td>'+
    esc(x.meteredUsd??(x.eventUsd?'事件 '+x.eventUsd:'—'))+'</td><td>'+esc(x.ref||'—')+'</td><td>'+esc(x.summary)+'</td></tr>').join('');
  const table=rows?'<details class="panel panel-body"><summary>请求与费用 · '+logs.length+
    '</summary><div class="material-table"><table><thead><tr><th>编号</th><th>模型</th><th>HTTP</th><th>核对费用 USD</th><th>回执摘要</th><th>观察</th></tr></thead><tbody>'+rows+'</tbody></table></div></details>':'';
  return '<section class="round-progress"><div class="flexline"><h2>本轮实测</h2><small>'+stats.join(' · ')+
    '</small>'+download('gw/Infron-regression.json','本轮取证')+(D.roundWorkbook?download('gw/Infron-regression.xlsx','本轮明细 · Excel'):'')+'</div>'+
    '<details class="panel panel-body round-archive"><summary>查看取证范围和共用录像 · '+Object.keys(b.films).length+' 段</summary>'+b.notes.map(msg=>'<p>'+esc(msg)+'</p>').join('')+films+'</details>'+table+'</section>';
}
function roundItem(id){
  const item=D.currentRound.checks[id];
  if(!item||D.policyTests?.[id])return '';
  return '<section class="panel panel-body"><h2>本轮证据</h2><p>'+esc(item.observed)+'</p>'+
    (item.gap?'<p><b>尚缺证据</b>　'+esc(item.gap)+'</p>':'')+
    (item.codes?.length?'<p>关联请求　'+esc(item.codes.join('、'))+'</p>':'')+
    (item.sources||[]).map(([name,url])=>ext(url,name)).join(' ')+
    (item.film&&D.currentRound.films[item.film]?roundMovie(item.film,D.currentRound.films[item.film]):'')+'</section>';
}
function roundDocs(key){
  const b=D.currentRound,a=D.coverageRun.audit,summary=b.docs;
  const main=a.cases.map(r=>{
    const extra=b.audit?.[r.id]||'';
    return '<section class="panel panel-body"><h2>'+link(docBase+'/'+r.id,esc(r.id)+' · '+esc(r.question),'inline')+
      '</h2><p>'+esc(r.role)+' · '+esc(r.scenario)+'</p><p><b>验收条件</b>　'+esc(r.accept)+'</p><p>'+esc(r.process)+'</p>'+
      (extra?'<p><b>本轮观察</b>　'+esc(extra)+'</p>':'')+(b.films[r.id]?roundMovie(r.id,b.films[r.id]):'')+'</section>';
  });
  const selected=a.cases.findIndex(r=>r.id===key);
  return '<div class="directory-top"><h1>文档一致性</h1>'+download('gw/Infron-doc-audit.json','逐页数据')+'</div>'+
   sceneViews('consistency')+'<div class="stack"><p>'+summary.pages+' 篇文档 · '+summary.images+' 处配图 · '+summary.code+' 段代码 · '+summary.specs+
   ' 份接口定义</p>'+(selected<0?main.join(''):link(docBase,'全部文档检查','inline')+main[selected])+'</div>';
}
document.addEventListener('click',event=>{
  const link=event.target.closest('.round-steps [data-seek]');
  if(!link)return;
  event.preventDefault();
  const video=link.closest('.round-film').querySelector('video');
  video.currentTime=Number(link.dataset.seek)/1000;
  video.play().catch(()=>{});
});
document.addEventListener('timeupdate',event=>{
  const movie=event.target.closest?.('.round-film');
  if(!movie)return;
  const links=$$('.round-steps [data-seek]',movie);
  const active=links.filter(a=>Number(a.dataset.seek)<=event.target.currentTime*1000).pop()||links[0];
  if(active&&!active.hasAttribute('aria-current')){
    for(const a of links)a.removeAttribute('aria-current');
    active.setAttribute('aria-current','step');
    const side=active.parentElement;
    if(active.offsetTop<side.scrollTop||active.offsetTop+active.offsetHeight>side.scrollTop+side.clientHeight)
      side.scrollTop=active.offsetTop-side.clientHeight/3;
  }
},true);
