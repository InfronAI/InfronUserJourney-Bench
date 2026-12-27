// The same group film can supply multiple searches. Seek to the actual chapter
// and pause at its boundary unless the reader requests continuous playback.
function guidePlayback(c){
  const row=D.coverageRun?.rows[c.id],s=row?.chapter;
  if(!s)return '';
  const rec=D.coverageRun.films[s.film],d=D.guides.docs[s.doc];
  const pair=rec.steps.slice(s.first-1,s.first+1);
  const action=(step,title)=>`<button type="button" class="run-jump" data-chapter-step="${step.ms}">${icon('play',13)}${clock(step.ms)}　${esc(title)}</button>`;
  return `<section class="doc-replay" data-chapter="${c.id}">
    <div class="run-film-heading"><b>文档检索回放</b><span>${esc(rec.title)} · ${clock(s.ms)} – ${clock(s.end)}</span>
      <span>${esc(time(rec.began))}</span></div>
    <div class="doc-grid"><div class="doc-screen" data-chapter-video>
      <button class="doc-load" type="button" data-chapter-play>${icon('play',19)} 播放本项</button></div>
      <div><div>${ext(guideDoc(s.doc),d.title)}</div>
        <p>${s.count?'本页找到 '+s.count+' 处文本匹配':'当前页未找到完整检索词'}。全文命中 ${c.hits.length} 页。</p>
        ${pair.map((step,i)=>action(step,i?step.label:'查找 '+s.keyword)).join('')}
        <p><label><input type="checkbox" data-continuous> 连续播放整组</label></p>
        <div class="flexline">${download('gw/'+rec.movie,'整组录像')}${download('gw/'+rec.record,'检索步骤')}</div>
      </div></div>
    <small>本段核验公开文档，未据此判定功能通过或报错已复现。</small></section>`;
}
function mountGuideReplays(list){
  const start=(root,ms,play)=>{
    const row=D.coverageRun.rows[root.dataset.chapter];
    let video=$('video',root);
    const buttons=$$('[data-chapter-step]',root);
    const group=$('[data-continuous]',root);
    if(!video){
      video=document.createElement('video');
      video.controls=true;video.playsInline=true;video.preload='metadata';
      video.setAttribute('aria-label',row.id+' 文档核验录像');
      video.src='gw/'+row.movie;
      $('[data-chapter-video]',root).replaceChildren(video);
      video.addEventListener('play',()=>{
        for(const other of $$('video',list))if(other!==video)other.pause();
        if(!group.checked&&(video.currentTime*1000>=row.end-50||video.currentTime*1000<row.ms-100))video.currentTime=row.ms/1000;
      });
      video.addEventListener('timeupdate',()=>{
        const now=video.currentTime*1000;
        if(!group.checked&&!video.paused&&now>=row.end-50){
          video.pause();video.currentTime=(row.end-60)/1000;
        }
        const current=now<row.ms-100||now>=row.end?-1:now>=Number(buttons[1].dataset.chapterStep)?1:0;
        buttons.forEach((btn,i)=>btn.setAttribute('aria-current',String(current===i)));
      });
    }
    video.currentTime=ms/1000;
    if(play)video.play()?.catch(()=>{});
  };
  list.addEventListener('click',event=>{
    const btn=event.target.closest('[data-chapter-play],[data-chapter-step]');
    if(!btn)return;
    const root=btn.closest('[data-chapter]');
    start(root,Number(btn.dataset.chapterStep??D.coverageRun.rows[root.dataset.chapter].ms),true);
  });
  list.addEventListener('toggle',event=>{
    if(!event.target.matches('details.guide-case'))return;
    const root=$('[data-chapter]',event.target);
    if(!root)return;
    if(event.target.open){
      if(!$('video',root))start(root,D.coverageRun.rows[root.dataset.chapter].ms,false);
    }else $('video',root)?.pause();
  },true);
}
const sampleFor={G01:'JB01',G03:'JB01',G04:'JB03',G10:'JB02',G11:'JB02',G16:'JB02',B01:'JB01',B02:'JB08',
  API01:'JB06',B28:'JB08',F34:'JB01',F36:'JB08',L01:'JB01',L02:'JB08',X40:'JB07'};
