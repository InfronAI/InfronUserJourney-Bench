const resultPoint=s=>Math.max(s.visible,s.until-300);
const actionName={tab:'切换标签',open:'进入',input:'输入',click:'点击',keyboard:'按键',inspect:'核对',scroll:'滚动',reload:'刷新',navigate:'跳转',fill:'输入',select:'选择',hover:'悬停',back:'返回',press:'按键',switch:'切换',observe:'观察'};
function videos(){
  app.innerHTML=head(D.product+' 操作录像',`${filmTasks.length} 条浏览器实录。AI 按角色操作真实网站，点击和按键在画面中标出。`)+
    `<div class="filters">${queryBox('搜索录像、角色或编号',filters.term)}${scenesFilter()}${roleFilter()}${phaseFilter()}${btn('reset',icon('reset',16)+' 重置','text-btn')}</div><div id="movie-list"></div>`;
  refreshVideos();
}
function refreshVideos(){
  const list=filmTasks.filter(t=>(!filters.scene||sceneOf(t.id).id===filters.scene)&&taskMatch(t));
  $('#movie-list').innerHTML=list.length?`<div class="movie-grid">${list.map(t=>{
    const p=people[t.role];
    return `<a href="#watch/${t.id}" class="panel movie-card">
      <div class="poster ${t.device}"><img src="${assets}records/${t.id}.jpg" alt="" loading="lazy"><i>${icon('play',21)}</i><time>${duration(t)}</time></div>
      <div class="card-text"><small>${esc(sceneOf(t.id).name)} · ${phase[t.phase]} · ${t.id}</small><h3>${esc(t.title)}</h3>
      <div class="flex">${avatar(p,'tiny')}<span>${esc(p.actor)} · ${esc(p.name)}</span><small>${t.movie.steps.length} 步</small></div></div>
    </a>`;
  }).join('')}</div>`:noResults('该范围还没有操作录像。可回到测试场景查看原始步骤和截图。');
}
const returnTo=t=>`<a class="crumb" href="#scenes/${sceneOf(t.id).id}">${icon('back')}${esc(sceneOf(t.id).name)}</a>`;
const summaryLine=t=>`<div class="byline">${avatar(people[t.role],'tiny')}<strong>${esc(people[t.role].actor)} · ${esc(people[t.role].name)}</strong><i></i>${phase[t.phase]}<i></i>${device(t)}</div>`;
function taskHeader(t,selected){
  const tabs=[['watch','video','操作录像'],['evidence','pic',evidenceName],['task','list','任务与结论']];
  return `<div class="bread">${returnTo(t)}<span>/</span>${t.id} ${subtaskLink(t)} ${experiment()}</div>
    <div class="heading task-heading"><div><h1>${esc(t.title)}</h1>${summaryLine(t)}</div>
    <div class="switch">${tabs.filter(([k])=>k==='task'||(k==='watch'?t.movie:t.steps.length)).map(([k,i,l])=>`<a href="#${k}/${t.id}" ${k===selected?'aria-current="page"':''}>${icon(i,16)}${l}</a>`).join('')}</div></div>
    <div class="brief"><b>任务目标</b><span>${esc(t.goal)}</span></div>`;
}
function taskView(t){
  const p=people[t.role];
  app.innerHTML=taskHeader(t,'task')+`<div class="cols">
  <section class="panel padded"><h2>这次怎么测</h2><dl class="facts">
    ${[['角色背景',p.context],['操作习惯',p.style],['访问入口',t.via],['操作边界',p.boundary],['上次经历',t.memory]].filter(x=>x[1]).map(([k,v])=>`<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}
    <dt>起点</dt><dd><code>${t.steps.length?esc(D.origin+t.path):'未进入任务页面'}</code></dd></dl>
    ${t.prior?`<a class="related" href="#task/${t.prior}">上次任务 · ${esc(tasks[t.prior].title)}${icon('right')}</a>`:''}
    <div class="flex links">${t.movie||t.steps.length?timeTag(t):''}${btn('export-task',icon('download',15)+' 导出题面')}</div>
  </section>
  <section class="panel padded"><div class="between"><h2>${reviewName}</h2>${mark(t)}</div>
    <p class="review-text">${esc(t.review)}</p>
    ${t.blocked_reason?`<p class="review"><strong>受限原因</strong> ${esc(t.blocked_reason)}</p>`:''}
    ${t.related?`<a class="related" href="#watch/${t.related[0]}/${t.related[1]}">看相关任务 ${t.related[0]} 的实录 · ${esc(tasks[t.related[0]].title)} ${icon('right',14)}</a>`:''}
    ${checklist(t)}
    ${issueFor(t).length?'<h4>关联问题</h4>'+related(t):''}
  </section></div>
  <section class="panel padded separated"><h2>同一角色的其他任务</h2>${D.tasks.filter(x=>x.role===t.role&&x!==t).map(x=>`<a href="#task/${x.id}" class="related"><b>${x.id}</b>${phase[x.phase]} · ${esc(x.title)}${icon('right')}</a>`).join('')}</section>
  <details class="panel padded separated"><summary>任务数据与原始记录 JSON</summary>${jsonView(t)}</details>`;
}
let activeStep=-1,detailMode='steps',autoFollow=true,movieObject=null;
function releaseMedia(){
  cancelAnimationFrame(animFrame);
  releasePair();
  const v=$('#film');
  if(v){v.pause();v.removeAttribute('src');v.load();}
  if(movieObject){URL.revokeObjectURL(movieObject);movieObject=null;}
}
function recordPanel(t,isVideo){
  const take=t.movie,steps=isVideo?take.steps:t.steps;
  const title=isVideo?'录像时间线':isOR?'操作步骤':'初测步骤';
  return `<aside class="panel timeline">
    <div class="between timeline-h"><h2>${title}<small>${steps.length} 步</small></h2>
    ${isVideo?btn('follow','跟随播放','text-btn','aria-pressed="true"'):''}</div>
    <div class="steps" id="steps" aria-label="${title}">
      ${steps.map((s,i)=>`<button class="step" data-act="step" data-i="${i}">
        <span class="track"><i>${i+1}</i></span><span class="step-content">
        <span class="row-top"><strong>${esc(s.label||s.action)}</strong><time>${isVideo?clock(s.ms):pad(i+1)}</time></span>
        <span class="step-desc">${esc(isVideo?s.result:s.note)}</span>
      </span></button>`).join('')}
    </div></aside>`;
}
function focusStep(t,index,isVideo,follow){
  const s=(isVideo?t.movie.steps:t.steps)[index];
  if(!s||activeStep===index)return;
  activeStep=index;
  const list=$('#steps'),target=$('[data-i="'+index+'"]',list);
  for(const n of $$('.step',list))n.removeAttribute('aria-current');
  target.setAttribute('aria-current','step');
  if(follow&&autoFollow&&list.clientHeight<list.scrollHeight){
    const b=target.getBoundingClientRect(),a=list.getBoundingClientRect();
    if(b.bottom>a.bottom-6||b.top<a.top+4)list.scrollTop+=b.top-a.top-14;
  }
  if(isVideo){
    $('#caption').innerHTML=`<span class="seq">${pad(index+1)}</span><div><strong>${esc(s.label)}</strong><p>${esc(s.why)}</p></div>${btn('result-point','看这步结果','text-btn')}`;
    for(const m of $$('.cue'))m.classList.toggle('on',Number(m.dataset.i)===index);
  }else{
    $('#frame').src=shot(s);$('#frame').alt=s.action;
    $('#caption').innerHTML=`<span class="seq">${pad(index+1)}</span><div><strong>${esc(s.action)}</strong><p>${esc(s.note)}</p></div>`;
    $('#counter').textContent=pad(index+1)+' / '+pad(t.steps.length);
    $('[data-act=prev]').disabled=index===0;$('[data-act=next]').disabled=index===t.steps.length-1;
  }
  $('#source-path').textContent=s.path;
}
function stepAt(t,ms){
  let i=0;while(i<t.movie.steps.length-1&&t.movie.steps[i+1].ms<=ms+30)i++;
  return i;
}
function stepTo(t,index,play=false){
  const isVideo=routeName==='watch',steps=isVideo?t.movie.steps:t.steps;
  if(!steps[index])return;
  if(isVideo){
    const v=$('#film');
    if(v.readyState<1)return;
    if(!play)v.pause();
    v.currentTime=index>0?steps[index].ms/1000:0;
    if(play)v.play().catch(()=>{});
  }
  focusStep(t,index,isVideo,true);
  history.replaceState(null,'','#'+routeName+'/'+t.id+'/'+(index+1));
}
function stepResult(t){
  const v=$('#film'),s=t.movie?.steps[activeStep];
  if(!s||!v||v.readyState<1)return;
  const after=v.currentTime*1000>=s.visible;
  v.pause();v.currentTime=(after?s.ms:resultPoint(s))/1000;
  showOutcome(v,t);
}
function showOutcome(v,t){
  const s=t.movie.steps[activeStep],button=$('[data-act=result-point]');
  if(!s||!button)return;
  const after=v.currentTime*1000>=s.visible;
  const text=after?'回看动作':'看这步结果';
  if(button.textContent!==text)button.textContent=text;
  const info=$('#caption p');
  const detail=after?s.result:s.why;
  if(info.textContent!==detail)info.textContent=detail;
}
function watch(t,isVideo,start=0){
  activeStep=-1;autoFollow=true;
  const take=t.movie,steps=isVideo?take.steps:t.steps,viewSequence=serial;
  const video=isVideo?`<div class="screen video-screen ${t.device}">
        <video id="film" controls playsinline muted preload="metadata" poster="${assets}records/${t.id}.jpg" aria-label="${esc(t.title)} 实站操作录像" aria-describedby="caption"></video></div>
        <div class="cuebar" aria-label="跳到某个操作">${steps.map((s,i)=>`<button data-i="${i}" data-act="step" class="cue" style="flex:${(steps[i+1]?.ms||take.video.duration_ms)-s.ms}" title="${esc(s.label)}" aria-label="跳到第 ${i+1} 步"></button>`).join('')}</div>
        <div class="toolbar">
        ${btn('prev',icon('left',15)+' 上一步','slim')}${btn('next','下一步 '+icon('right',15),'slim')}
        ${dropdown('speed','播放速度',[['0.5','0.5×'],['0.75','0.75×'],['1','1×'],['1.5','1.5×'],['2','2×']],'1')}
        <a href="${assets}records/${t.id}.mp4" download>${icon('download',15)}MP4</a></div>`:`
        <button class="screen still ${t.device}" data-act="zoom" aria-label="放大步骤截图"><img id="frame" src="${shot(steps[start])}" alt=""><span>${icon('expand',18)}</span></button>
        <div class="toolbar">${btn('prev',icon('left',15)+' 上一步','slim')}<span id="counter"></span>${btn('next','下一步 '+icon('right',15),'slim')}
        ${btn('zoom',icon('expand',15)+' 原图','text-btn')}</div>`;
  app.innerHTML=taskHeader(t,isVideo?'watch':'evidence')+`
    <section class="media-head">
      <span class="media-tag ${isVideo?'capture':''}">${icon(isVideo?'video':'pic',15)}${isVideo?(isOR?'实站录像':'实站补录'):evidenceName}</span>
      <span>${isVideo?when(take.recorded)+' · '+esc(take.scope):when(t.steps[0].at)+(isOR?' · 选自本次实录的操作完成画面':' · 初测只保留步骤截图')}</span><code id="source-path"></code>
    </section>
    <div class="player-grid">
      <article class="panel player">${video}<div class="caption" id="caption"></div></article>
      ${recordPanel(t,isVideo)}
    </div>
    <div id="media-alert" role="status"></div>
    <div class="cols separated">
      <section class="panel padded"><div class="between"><h2>${isVideo?(isOR?'操作检查':'补录时的检查'):reviewName}</h2>${isVideo?'':mark(t)}</div>
        ${isVideo?`<p class="explain">这些检查只对应本次录像。整体结果和验收条件保留在「任务与结论」中。</p>
        ${take.checks.map(c=>`<button class="condition ${c.pass?'good':'bad'}" data-act="step" data-i="${c.step-1}"><i>${icon(c.pass?'check':'x',14)}</i><span>${esc(c.label)}</span><small>${c.pass?'符合':'不符合'} · ${clock(steps[c.step-1].ms)}</small></button>`).join('')}`:`<p class="review-text">${esc(t.review)}</p>${checklist(t)}`}</section>
      <section class="panel padded"><h2>${issueFor(t).length?'关联问题':'任务背景'}</h2>${related(t)||`<p class="review-text">${esc(people[t.role].context)}</p>`}
        <a class="related" href="#task/${t.id}">查看角色、任务与判定依据${icon('right')}</a>
        ${isVideo?`<a class="related" href="#evidence/${t.id}">查看 ${t.steps.length} 步${evidenceName}${icon('right')}</a>`:''}
      </section>
    </div>
    <details class="panel padded separated"><summary>${isVideo?'本次录像的操作日志':'步骤日志'} JSON</summary>
      <div class="flex links">${isVideo?`<a href="${assets}records/${t.id}.json" download>${icon('download')} 下载完整日志</a>`:btn('export-run','下载步骤记录')}</div>${jsonView(isVideo?take:t.steps)}</details>`;
  focusStep(t,start,isVideo,true);
  if(isVideo)loadVideo(t,start,viewSequence);
}
async function loadVideo(t,start,viewSequence){
  const v=$('#film'), url=assets+'records/'+t.id+'.mp4';
  const sync=()=>{
    if(viewSequence!==serial)return;
    const index=stepAt(t,v.currentTime*1000);
    focusStep(t,index,true,true);
    showOutcome(v,t);
    $('[data-act=prev]').disabled=!index;$('[data-act=next]').disabled=index===t.movie.steps.length-1;
  };
  v.addEventListener('timeupdate',sync);
  v.addEventListener('seeked',sync);
  v.addEventListener('loadedmetadata',()=>{
    if(start)v.currentTime=t.movie.steps[start].ms/1000;
    sync();
    if(autoPlay)v.play().catch(()=>{});
  });
  v.addEventListener('error',()=>{
    if(viewSequence!==serial)return;
    $('#media-alert').innerHTML=`<p>当前浏览器未能播放此录像。<a href="${url}" download>下载 MP4</a> 或 <a href="#evidence/${t.id}">查看步骤截图</a>。</p>`;
  });
  if(location.protocol==='file:'){v.src=url;return;}
  try{
    // The loopback server may not implement byte ranges. Blob URLs allow
    // arbitrary backwards and forwards jumps after one local read.
    const response=await fetch(url);
    if(!response.ok)throw Error('视频读取失败');
    const blob=await response.blob();
    if(viewSequence!==serial)return;
    movieObject=URL.createObjectURL(blob);v.src=movieObject;
  }catch{if(viewSequence===serial)v.src=url;}
}
