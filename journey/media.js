/* Runs inline with the report. All media URLs are relative to index.html. */
const timecode = (ms, precise=false) => {
  const s = Math.max(0, Math.floor(ms/1000));
  const two = n => String(n).padStart(2,"0");
  return two(Math.floor(s/60)) + ":" + two(s%60) +
    (precise ? "." + String(Math.floor(ms%1000)).padStart(3,"0") : "");
};
const evidenceLabels = {
  recorded:"网页实录", video_without_ui_index:"仅有步骤索引", partial:"中断片段", degraded:"交互缺帧 · 不完整",
  variable_fps:"可变帧率",
  capture_delay:"采集延迟", short_end:"结束画面较短", missing:"录像缺失", events:"事件记录"
};
const videoRows = batches.flatMap(b=>b.runs.filter(r=>r.recording).map(r=>({
  b,r,m:r.recording,t:{...tasks[r.task_id],...r.scenario},again:!!b.environment.followup_of
})));
const byRun = new Map(videoRows.map(row=>[row.r.run_id,row]));
const forTask = id => videoRows.filter(row=>row.t.id===id);
const withNote = row => row.r.evidence!=="recorded" || row.m.max_interval_ms>2500;
// Select a convenient viewing copy without consulting its grade.
function recommendation(row) {
  const m = row.m;
  return [m.partial?7:m.degraded_gaps?.length?6:m.index_lost?5:m.variable_timing?4:m.input_gaps?.length||m.navigation_gaps?.length?3:m.reviewed_end?2:m.start_gaps?.length?1:0,
          m.max_interval_ms>2500?1:0,Number(row.again),m.max_interval_ms];
}
function compareCopies(a,b) {
  const p = recommendation(a), q = recommendation(b);
  for (let i=0;i<p.length;i++) if (p[i]!==q[i]) return p[i]-q[i];
  return 0;
}
const choices = Object.keys(tasks).map(k=>forTask(k).sort(compareCopies)[0]).filter(Boolean);
const asset = path => $("asset-"+path);
const packaged = !!document.querySelector('[id^="asset-media/"][id$=".mp4"]');
const inlineFile = path => {
  const encoded=asset(path).textContent;
  const data=Uint8Array.fromBase64 ? Uint8Array.fromBase64(encoded) :
    Uint8Array.from(atob(encoded),letter=>letter.charCodeAt(0));
  const type=path.endsWith(".mp4")?"video/mp4":path.endsWith(".csv")?"text/csv;charset=utf-8":"application/json";
  return URL.createObjectURL(new Blob([data],{type}));
};
let playingURL=null;
function releaseMovie() {
  const film=$("recording");
  if (film) { film.pause(); film.removeAttribute("src"); }
  if (playingURL) URL.revokeObjectURL(playingURL);
  playingURL=null;
}
function sourceURL(path) {
  if (!asset(path)) return path;
  playingURL=inlineFile(path);
  return playingURL;
}
const posterURL = path => asset(path) ? "data:image/jpeg;base64,"+asset(path).textContent : path;
document.addEventListener("click", e=>{
  const file=e.target.closest("a[download]");
  if (!file) return;
  const path=file.getAttribute("href");
  if (!path || !asset(path)) return;
  e.preventDefault();
  const url=inlineFile(path);
  const save=document.createElement("a");
  save.download=file.download || path.split("/").pop();
  save.href=url;
  save.click();
  setTimeout(()=>URL.revokeObjectURL(url),60000);
});
const displayCopy = row => row.again ? "复测 "+row.b.batch.slice(0,4) : "首轮 "+row.b.batch.slice(0,4);
const mediaLabel = row => row.r.evidence==="recorded" && row.m.max_interval_ms>2500 ?
  "静止间隔" : evidenceLabels[row.r.evidence] || "网页实录";
const movieFile = (r, kind="path") => {
  const path=r.recording[kind];
  if (kind==="path" && !packaged && location.protocol==="file:")
    return `<a class="button" target="_blank" rel="noopener" href="${text(path)}">打开 MP4 ↗</a>`;
  return `<a class="button" href="${text(path)}"
    download="${text(r.task_id)}-${r.run_id}.${kind==="path" ? "mp4" : "json"}">↓ ${kind==="path" ? "MP4" : "交互 JSON"}</a>`;
};