function freshLink(id){
  const sample=sampleFor[id],live=D.coverageRun?.live;
  if(!live||!sample)return '';
  const note=({
    B01:'按目录单价复算，8 笔与日志实扣在六位小数上均一致。',
    B02:'相同输入和用量，Azure 计费系数 0.8，OpenAI 为 1。实扣分别为 0.000007 和 0.000009 美元。',
    API01:'加入 stop 后，输出由 693#END 变为 693。限制输出长度后，结束原因变为 length。未获得上游原始请求体。',
    G10:'收到 3 段正文、stop 和 [DONE]。另有 1 个输出 token 的截断对照。',
    G11:'3 段正文拼为 693#END，日志匹配 1 笔，扣费 0.000009 美元。',
    G16:'请求摘要匹配的日志仅有 1 条，实扣与回执一致。',
    G01:'临时密钥首笔请求返回 693，已核对扣费并撤销密钥。',
    G03:'首调返回 693，流式响应完整。输出上限对照返回 HTTP 200，结束原因却是 length。'
  })[id];
  const jump=link('#records/requests/'+sample,icon('play',14)+'看请求和后台对账 · '+sample,'inline');
  return note?`<aside class="fresh-note"><b>实调补测 · ${esc(time(live.began))}</b><p>${esc(note)}</p>${jump}</aside>`:jump;
}
function billingTabs(team){
  const {ledger}=D.faqRun;
  if(!ledger)return '';
  return `<nav class="explore-switch" aria-label="账单范围">
    ${link('#records/requests','团队用量 · '+ledger.activity.calls+' 笔','',team?'aria-current="true"':'')}
    ${link('#records/requests/JB01','文本接入对照 · '+D.coverageRun.live.rows.length+' 笔','',team?'':'aria-current="true"')}
  </nav>`;
}
function teamLedger(){
  const {activity,calls,cases}=D.faqRun.ledger;
  const rows=Object.entries(calls).sort((a,b)=>a[1].at.localeCompare(b[1].at)).map(([n,c])=>{
    const targets=cases[n].map(k=>link('#task/'+k+'/check',k,'inline')).join(' · ');
    const units=c.seconds!=null?c.seconds+' 秒':c.log.input+' / '+c.log.output;
    const actual=c.words?.map(w=>w[0]).join(' ')??c.output??(c.vectors?c.vectors.length+' 条向量':c.finish);
    return `<tr data-ledger-row="${esc(n)}">
      <th scope="row">${esc(n)}<small>${esc(time(c.at))}</small></th>
      <td>${targets}</td><td>${esc(c.request.model)}<small>${esc(c.route||'chat/completions')}</small></td>
      <td>HTTP ${c.http}<small>${esc(actual===''?'正文为空':String(actual||''))}</small></td>
      <td>${esc(units)}</td><td>$${esc(c.charged)}<small>${esc(c.ref)}</small></td>
    </tr>`;
  }).join('');
  return `<div class="directory-top"><h1>请求与账单</h1><div class="flexline">
    ${link('#records/faq',icon('left',14)+'全部记录','inline')}${download('gw/Infron-results.json','下载实测数据')}</div></div>
    ${billingTabs(true)}
    <section class="panel team-bills">
      <div class="run-meta"><b>单键对账</b><span>${activity.calls} 笔 · 合计 $${esc(activity.cost)}</span>
        <span>与 Activity 差额 $0</span><span>临时密钥已撤销</span></div>
      <p>按请求编号去重，临时密钥的每笔费用只计算一次。点击用例编号可查看验收结果和账单录像。</p>
      <div class="ledger-table"><table><thead><tr><th>请求</th><th>用例</th><th>模型与接口</th><th>实际返回</th><th>输入 / 输出或时长</th><th>金额与编号摘要</th></tr></thead>
        <tbody>${rows}</tbody></table></div>
    </section>`;
}
function liveDirectory(id){
  if(!id&&D.faqRun?.ledger)return teamLedger();
  const {films,live}=D.coverageRun;
  const active=live.rows.find(r=>r.id===id)||live.rows[0];
  const total=live.rows.length;
  const chooseSource=(code,title)=>`<button type="button" data-live-source="${code}" aria-pressed="${code==='LIVE01'}">${title}　${clock(films[code].durationMs)}</button>`;
  return `<div class="directory-top"><h1>文本请求与计费</h1><div class="flexline">
    ${link('#records/faq',icon('left',14)+'全部记录','inline')}${download('gw/Infron-coverage.json','回执与索引')}</div></div>
    ${billingTabs(false)}
    <section class="panel live-evidence" data-live-id="${active.id}">
      <div class="run-meta"><b>${esc(active.model)}</b><span>${esc(time(live.began))}（北京）</span>
        <span>${live.rows.filter(r=>r.passed).length} / ${total} 笔符合判据</span>
        <span>实扣 ${esc(live.charged)} 美元</span><span>临时密钥已撤销</span></div>
      <div class="live-pair">
        <div class="live-left">
          <div class="live-toggle">${chooseSource('LIVE01','发送请求')}${chooseSource('LOG01','后台日志')}</div>
          <video playsinline controls preload="metadata" aria-label="请求和后台核对录像" id="live-video"></video>
          <div class="run-film-heading" data-live-caption></div>
        </div>
        <div class="live-rows" aria-label="请求列表">${live.rows.map(r=>`<button type="button" data-live-sample="${r.id}">
          <b>${r.id}</b><span>${esc(r.label)}<small>${esc(r.provider)} · ${esc(r.finish)} · HTTP ${r.http}</small></span>
          <code>${esc(r.charged)}</code>${icon('play',14)}</button>`).join('')}</div>
      </div>
      <div data-live-receipt></div>
      <details class="live-bounds"><summary>实验范围与计费核对</summary>
        <p>在主账号个人空间使用本次临时密钥。请求录像展示本地测试控制台发送的真实请求，后台录像按摘要对应的编号查看 Infron 日志。两段录像按各自时钟记录，密钥创建和展示未录屏。</p>
        <p>8 笔均按实际供应商的目录价复算。日志合计 ${esc(live.charged)} 美元，余额减少 ${esc(live.delta)} 美元，授权上限 ${esc(live.cap)} 美元。${esc(time(live.clearedAt))} 已复查密钥移除。</p>
        <p>输出变化可以验证部分参数的行为。相同答案不能证明 temperature、top_p 被完整透传，上游接收的原始请求体仍缺少直接证据。</p>
      </details>
    </section>`;
}
function mountLive(){
  if(!$('[data-live-id]'))return;
  const {films,live}=D.coverageRun,box=$('[data-live-id]'),video=$('#live-video',box);
  const sources=$$('[data-live-source]',box),buttons=$$('[data-live-sample]',box);
  let source='',current='',targetTime=null;
  const receipt=id=>{
    if(id===current)return;
    current=id;
    const row=live.rows.find(r=>r.id===id);
    for(const b of buttons)b.setAttribute('aria-current',String(b.dataset.liveSample===id));
    const range=films[source].cases.find(c=>c.id===id);
    $('[data-live-caption]',box).innerHTML=`<strong>${id}　${esc(row.label)}</strong><span>${clock(range.ms)} – ${clock(range.end)}</span>
      ${download('gw/'+films[source].movie,'下载录像')}${download('gw/'+films[source].record,'步骤')}`;
    const fields=[['预期',row.expected==='length'?'1 token · length':row.expected],['实际输出',row.output],['结束原因',row.finish],
      ['日志匹配',row.log.matches+' 笔'],['输入 / 输出',row.prompt+' / '+row.completion+' token'],['实扣',row.charged+' 美元']];
    $('[data-live-receipt]',box).innerHTML=`<h2>${id}　${esc(row.label)}</h2>
      <div class="run-details">${fields.map(([a,b])=>`<div><small>${esc(a)}</small><b>${esc(b)}</b></div>`).join('')}</div>
      <p>${esc(row.provider)} · 单价按百万 token 计　（${row.prompt} × ${esc(row.inputRate)} + ${row.completion} × ${esc(row.outputRate)}）÷ 1,000,000 = ${esc(row.estimate)} 美元。计费系数 ${esc(row.factor)}，按六位小数复算差额 ${esc(row.delta)} 美元。</p>
      ${row.stream?`<p>正文 ${row.pieces.length} 段，首段 ${row.pieces[0]?.ms} ms，${row.done?'收到':'未收到'} [DONE]。</p>`:''}
      <small>请求摘要 ${esc(row.ref)} · 请求 ${esc(time(row.at))} · 日志 ${esc(time(row.log.at))}</small>
      <details><summary>查看输入和逐项判定</summary><code>POST /v1/chat/completions</code>
        <pre>${esc(JSON.stringify(row.input,null,2))}</pre><div class="flexline">${Object.entries(row.checks).map(([k,v])=>`<span>${esc(k)} · ${v?'通过':'未通过'}</span>`).join('')}</div></details>`;
  };
  function selectClip(key,id,play){
    if(source!==key){
      source=key;current='';
      video.pause();
      video.poster='gw/'+films[source].poster;
      video.src='gw/'+films[source].movie;
      sources.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.liveSource===key)));
    }
    receipt(id);
    targetTime=films[key].cases.find(c=>c.id===id).ms/1000;
    video.currentTime=targetTime;
    if(play)video.play()?.catch(()=>{});
  }
  video.onloadedmetadata=()=>{if(targetTime!==null)video.currentTime=targetTime};
  video.onseeked=()=>{targetTime=null};
  video.ontimeupdate=()=>{
    if(video.seeking||!source||targetTime!==null&&Math.abs(video.currentTime-targetTime)>.45)return;
    targetTime=null;
    const item=films[source].cases.filter(c=>c.ms<=video.currentTime*1000+2).at(-1);
    if(item)receipt(item.id);
  };
  for(const b of sources)b.onclick=()=>selectClip(b.dataset.liveSource,current,!video.paused);
  for(const b of buttons)b.onclick=()=>{
    selectClip(source,b.dataset.liveSample,true);
    replaceReportUrl('#records/requests/'+current);
  };
  selectClip('LIVE01',box.dataset.liveId,false);
}
