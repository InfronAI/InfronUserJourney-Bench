const verbs={open:'进入',press:'点击',link:'导航',back:'返回',query:'检索',key:'按键',focus:'定位',read:'阅读'};
function dialog(title,html){
  modal.innerHTML=`<div class="dialog-head"><h2 id="dialog-title">${esc(title)}</h2>${btn('dismiss',icon('x',21),'icon-btn','aria-label="关闭"')}</div>${html}`;
  if(!modal.open)modal.showModal();
}
function still(r,seq){
  const s=r.steps[seq-1];
  if(!s)return;
  $('video')?.pause();
  const url=`gw/${r.mediaDir||r.product+'/screens/'}${s.frame}.jpg`;
  dialog(prod(r.product)+' · '+r.task+' · 第 '+s.seq+' 步',`<img class="still" src="${url}" alt="${esc(s.label)}"><div class="dialog-caption"><b>${clock(s.still)}　${esc(s.label)}</b><p>${esc(s.result)}</p><div class="flexline">${download(url,'下载原帧')}${clip(r,s.seq,'从该步播放','btn primary')}</div></div>`);
}
function player(r,seq,compact=false){
  const t=tasks[r.task],scope=r.label||(r.supplement?'公开查阅':sceneTitle());
  const poster=r.poster||(r.mediaDir||r.product+'/records/')+r.task+'.jpg';
  const focus=Math.max(1,Math.min(r.steps.length,Number(seq)||1));
  const chapters=r.steps.map(s=>`<li><button data-seek="${s.seq}" ${s.seq===focus?'aria-current="step"':''}>
    <span class="step-index">${pad(s.seq)}</span><span class="step-text"><b>${esc(s.label)}</b><small>${[verbs[s.kind],r.refs?.some(ref=>Math.abs(ref)===s.seq)?'判定依据':r.also?.flat().includes(s.seq)?'补充依据':r.cited?.includes(s.seq)?'引用步骤':''].filter(Boolean).join(' · ')}</small></span><time>${clock(s.ms)}</time></button></li>`).join('');
  const view=`<div class="watch-grid"><div class="panel theater"><div class="video-area"><video id="movie" preload="metadata" playsinline muted controls poster="gw/${esc(poster)}" aria-label="${prod(r.product)} ${esc(t.title)}的浏览器操作录像"></video></div>
    <div class="controlbar"><div>${btn('prev',icon('left',16)+'上一步','text-btn')}${btn('next','下一步'+icon('right',16),'text-btn')}</div>
    <div>${select('speed','播放速度',[[0.5,'0.5×'],[1,'正常速度'],[1.5,'1.5×'],[2,'2×']],1)}${btn('current',icon('pic',15)+'看原帧','text-btn')}</div></div>
    <div id="caption" aria-live="polite"></div><div id="media-fail" hidden>本机无法播放。可下载 MP4 或核对下面的文字记录。</div></div>
    ${compact?`<details class="timeline"><summary>操作步骤 · ${r.steps.length} 步</summary><ol>${chapters}</ol></details>`:
      `<aside class="panel timeline"><h2>操作步骤 <small>${r.steps.length} 步 · ${clock(r.duration)}</small></h2><ol>${chapters}</ol></aside>`}</div>`;
  if(compact)return view;
  return view+`<section class="panel panel-body evaluation"><h2>任务结论</h2><p>${esc(r.observation)}</p><p class="record-scope">${esc(r.limit||D.findings[t.id]?.scope||r.scope)}</p>
      <ol>${t.criteria.map((c,i)=>{
        const ref=r.refs[i],related=r.also?.[i]||[];
        return `<li><span>${ref>0?icon('check',17):icon('info',17)} ${esc(c)}</span><div class="evidence-jumps">${ref?btn('landmark',`${ref>0?'满足':'此路径未找到'} · 第 ${Math.abs(ref)} 步 ${icon('play',12)}`,'text-btn',`data-seek="${Math.abs(ref)}"`):r.supplement?'<small>本次查阅未证实</small>':'<small>待复核</small>'}${related.map(k=>btn('landmark','第 '+k+' 步 '+icon('play',12),'more-step',`data-seek="${k}"`)).join('')}</div></li>`;
      }).join('')}</ol>
      ${r.supplement?`<div class="labeled bar"><b>可改进之处</b><p>${esc(r.fix)}</p></div><details><summary>查看受测者原始结论</summary><p>${esc(r.answer.conclusion)}</p><p>${esc(r.answer.gap)}</p></details>`:''}
      ${r.friction.map(f=>`<div class="labeled bar"><b>第 ${f.step} 步 · 操作观察</b><p>${esc(f.detail)}</p><p>建议验证　${esc(f.fix)}</p></div>`).join('')}
    </section>
    <details class="panel panel-body"><summary>录制信息、原帧与下载</summary><p>${esc(scope)} · ${time(r.began)}（上海） · ${esc(r.browser)} · ${esc(r.mode)}${typeof r.header==='boolean'?' · '+(r.header?'入口显示账户导航':'入口未检测到账户导航'):''}</p>
      ${r.captureNote?`<p>${esc(r.captureNote)}</p>`:`<p>浏览器传来 ${r.streamed} 个画面更新。${r.omitted?'已跳过 '+r.omitted+' 个异常更新，原始时间轴保持不变。':''}${r.aspect_omitted?'画幅比例异常 '+r.aspect_omitted+' 帧。':''}${r.magnified?'局部瞬时放大 '+r.magnified+' 帧。':''}${r.omitted?'局部滚动或指针移动可能不连贯。':''}最长采样间隔 ${r.maxGap} 毫秒。停留帧取自同一标签页。</p>`}
      ${r.supplement?`<p>${esc(D.supplementActor.agent)} ${esc(D.supplementActor.agent_version)} · ${esc(D.supplementActor.model)} · ${esc(D.supplementActor.effort)}。共 ${r.decisions.length} 次页面判断。步骤图与视频核对一致，按秒另抽查了 ${r.privacy.samples} 个时点。</p>`:''}
      <div class="flexline">${download('gw/'+r.movie,'下载 MP4')}${download('gw/'+r.record,'操作日志 JSON')}${btn('json',icon('code',16)+'查看判断依据')}</div>
      <details><summary>完整操作文字稿</summary><ol>${r.steps.map(s=>`<li><b>${clock(s.ms)}　${esc(s.label)}</b>　${esc(s.why)} ${esc(s.result)}　${s.path?ext(s.path,'来源'):''}</li>`).join('')}</ol></details></details>`;
}
let activeStep=0,film=null;
function startPlayer(r,seq,autoplay,evidenceLink,route){
  const v=$('#movie'),host=v.closest('.record-detail');
  let target=Number(seq)||1,seeking=false,playWhenReady=autoplay;
  film=r;activeStep=0;
  const mark=(which,scroll=false)=>{
    const s=r.steps[which-1];if(!s||activeStep===s.seq)return;
    activeStep=s.seq;
    const b=$('.timeline button[data-seek="'+s.seq+'"]');
    $$('.timeline button').forEach(el=>el.removeAttribute('aria-current'));b.setAttribute('aria-current','step');
    const list=$('.timeline ol');
    if(scroll&&list.scrollHeight>list.clientHeight){
      const pos=b.getBoundingClientRect(),box=list.getBoundingClientRect();
      if(pos.top<box.top||pos.bottom>box.bottom)list.scrollTop+=pos.top-box.top-list.clientHeight*.34;
    }
    const compact=host.classList.contains('journal-detail');
    $('#caption').innerHTML=`<div><span class="idtag">第 ${s.seq} 步</span><b>${esc(s.label)}</b>${!compact&&s.path?ext(s.path,'打开来源'):''}</div>`+
      (!compact&&s.why?`<p><span>目的</span>${esc(s.why)}</p>`:'')+
      (!compact||r.measurements||r.metrics?`<p><span>${esc(s.screen||'观察')}</span>${esc(s.result)}</p>`:'');
    $('[data-act=prev]').disabled=which===1;$('[data-act=next]').disabled=which===r.steps.length;
  };
  function seek(n,play=false){
    const s=r.steps[n-1];if(!s)return;
    target=n;mark(n,true);
    if(!v.readyState){playWhenReady=playWhenReady||play;return;}
    const to=(!play&&(n>1||evidenceLink)?(s.still??s.ms)/1000:n===1?0:s.ms/1000);
    seeking=Math.abs(v.currentTime-to)>.001;if(seeking)v.currentTime=to;
    if(play)v.play().catch(()=>{});
  }
  v.addEventListener('loadedmetadata',()=>{if(v.isConnected)seek(target,playWhenReady);});
  v.addEventListener('seeked',()=>{seeking=false;});
  function tick(){
    if(!seeking&&v.readyState&&v.isConnected){
      const pos=v.currentTime*1000;
      const s=r.steps.findLast(st=>st.ms<=pos+5)||r.steps[0];mark(s.seq,true);
    }
  }
  v.addEventListener('timeupdate',tick);
  v.addEventListener('error',()=>{if(v.isConnected)$('#media-fail').hidden=false;});
  $('#speed').onchange=e=>{v.playbackRate=Number(e.target.value);};
  host.onclick=e=>{
    const b=e.target.closest('[data-seek],[data-act]');if(!b)return;
    const act=b.dataset.act;
    if(act==='current')still(r,activeStep);
    if(act==='json'){v.pause();dialog('判断依据与步骤引用',`<pre class="json" tabindex="0">${esc(JSON.stringify({...r,criteria:tasks[r.task].criteria},null,2))}</pre>`);}
    if(b.dataset.seek||act==='next'||act==='prev'){
      const n=Number(b.dataset.seek)||activeStep+(act==='next'?1:-1);
      seek(n,true);replaceReportUrl(route+'/'+n);
      if(act==='landmark')$('.watch-grid').scrollIntoView({block:'start'});
    }
  };
  mark(target,true);
  v.src='gw/'+r.movie;
  onLeave=()=>{host.onclick=null;v.pause();v.removeAttribute('src');v.load();film=null;};
}