function movieGrid() {
  const term = $("movie-query").value.toLowerCase().trim();
  const filter = $("movie-filter").value;
  const totalMs=videoRows.reduce((sum,row)=>sum+row.m.duration_ms,0);
  $("movie-count").textContent = videoRows.length ?
    `${choices.length} 个场景　/　${videoRows.length} 段标签页录像　/　总时长 ${timecode(totalMs)}　/　H.264 · 无声` :
    "当前运行库还没有网页实录。";
  $("movie-note").textContent = filter==="best" ?
    "优先显示步骤和画面齐全的录像，同等条件选择首轮。此处的选片不影响批次统计。" :
    "录制来自本地模拟网页，保留原速等待。复测单独列出，点击封面可按步骤回看。";
  const source = filter==="best" ? choices : videoRows;
  const results = source.filter(row=>{
    const {r,t,b,again}=row;
    if (filter==="original" && again || filter==="again" && !again ||
        filter==="issues" && !withNote(row) ||
        filter==="user" && !r.events.some(e=>e.actor==="user") ||
        filter==="failed" && r.status==="PASS") return false;
    const haystack=[t.id,t.name,t.title,t.goal,t.role,r.run_id,b.batch,b.model,
      ...r.events.map(e=>JSON.stringify([e.action,e.view]))].join(" ");
    return !term || haystack.toLowerCase().includes(term);
  });
  $("movie-match").textContent = `显示 ${results.length} 段`;
  $("movie-grid").innerHTML=results.map(row=>{
    const {b,r,t,m}=row;
    const title = t.id+" · "+t.title;
    return `<div class="panel movie-card">
      <button class="thumbnail" data-open-run="${r.run_id}" aria-label="查看 ${text(title)} ${displayCopy(row)}">
        <img width="${m.width}" height="${m.height}" loading="lazy" src="${text(posterURL(m.poster))}" alt="">
        <span class="play-dot" aria-hidden="true">▶</span><span class="duration">${timecode(m.duration_ms)}</span>
      </button>
      <div class="movie-info">
        <div class="row"><b class="id">${t.id}</b><small>${displayCopy(row)} · ${r.result.steps} 步</small>${badge(r.status)}</div>
        <button class="card-title" data-open-run="${r.run_id}">${text(t.title)}</button>
        <div class="spread"><small class="${withNote(row)?"warn":""}">${mediaLabel(row)} · ${text(b.model.split("/").pop())}</small>${movieFile(r)}</div>
      </div>
    </div>`;
  }).join("") || '<div class="panel empty">没有符合条件的录像。</div>';
}
function goToRecording(id) {
  const row=byRun.get(id);
  if (!row) return;
  chooseBatch(row.b.batch,row.t.id,row.r.attempt);
  $("player")?.scrollIntoView({block:"center"});
}
$("movie-query").oninput = movieGrid;
$("movie-filter").onchange = movieGrid;

function issueText(row) {
  const {m}=row, notes=[];
  if (m.partial) notes.push("浏览器连接中断，只录到中断前的操作。此轮保留阻塞判定。");
  if (m.index_lost) notes.push("已从本轮原始帧恢复至提交完成页。细粒度索引丢失，跳转以业务提交时间为准。");
  if (m.variable_timing) {
    const [a,b] = m.variable_timing.holds_ms.reduce((p,q)=>p[1]-p[0]>q[1]-q[0]?p:q);
    notes.push(`早期编码使用可变帧率，部分操作画面会延迟或跳过。最长停留 ${timecode(a,true)}–${timecode(b,true)}。可切换到同题的其他实录。`);
  }
  if (m.reviewed_end && m.duration_ms-m.cues.at(-1).frame_ms<400)
    notes.push("提交回执停留较短，选择最后一步可暂停查看。");
  const gap = (list,label)=>(list||[]).forEach(([a,b])=>notes.push(
    `${label} ${timecode(a,true)}–${timecode(b,true)}。`));
  gap(m.start_gaps,"首屏采集延迟");
  gap(m.end_gaps,"结束页采集延迟");
  gap(m.input_gaps,"输入框画面更新延迟");
  gap(m.navigation_gaps,"导航画面缺帧，已人工核对切换前后画面");
  gap(m.degraded_gaps,"交互画面缺失，仅可复核索引，不能作为完整录像");
  gap(m.idle_gaps,"画面更新间隔较长，期间未记录新操作或反馈");
  return notes.join(" ");
}
const uiKinds = {click:"点击", input:"输入", change:"更改", scroll:"滚动", submit:"提交", focus:"聚焦", toggle:"切换"};
const areaNames = {market:"模型市场",chat:"Chat 测试台",logs:"活动日志",settings:"项目设置",
  quote:"向用户报价",finish:"提交结果",feedback:"反馈区",page:"页面",history:"历史记录",document:"页面"};
function targetName(key) {
  const [area,field]=key.split(".");
  if (area==="nav") return areaNames[field]||field;
  if (area==="op") return values[field]||field;
  return field ? (areaNames[area]||values[area]||area)+" · "+(fields[field]||field) : areaNames[area]||area;
}
function stepName(e) {
  if (e.actor==="user") return "用户新指令";
  if (e.actor==="environment") return "题面";
  if (e.action.op==="set" && ["model","base_url"].includes(e.action.key)) return "保存接入配置";
  return values[e.action.op] || e.area;
}
function traceOnly(run, source) {
  if (!run.run_id) return "";
  const message = run.evidence==="missing" ? "本轮应录视频缺失，现有证据仅含业务事件。"
    : source.driver==="reference" ? "参考脚本执行记录" :
      source.driver==="codex-session" ? "本机 JSONL 会话保留了逐步操作与反馈，未采集网页视频。"
    : "本轮保存了交互事件，未采集网页视频。";
  return `<div class="spread trace-only"><span>${message}</span>
    <button id="trace-save" class="button">↓ 交互 JSON</button></div>`;
}
function downloadTrace(run, source) {
  const data = {model:source.model,actor:source.actor,driver:source.driver,environment:source.environment,
    task:tasks[run.task_id],...run};
  const element=document.createElement("a");
  element.download=run.task_id+"-"+run.run_id+".json";
  const url = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
  element.href=url;
  element.click();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}
function mediaPanel(run, source) {
  const row=byRun.get(run.run_id);
  if (!row) return traceOnly(run,source);
  const {m,r}=row;
  const issues=issueText(row);
  const copies=forTask(r.task_id).sort((a,b)=>a.b.created.localeCompare(b.b.created));
  const positions=m.interactions.map((item,i)=>{
    const point=item.kind==="click" ? "("+item.x+", "+item.y+")" :
      item.kind==="scroll" ? "位置 "+item.scroll : "";
    return `<button class="ui-entry" data-jump="${item.ms}" data-index="${i}">
      <span class="mono">${timecode(item.ms,true)}</span><span>${uiKinds[item.kind]}</span>
      <span>${text(targetName(item.target))}</span><small>${text(point)}</small></button>`;
  }).join("");
  return `<div id="player">
    <div class="spread video-head"><div class="row"><h3>${m.partial ? "中断前实录":"网页实录"}</h3>
      <small>${timecode(m.duration_ms,true)} · ${m.width} × ${m.height} · 无声</small></div>
      <div class="row">${movieFile(r)}${movieFile(r,"trace")}</div></div>
    ${copies.length>1?`<div class="row copy-list"><small>同题录像</small>${copies.map(v=>
      `<button data-open-run="${v.r.run_id}" class="${v===row?"active":""}" aria-pressed="${v===row}">${displayCopy(v)} · ${mediaLabel(v)}</button>`).join("")}</div>`:""}
    ${issues?`<p class="movie-warning">${text(issues)}</p>`:""}
    <div class="film">
      <video id="recording" controls playsinline preload="metadata" poster="${text(posterURL(m.poster))}"
        src="${text(sourceURL(m.path))}" width="${m.width}" height="${m.height}"
        aria-label="${r.task_id} · ${text(row.t.title)} 标签页实录">可通过上方 MP4 链接下载。</video>
    </div>
    <p class="movie-warning" id="media-error" hidden>视频无法播放。请确认 media 文件夹和报告位于同一目录，或下载 MP4 后在本机打开。</p>
    <div class="spread video-status">
      <div class="row"><span id="video-time" class="mono">00:00.000</span><b id="video-event"></b></div>
      <div class="row"><button class="button" id="play-action">回看操作</button>
      <select aria-label="播放速度" id="playback-rate">${[0.5,1,1.5,2,4].map(n=>`<option value="${n}" ${n===1?"selected":""}>${n}×</option>`).join("")}</select></div>
    </div>
    <div class="chapters" aria-label="按步骤跳转">${m.cues.map((c,i)=>
      `<button data-cue="${i}" class="${c.actor==="user"?"user":""}" title="${timecode(c.ms,true)} · ${text(stepName(r.events[i]))}">
        <span>${timecode(c.ms)}</span>${text(stepName(r.events[i]))}</button>`).join("")}</div>
    ${positions?`<details class="ui-data"><summary>网页操作记录 · ${m.interactions.length} 条 <small>定位点击、输入与滚动</small></summary>
      <div class="ui-list">${positions}</div></details>`:""}
    <details class="ui-data"><summary>录像来源与文件校验 <small>${r.run_id}</small></summary>
      <p>本机模拟网页 · Chromium 标签页采集 · 常速编码 · ${m.source_frames} 张来源画面 · ${m.codec} / ${m.variable_timing?"可变帧率，平均 "+m.variable_timing.mean_fps:m.fps} fps</p>
      <p>实际采集 ${timecode(m.captured_ms,true)}，输出 ${timecode(m.duration_ms,true)}。画面最长间隔 ${text(sec(m.max_interval_ms))}。录像包括题面准备和结束停留，计分耗时按业务动作计算。</p>
      <p>画面和脱敏事件分开保存。网页操作标记只含控件、时间和位置，输入值可能显示在录像里。</p>
      <div class="hash">MP4 SHA-256　<code>${m.sha256}</code></div>
      <div class="hash">事件 SHA-256　<code>${m.trace_sha256}</code></div>
      <div class="hash">时间轴 SHA-256　<code>${m.timeline_sha256}</code></div>
    </details>
  </div>`;
}

function connectMedia(run,source,selectStep) {
  const movie=$("recording");
  if (!movie) {
    if ($("trace-save")) $("trace-save").onclick=()=>downloadTrace(run,source);
    return null;
  }
  const m = run.recording;
  const tabs = [...$("player").querySelectorAll("[data-cue]")];
  const rows = [...$("player").querySelectorAll(".ui-entry")];
  let lastMark=-1, selected=null, frame;
  const pin = ms => Math.max(0,Math.min(ms,m.duration_ms-(m.variable_timing ? 15 : 65)));
  function highlight(i) {
    tabs.forEach((el,j)=>{
      el.classList.toggle("current",i===j);
      el.setAttribute("aria-pressed",String(i===j));
    });
    const panel=tabs[i].parentElement;
    if (tabs[i].offsetLeft<panel.scrollLeft ||
        tabs[i].offsetLeft+tabs[i].offsetWidth>panel.scrollLeft+panel.clientWidth)
      panel.scrollLeft=tabs[i].offsetLeft-10;
    $("play-action").textContent = i? "回看操作" : "从头播放";
  }
  function update() {
    if (!movie.isConnected || movie.error) return;
    const ms=Math.round(movie.currentTime*1000);
    $("video-time").textContent=timecode(ms,true);
    let step=0;
    if (movie.paused && selected && Math.abs(ms-selected.ms)<80) step=selected.i;
    else {
      for (let j=1;j<m.cues.length && m.cues[j].ms<=ms+8;j++) step=j;
    }
    if (index!==step) {selectStep(step);highlight(step);}
    let j=m.interactions.length-1;
    while (j>=0 && m.interactions[j].ms>ms+8) j--;
    if (lastMark!==j) {
      rows[lastMark]?.classList.remove("live");
      rows[j]?.classList.add("live");
      lastMark=j;
      const el=rows[j];
      if (el?.closest("details").open && !movie.paused) {
        const box=el.parentElement;
        if (el.offsetTop<box.scrollTop || el.offsetTop+el.offsetHeight>box.scrollTop+box.clientHeight)
          box.scrollTop=el.offsetTop-55;
      }
    }
    const marker=m.interactions[j];
    const caption=marker && ms-marker.ms<950 ? uiKinds[marker.kind]+" · "+targetName(marker.target) :
      stepName(run.events[step]);
    if ($("video-event").textContent!==caption) $("video-event").textContent=caption;
  }
  function seek(ms,i=null,play=false) {
    const to=pin(ms);
    movie.pause();
    selected=i==null ? null : {i,ms:to};
    movie.currentTime=to/1000;
    if (i!=null) {selectStep(i);highlight(i);}
    if (play) movie.play().catch(()=>{ if (movie.error) $("media-error").hidden=false; });
  }
  function jump(i) {
    const cue=m.cues[i];
    const point=(cue.frame_ms??cue.ms+200)+70;
    const hold=m.variable_timing?.holds_ms.find(([start,end])=>start<point && point<end);
    seek(hold ? Math.min(m.duration_ms-15,hold[1]+10) : point,i);
  }
  function renderFrame() {
    if (!movie.isConnected || movie.paused) return;
    update();
    frame=requestAnimationFrame(renderFrame);
  }
  $("player").onclick=e=>{
    const target=e.target.closest("button");
    if (!target) return;
    if (target.dataset.cue!=null) jump(Number(target.dataset.cue));
    if (target.dataset.jump!=null) seek(Number(target.dataset.jump)+35);
  };
  $("play-action").onclick=()=>seek(index?m.cues[index].ms-1100:0,null,true);
  $("launch-player").onclick=()=>{
    $("player").scrollIntoView({block:"start"});
    movie.play().catch(()=>{$("media-error").hidden=false;});
  };
  $("playback-rate").onchange=e=>{ movie.playbackRate=Number(e.target.value); };
  movie.addEventListener("play",()=>{selected=null;cancelAnimationFrame(frame);renderFrame();});
  movie.addEventListener("pause",()=>{cancelAnimationFrame(frame);update();});
  movie.addEventListener("seeked",update);
  movie.addEventListener("timeupdate",update);
  movie.addEventListener("error",()=>{if (movie.isConnected) $("media-error").hidden=false;});
  if (movie.error) $("media-error").hidden=false;
  highlight(0);
  update();
  return jump;
}
