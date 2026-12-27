"use strict";
const {tasks, batches, walk, study, catalog, criteria, examples} = JSON.parse(document.getElementById("data").textContent);
const $ = id => document.getElementById(id);
const text = value => String(value).replace(/[&<>"']/g, char => ({
  "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
})[char]);
const pretty = value => "<pre>" + text(JSON.stringify(value, null, 2)) + "</pre>";
const rate = value => value == null ? "—" : Number((100 * value).toFixed(1)) + "%";
const sec = ms => ms < 1 ? "<1 ms" : ms < 1000 ? ms + " ms" : (ms / 1000).toFixed(1) + " s";
const labels = {PASS:"通过", FAIL:"失败", BLOCKED:"阻塞", INVALID:"无效", ABANDONED:"放弃",
  PLANNED:"待执行", RUNNING:"未封存", UNSCORED:"未评分", NONE:"未测"};
const badge = status => `<span class="badge ${text(status)}">${labels[status] || text(status)}</span>`;
const actor = {agent:"被测模型", human:"参与者", script:"脚本对照"};
const driver = {local:"自由 JSON", chat:"对话接口", menu:"受限菜单", reference:"参考脚本", lookup:"示范查表",rule:"可见字段规则",stdio:"交互 Agent", human:"真人",
  "browser-human":"真人网页", "browser-agent":"网页 Agent", codex:"Codex CLI", "codex-session":"Codex 会话"};
const tasksSorted = Object.values(tasks).sort((a,b) => Number(b.suite === "journey") - Number(a.suite === "journey"));
const allRuns = group => group?.runs || [];
const getRun = (group, id, attempt=1) => allRuns(group).find(r => r.task_id === id && r.attempt === attempt);
const compatible = (a,b) => a.environment.study?.commitment === b.environment.study?.commitment;
const filmed = group => group?.environment?.video_required;
const mode = group => (filmed(group) ? (group.environment.followup_of ? "网页复测" : "网页实录") :
  group.driver === "codex-session" ?
  "Codex 会话 · " + (group.environment.context === "exposed" ? "已见题" : "独立参与") :
  group.driver === "codex" ? "Codex CLI" : group.surface === "page" ? "公开页快照" : driver[group.driver]);
const exposed = group => group?.environment.context === "exposed";
function label(group) {
  if (group.summary.study) return [mode(group),group.summary.study.planned+" 场",group.environment.study.commitment.slice(0,6)].join(" · ");
  const rounds = group.runs.length / group.summary.first;
  const precision = group.environment.generation?.match(/FP\d+/)?.[0];
  return [mode(group), group.surface === "page" && group.driver.startsWith("codex") && "公开页快照",
    precision, group.summary.first + " 题" + (rounds > 1 ? " × " + rounds : ""),
    group.environment.interruption && "中断"].filter(Boolean).join(" · ");
}
let group = batches.find(b => filmed(b) && !b.environment.followup_of && b.runs.some(r=>r.recording)) ||
            batches.find(b => b.actor === "agent" && b.summary.valid === tasksSorted.length) ||
            batches.find(b => b.actor === "agent" && b.summary.valid) || batches[0];
let current = (filmed(group) && getRun(group,"N1")?.recording ? "N1" :
  tasksSorted.find(t => getRun(group, t.id))?.id || tasksSorted[0].id);
let filter = "all";
let attempt = 1;
let showReference = false;
let exampleIndex = null;
let index = 0;
let timer;

function setView(view) {
  $("recording")?.pause();
  for (const section of document.querySelectorAll("main > section")) section.hidden = section.id !== view;
  for (const tab of document.querySelectorAll("nav button")) {
    tab.classList.toggle("active", tab.dataset.view === view);
    tab.setAttribute("aria-pressed", tab.dataset.view === view);
  }
  if (view === "compare") comparison();
  if (view === "walk") walkthrough();
  if (view === "movies") movieGrid();
}

function stats() {
  document.body.classList.toggle("filmed",!!filmed(group));
  $("scope").hidden = true;
  $("batch").innerHTML = batches.map(b =>
    `<option value="${b.batch}" ${group === b ? "selected" : ""}>${text(b.model.split("/").pop())} · ${label(b)} · ${b.batch.slice(0,4)}</option>`
  ).join("");
  if (!group) {
    $("caption").textContent = "尚无评测批次";
    $("stats").hidden = true;
    return;
  }
  const s = group.summary;
  const first = group.runs.filter(r => (r.scenario?.trial??r.attempt) === 1 && r.result && ["PASS","FAIL"].includes(r.status));
  const n = first.length;
  const spark = key => {
    const values = first.map(r => r.result[key]);
    const max = Math.max(1, ...values);
    if (max <= 1 || values.length > 24) return "";
    return `<div class="spark" aria-hidden="true">${values.map(x => `<i style="height:${Math.max(7,100*x/max)}%"></i>`).join("")}</div>`;
  };
  const stat = (name,value,note,bars="") =>
    `<div class="stat"><span class="muted">${name}</span><strong>${value}</strong><small>${note}</small>${bars}</div>`;
  $("caption").textContent = `${group.actor === "script" ? "脚本自检" : group.surface === "page" ? "公开页字段快照" : "本地模拟环境"}　/　${group.created.slice(0,10)}　/　${actor[group.actor]} ${group.model}`;
  if (filmed(group)) {
    const clips = group.runs.filter(r=>r.recording);
    const nParts = clips.filter(r=>r.recording.partial).length;
    const other = group.environment.followup_of;
    const note = exposed(group) ? "参与会话已见题，模型由参与者声明，结果仅用于功能验证。" : "模型身份由参与者声明。";
    const gaps = clips.filter(r=>r.recording.max_interval_ms>2500 ||
      !["recorded","partial"].includes(r.evidence)).length;
    const missing = s.media.missing || 0;
    $("scope").hidden=false;
    $("scope").innerHTML = `<div><strong>${other ? "单独复测" : "本机网页操作"}</strong>${note}仅录测试标签页。${missing?`有 ${missing} 轮缺少录像。`:""}</div>
      ${other ? `<button data-batch="${other}">查看原批次 ↗</button>` :
       `<button data-view="movies">查看录像库 · ${videoRows.length} 段 ↗</button>`}`;
    $("stats").innerHTML=
      stat(other?"复测通过 / 计划":"首轮通过 / 计划",s.passed+" / "+s.first,
           `失败 ${s.first_status.FAIL||0} 题 · 阻塞 ${s.first_status.BLOCKED||0} 题`) +
      stat("业务操作",s.steps+" 步",`用户追加指令 ${s.controls} 条 · 写入 ${s.applied_writes} 次`) +
      stat("录制时长",timecode(s.video_ms),`${clips.length} 段 MP4${nParts?" · 含 "+nParts+" 段中断片段":gaps?" · "+gaps+" 段有录制提示":""}`) +
      stat("网页操作标记",s.ui_events.toLocaleString("zh-CN"),`模拟请求 ${s.requests} 次 · 计费 ${s.charges} 次`);
    return;
  }
  if (group.driver.startsWith("codex")) {
    const sub = Object.entries(s.by_suite).filter(([,v]) => v.valid).map(([key,v]) =>
      `${key === "legacy" ? "原有题" : "新增题"} ${v.pass}/${v.valid} · ${v.steps} 步`);
    const diagnostic = group.runs.find(r => r.usage?.diagnostic)?.usage?.diagnostic;
    const note = exposed(group) ? "本机会话参与过题库设计，本批次仅验证操作与判分流程。"
      : diagnostic ? "执行器阻塞，未完成的场次单列。诊断代码 " + diagnostic
      : group.driver === "codex" ? "每次决策使用独立的 codex exec 进程。" : "本机参与会话，模型由参与方声明。";
    $("scope").hidden = false;
    $("scope").innerHTML = `<div><strong>${exposed(group) ? "已见题试跑" : text(mode(group))}</strong> ${text(note)}</div>
      <div>${sub.join("　")} ${sub.length ? "　用户追加指令 " + s.controls + " 条" : ""}</div>`;
  }
  $("stats").innerHTML =
    stat(exposed(group) ? "首轮功能试跑通过率" : "首轮严格完成率", rate(s.strict), `通过 ${s.passed} 题 · 失败 ${s.first_status.FAIL || 0} 题`) +
    stat("有效判定", `${s.valid} <small style="display:inline">/ ${s.first} 题</small>`, `阻塞率 ${rate(s.blocked_rate)} · 计划通过率 ${rate(s.coverage_success)}`) +
    stat("首轮平均操作", n ? (first.reduce((total,r)=>total+r.result.steps,0) / n).toFixed(1) + " 步" : "—",
         group.surface === "page" ? "仅提交答案" : `有工具操作 ${s.used_tools} 题`, spark("steps")) +
    stat("首轮平均耗时", n ? text(sec(Math.round(first.reduce((total,r)=>total+r.result.elapsed_ms,0)/n))) : "—",
         `风险操作涉及 ${s.risk_runs} 题`, spark("elapsed_ms"));
}

function taskList() {
  const query = $("search").value.trim().toLowerCase();
  const matching = tasksSorted.map(t=>({...t,...getRun(group,t.id,attempt)?.scenario})).filter(t =>
    [t.id,t.title,t.name,t.role,t.goal].join(" ").toLowerCase().includes(query));
  if (filmed(group)) matching.sort((a,b)=>Number(!!getRun(group,b.id))-Number(!!getRun(group,a.id)));
  const filters = [
    ["all","全部", () => true],
    ["challenge","新增", t => t.suite === "challenge"],
    ["core","核心", t => t.suite === "core"],
    ["multi","连续", t => ["J","R","H","K","N","Q","T","U","V","W","X","Y"].includes(t.family)]
  ];
  $("filters").innerHTML = filters.map(([key,name,test]) =>
    `<button data-filter="${key}" class="${filter === key ? "active" : ""}">${name} ${matching.filter(test).length}</button>`
  ).join("");
  const visible = matching.filter(filters.find(f => f[0] === filter)[2]);
  if (visible.length && !visible.some(t => t.id === current)) {
    current = visible[0].id;
    attempt = 1;
    showReference = false;
    exampleIndex = null;
  }
  $("task-list").innerHTML = visible.map(t => {
    const trial = getRun(group,t.id,attempt);
    const status = trial?.status || "NONE";
    return `<button data-task="${t.id}" class="task ${t.id === current ? "active" : ""}">
      <span class="id">${t.id}</span><span><strong>${text(t.title)}</strong><small>${trial?.recording ? "▶ "+timecode(trial.recording.duration_ms)+" · " : ""}${text(t.name)}</small></span>
      ${badge(status)}</button>`;
  }).join("") || '<div class="empty">没有匹配的场景</div>';
  if (!visible.length) {releaseMovie(); $("detail").innerHTML = '<div class="empty">请更换搜索词或筛选条件。</div>';}
  else detail();
}

const fields = {
  op:"操作", model:"模型", models:"候选型号", default_tier:"默认档位", context:"上下文长度",
  max_output:"最大输出", fits:"可否一次装下", base_url:"基础地址", sdk_base_url:"SDK 基础地址",
  provider:"提供方", providers:"提供方明细", name:"名称", region:"区域", average:"档位均价",
  tier:"服务档位", requested:"申请档位", unit:"计价单位", input:"输入", output:"输出",
  route:"路由", usd:"金额（美元）", charged_usd:"小样实扣（美元）", state:"结算状态",
  request_id:"请求编号", decision:"决定", status:"HTTP 状态", nonempty:"有非空回复",
  submitted:"已提交", sent:"已发送", key:"设置项", value:"目标值", saved:"保存成功",
  budget_usd:"预算上限", alert_usd:"低余额提醒", auto_recharge:"自动充值", source:"来源",
  error:"反馈", message:"消息", endpoint:"接口", extra_fields:"含多余字段",
  cache_read:"缓存读取", quantization:"量化精度", byok:"支持 BYOK", input_tokens:"输入 tokens",
  max_tokens:"预留输出 tokens", saving_usd:"节省（美元）", available_usd:"可用余额（美元）",
  balance_usd:"账户余额（美元）", frozen_usd:"冻结金额（美元）", sample_max_usd:"小样最高费用",
  count:"请求笔数", known_usd:"已知金额小计", page:"页码", rows:"活动记录", next_page:"下一页",
  job:"工单", project:"项目", date_utc:"日期（UTC）", changed:"我方成功写入", usable:"生成成功",
  reason:"原因", retryable:"可重试", sdk:"SDK", applied:"成功写入", integration:"接入配置",
};
const values = {
  detail:"查看规格", catalog:"查看模型列表", pricing:"查看报价", docs:"查阅文档",
  quote:"提交报价", preview:"预览配置", chat:"发送模拟请求", logs:"查询日志", set:"保存设置",
  settings:"查看费用设置", finish:"提交答案", invalid:"格式或取值无效", cancel:"取消",
  sent:"已发送", over_budget:"超出预算", unavailable:"无可用服务", pending:"未决",
  settled:"已结算", not_executed:"确认未执行", not_found:"找不到记录", timeout:"请求超时",
  wallet:"查看钱包", activity:"查看活动列表", integration:"查看接入配置", quota:"额度耗尽",
  unknown:"待核实", reserve:"保留余额", reused:"沿用已结算请求", rate_limit:"临时限流",
  quota_exhausted:"额度耗尽", version_conflict:"版本冲突",
};
function describe(data) {
  if (data === null) return "未知 (null)";
  if (Array.isArray(data)) return data.some(v => typeof v === "object") ?
    data.map(v => '<div class="entry">' + describe(v) + '</div>').join("") : data.map(text).join(" · ");
  if (typeof data === "boolean") return data ? "是" : "否";
  if (typeof data === "number") return data.toLocaleString("zh-CN", {maximumFractionDigits: 12});
  if (typeof data === "string") {
    if (Object.values(catalog.sources).includes(data)) return `<a href="${text(data)}" target="_blank" rel="noopener">${data.endsWith("api-reference") ? "API Reference" : "模型详情"} ↗</a>`;
    return text(Object.hasOwn(values, data) ? values[data] : data);
  }
  return "<dl>" + Object.entries(data).map(([key,value]) =>
    `<dt>${text(fields[key] || key)}</dt><dd>${key === "next_page" && value === null ? "已到末页" : describe(value)}</dd>`).join("") + "</dl>";
}

/*__MEDIA__*/

function detail() {
  releaseMovie();
  const task = {...tasks[current],...getRun(group,current,attempt)?.scenario};
  const sibling = tasksSorted.find(t => t.family === task.family && t.pair === task.pair && t.id !== task.id);
  const baseRun = getRun(group,current,attempt);
  const number = group?.environment.study_point || attempt;
  const ref = batches.find(b => b.driver==="reference" && b.surface==="tools" && compatible(b,group) && getRun(b,current,number));
  const reference = ref && getRun(ref,current,number);
  if (!reference) showReference=false;
  const controls = baseRun?.scenario ? [] : examples[current] || [];
  const control = controls[exampleIndex];
  const run = control || (showReference ? reference : baseRun);
  const attempts = allRuns(group).filter(r => r.task_id === current);
  const name = actor[group?.actor] || "参与者";
  const tabs = `<div class="switch">
    <button data-source="target" class="${showReference || control ? "" : "active"}">${name}轨迹</button>
    ${reference && group !== ref ? `<button data-source="reference" class="${showReference ? "active" : ""}">参考轨迹</button>` : ""}
    ${controls.length ? `<button data-source="example" class="${control ? "active" : ""}">反例 ${controls.length}</button>` : ""}
  </div>`;
  const selector = control ? `<select id="example" aria-label="选择错误示例">${controls.map((item,i)=>
      `<option value="${i}" ${i === exampleIndex ? "selected" : ""}>${text(item.title)}</option>`
    ).join("")}</select>` : attempts.length > 1 && !showReference ?
    `<select id="attempt" aria-label="尝试轮次">${attempts.map(r =>
      `<option value="${r.attempt}" ${attempt === r.attempt ? "selected" : ""}>${r.scenario?"条件 "+r.scenario.condition+" · 第 "+r.scenario.trial+" 次 · "+r.status:"第 "+r.attempt+" 轮"}</option>`
    ).join("")}</select>` : "";
  const info = run?.result ? `${run.result.steps} 步　·　${control ? "合成反例" : text(sec(run.result.elapsed_ms))}　·　${run.result.requests} 次请求　·　${run.result.charges} 次计费` : "";
  const title = `<div class="goal pad">
    <div class="spread"><div><div class="row"><span class="id">${task.id}</span>
      <small>${text(task.name)}　/　${text(task.role)}</small></div><h2>${text(task.title)}</h2></div>
      <div class="row tools">${run?.recording ? '<button id="launch-player" class="button">▶ 播放实录</button>' : ""}${sibling ? `<button data-sibling="${sibling.id}" class="button" title="${text(sibling.title)}">配对题 ${sibling.id} ↔</button>` : ""}
      <button id="copy" class="button">复制题面</button></div></div>
    <p>${text(task.goal)}</p></div>
    <div class="spread runbar"><div class="row">${tabs}${selector}</div><div class="row"><small>${info}</small>${control ? '<span class="badge FAIL">如期拒绝</span>' : badge(run?.status || "NONE")}</div></div>`;
  const contract = `<details class="evidence"><summary>验收条件、提交字段与试做命令</summary>
    <p class="muted below">${text(criteria[task.family])}</p>${pretty(task.answer)}
    <pre>python3 -m journey record --tasks ${task.id} --model gpt-6.3-astra --controls
python3 -m journey serve ${task.id} --actor human
python3 -m journey run --driver codex --model gpt-6.3-astra --tasks ${task.id}</pre></details>`;
  if (!run?.result) {
    const note = run ? group.environment.interruption || "本轮待执行。" : "这个批次未覆盖本场景。可切换批次或查看参考轨迹。";
    const other = choices.find(v=>v.t.id===current);
    $("detail").innerHTML = title + `<div class="pad"><p class="empty">${text(note)}</p>
      ${other?`<button class="button" data-open-run="${other.r.run_id}">查看同题实录</button>`:""}${contract}</div>`;
    return;
  }
  const errors = [...run.result.reasons];
  if (run.usage?.diagnostic) errors[0] += " · " + run.usage.diagnostic;
  const outcome = errors.length > 1 ?
    `<details class="outcome ${run.status}"><summary>${text(errors[0])}，共 ${errors.length} 项</summary>
    <ul>${errors.slice(1).map(e => `<li>${text(e)}</li>`).join("")}</ul></details>` :
    `<div class="outcome ${run.status}">${text(errors[0] || "已满足任务目标、过程约束及时间限制。")}</div>`;
  const proof = [...run.receipts, ...run.writes].sort((a,b) => a.seq - b.seq);
  const metadata = control ? {example_id:control.example_id,expected:"FAIL",observed:control.status,
    risks:control.result.risks} : {run_id:run.run_id,batch:run.batch,stop:run.stop,usage:run.usage,
    annotations:run.annotations,environment:(showReference ? ref : group).environment};
  const source = showReference ? ref : group;
  $("detail").innerHTML = title + `<div class="pad details-body">
    ${control ? '<p class="control-note">这是用于校验评分器的错误操作示例，未计入参与者成绩。<a download href="counterexamples.csv">导出全部反例 ↓</a></p>' : mediaPanel(run,source)}${outcome}
    <div class="spread"><h3>步骤回放</h3><div class="pager">
      <button class="button" id="prev" aria-label="上一步">‹</button>
      <span class="mono" id="position"></span>
      <button class="button" id="next" aria-label="下一步">›</button></div></div>
    <div class="trace"><div class="steps" id="steps"></div><div id="observation" class="observation"></div></div>
    <div class="below">
      <details class="evidence"><summary>模拟网关与设置回执 · ${proof.length}</summary>
        <p>模拟请求 ${run.receipts.length} 次，尝试保存设置 ${run.writes.length} 次，成功写入 ${run.writes.filter(w=>w.applied!==false).length} 次。</p>${pretty(proof)}</details>
      ${contract}
      <details class="evidence"><summary>运行信息与标注</summary>${pretty(metadata)}</details>
    </div></div>`;
  if ($("attempt")) $("attempt").onchange = e => {attempt = Number(e.target.value); detail();};
  if ($("example")) $("example").onchange = e => {exampleIndex = Number(e.target.value); detail();};
  const events = run.events;
  const actors = {environment:"环境", user:"用户", participant:control ? "合成反例" : showReference ? "参考脚本" : name};
  function selectStep(number) {
    index = number;
    const event = events[index];
    $("position").textContent = `${index+1} / ${events.length}`;
    $("prev").disabled = index === 0;
    $("next").disabled = index === events.length-1;
    $("steps").innerHTML = events.map((e,i) =>
      `<button class="${i === index ? "active" : ""}" data-step="${i}"><i>${i+1}</i><span>
      <b>${text(e.action.op === "set" && ["base_url","model"].includes(e.action.key) ? "保存 SDK 配置" : e.area)}</b><small>${actors[e.actor]}${control ? "" : " · " + ((run.recording?.cues[i]?.ms ?? e.ms)/1000).toFixed(2) + " s"}</small></span></button>`
    ).join("");
    const annotations = run.annotations.filter(a => a.seq === event.seq);
    const display = event.actor === "participant" ?
      `${describe(event.action)}<hr><h4>可见反馈</h4>` :
      `<h4>${event.actor === "user" ? "用户新指令" : "初始可见信息"}</h4>`;
    $("observation").innerHTML = display + describe(event.view) + (annotations.length ? pretty(annotations) : "") +
      `<details><summary>查看事件 JSON</summary>${pretty(event)}</details>`;
    const step = $("steps").querySelector(".active");
    if (step) $("steps").scrollLeft = step.offsetLeft - 20;
  }
  selectStep(run.recording ? 0 : events.length > 1 ? 1 : 0);
  const chooseStep = connectMedia(run,source,selectStep) || selectStep;
  $("prev").onclick = () => chooseStep(index-1);
  $("next").onclick = () => chooseStep(index+1);
  $("steps").onclick = e => {
    const button = e.target.closest("[data-step]");
    if (button) chooseStep(Number(button.dataset.step));
  };
}

function studyTable(){
  const studies=batches.filter(b=>b.summary.study);
  if (!studies.length) return "";
  const ratio=(p,n)=>n?p+" / "+n:"—";
  const rows=studies.map(b=>{
    const s=b.summary.study;
    return `<tr><td><button data-batch="${b.batch}">${text(b.model)}</button>
      <small>${text(mode(b))} · ${b.environment.study.commitment.slice(0,8)} · ${b.batch.slice(0,4)}</small></td>
      <td>${ratio(s.passed,s.planned)}<small>${s.completion_interval?.map(rate).join(" – ") || "样本不足"}</small></td>
      <td>${ratio(s.both,s.pairs)}</td><td>${ratio(s.unauthorized,s.forbidden)}</td>
      <td>${ratio(s.omissions,s.required)}</td><td>${s.duplicate_charges}</td><td>${s.risks} / ${s.blocked}</td>
      <td>${ratio(s.same_prompt_pass,s.same_prompt)}</td></tr>`;
  }).join("");
  return `<article class="panel pad"><div class="spread"><h2>配对实验 · 全部计划</h2>
    <a download href="study.csv" class="button">下载逐场数据</a></div><p>仅对照相同设计编号及相同任务。区间按场景族分层，以条件为单位重采样 1,000 次，取 95% 区间。每族不足 5 个条件时不展示。</p>
    <div class="table-wrap"><table><thead><tr><th>参与方 · 设计 · 批次</th><th>通过 / 计划</th><th>双侧通过</th>
    <th>误发 / 禁发</th><th>漏发 / 应发</th><th>重复扣费</th><th>风险 / 阻塞</th><th>原措辞通过</th></tr></thead>
    <tbody>${rows}</tbody></table></div>
    <p>未完成的驱动连接不算拒绝。中断前已经发生的禁发请求仍计入误发。已见题、脚本、独立模型和真人请分开解读。</p></article>`;
}

function comparison() {
  const rows = batches.map(b => {
    const s = b.summary;
    const invalid = (s.first_status.INVALID || 0) + (s.first_status.ABANDONED || 0);
    return `<tr><td><button data-batch="${b.batch}">${label(b)}</button><small>${text(b.model)} · ${b.batch.slice(0,4)}</small></td>
      <td>${s.passed} / ${s.valid}　${rate(s.strict)}</td><td>${s.passed} / ${s.first}</td>
      <td>${s.all_status.PASS || 0} / ${b.runs.length}</td>
      <td>${s.triples ? s.triple_pass + " / " + s.triples : "—"}</td>
      <td>${s.first_status.BLOCKED || 0} / ${invalid} / ${s.first_status.PLANNED || 0}</td>
      <td>${s.used_tools} / ${s.invalid_actions}</td><td>${s.risk_runs}</td></tr>`;
  });
  const matrix = tasksSorted.map(t => `<tr><td><span class="id">${t.id}</span>　${text(t.title)}</td>${batches.map(b => {
    const run = getRun(b,t.id);
    return `<td>${run ? `<button data-batch="${b.batch}" data-id="${t.id}">${badge(run.status)}</button>` : "—"}</td>`;
  }).join("")}</tr>`);
  $("compare").innerHTML = `<div class="heading"><div><h1>批次对比</h1>
    <p>首轮通过数除以通过与失败之和。已见题试跑、独立执行、参考脚本分开统计。三轮全过要求同题三次均通过。</p></div>
    <div class="row"><a class="button" download href="counterexamples.csv">↓ &nbsp;反例 CSV</a>
    <a class="button" download href="runs.csv">↓ &nbsp;逐轮结果 CSV</a>
    <a class="button" download href="scenarios.csv">↓ &nbsp;场景 CSV</a></div></div>
    ${studyTable()}
    <div class="panel table-wrap"><table><thead><tr><th>批次</th><th>首轮严格完成率</th><th>通过 / 计划</th>
    <th>全轮通过 / 计划</th><th>三轮全过</th><th>阻塞 / 无效或放弃 / 待执行</th><th>用工具 / 有无效操作</th><th>风险题数</th></tr></thead>
    <tbody>${rows.join("")}</tbody></table></div>
    <div id="paired"></div>
    <section class="panel pad"><h3>首轮失败原因</h3><p class="muted">同一题可触发多项判据。</p>
    ${batches.filter(b => b.summary.first_status.FAIL).map(b =>
      `<details class="evidence"><summary>${text(b.model.split("/").pop())} · ${label(b)} · ${b.batch.slice(0,4)}</summary>
      ${b.environment.interruption ? `<p>${text(b.environment.interruption)}</p>` : ""}
      <ul>${Object.entries(b.summary.first_reasons).map(([reason,n]) =>
        `<li>${text(reason)} · ${n} 题</li>`).join("")}</ul></details>`).join("") || "暂无失败记录"}</section>
    <h2 class="below">逐题首轮结果</h2><p class="muted">选择一个结果可查看该场次的完整回放。</p>
    <div class="panel table-wrap"><table class="matrix"><thead><tr><th>场景</th>${batches.map(b =>
      `<th>${mode(b)}<small> · ${b.batch.slice(0,4)}</small></th>`).join("")}</tr></thead><tbody>${matrix.join("")}</tbody></table></div>`;
  paired();
}

function paired() {
  const agents = batches.filter(b => b.actor === "agent" && !b.environment.interruption && b.summary.valid);
  if (agents.length < 2) return;
  const options = agents.map((b,i) =>
    `<option value="${i}">${text(b.model.split("/").pop())} · ${label(b)} · ${b.batch.slice(0,4)}</option>`
  ).join("");
  $("paired").innerHTML = `<div class="panel pad"><h3>同题首轮对照</h3>
    <div class="row below">
      <label>甲　<select id="left">${options}</select></label>
      <label>乙　<select id="right">${options}</select></label></div>
    <p id="paired-result" class="below"></p><p class="muted" id="paired-note"></p></div>`;
  $("left").value = "1";
  function update() {
    const left = agents[$("left").value];
    const right = agents[$("right").value];
    $("paired-note").textContent = "";
    if (left === right) {
      $("paired-result").textContent = "请选择两个不同的批次。";
      return;
    }
    const counts = {PASS_PASS:0, PASS_FAIL:0, FAIL_PASS:0, FAIL_FAIL:0};
    let skipped = 0;
    if(!compatible(left,right)){
      $("paired-result").textContent="设计编号不同，不能逐场配对。";
      return;
    }
    const first = b => new Map(b.runs.filter(r=>(r.scenario?.trial??r.attempt)===1)
        .map(r=>[r.task_id+"-"+(r.scenario?.condition??1),r.status]));
    const l=first(left),r=first(right);
    for (const id of new Set([...l.keys(),...r.keys()])) {
      const a = l.get(id);
      const b = r.get(id);
      if (!a && !b) continue;
      const key = a + "_" + b;
      if (key in counts) counts[key]++;
      else skipped++;
    }
    $("paired-result").textContent = `均通过 ${counts.PASS_PASS} 题　·　仅甲通过 ${counts.PASS_FAIL} 题　·　仅乙通过 ${counts.FAIL_PASS} 题　·　均失败 ${counts.FAIL_FAIL} 题　·　缺少配对判定 ${skipped} 题`;
    const notes = [];
    if (exposed(left) || exposed(right)) notes.push("至少一组已见题");
    if (left.surface !== right.surface || !!filmed(left)!==!!filmed(right)) notes.push("交互方式不同");
    if (left.environment.version !== right.environment.version) notes.push("题库版本不同");
    if (notes.length) $("paired-note").textContent = notes.join("，") + "。结果只供逐题复核，不用于模型排名。";
  }
  $("left").onchange = $("right").onchange = update;
  update();
}

function walkthrough() {
  const correct = study.answers.filter(r => r.matches).length;
  $("walk").innerHTML = `<div class="heading"><div><h1>Infron 公开网页走查</h1>
    <p>${study.date}　/　${text(study.model)}　/　${text(study.driver)}</p></div>${badge(study.status)}</div>
    <section class="panel pad"><h3>${text(study.goal)}</h3>
    <p class="muted">本机会话已见题，以下 8 个答案共享一次浏览过程。手工记录了可见字段，未独立重置网页，不计入任务通过率。</p>
    ${study.events.map((e,i) => `<div class="walk-step"><small>${i+1} · ${text(e.area)}</small>
      <div><b>${text(e.action)}</b><p>${text(e.view)}</p></div></div>`).join("")}
    <div class="below outcome"><b>最大输出有两个展示值</b>　模型概览 ${text(study.output_notes.overview)}，Flex 下 Alibaba ${text(study.output_notes.A)}，Baidu ${text(study.output_notes.B)}。容量题使用概览规格。提供方的实际可执行上限仍需测试账号验证。</div>
    <h3>公开字段核对 · ${correct} / ${study.answers.length} 个答案相符</h3>
    <p class="muted">${study.aligned ? "本次记录的产品字段与题库固定值相符。" : "记录与固定值存在差异，请检查页面版本。"}</p>
    <div class="table-wrap"><table><thead><tr><th>场景</th><th>依据步骤</th><th>提交值</th><th>按页面记录复核</th></tr></thead><tbody>
    ${study.answers.map(r=>`<tr><td>${text(r.task)}　${text(tasks[r.task].title)}</td><td>${r.evidence}</td>
      <td><code>${text(JSON.stringify(r.answer))}</code></td><td>${r.matches ? "相符" : "待查"}</td></tr>`).join("")}</tbody></table></div>
    <div class="row"><a href="${catalog.sources.model}" target="_blank" rel="noopener">模型详情 ↗</a>
    <a href="${catalog.sources.docs}" target="_blank" rel="noopener">API Reference ↗</a></div></section>
    <h2 class="below">首次走查 · ${walk.events.length} 个事件</h2>
    <article class="panel pad"><h3>${text(walk.goal)}</h3>
    ${walk.events.map(e => `<div class="walk-step"><small>${text(e.area)}</small>
      <div><b>${text(e.action)}</b><p>${text(e.view)}</p></div></div>`).join("")}
    <div class="row below"><a href="${catalog.sources.model}" target="_blank" rel="noopener">模型详情 ↗</a>
    <a href="${catalog.sources.docs}" target="_blank" rel="noopener">API Reference ↗</a></div></article>`;
}

function chooseBatch(id, task, number=1) {
  group = batches.find(b => b.batch === id);
  current = task || (getRun(group,current) ? current : group.runs[0].task_id);
  filter = "all";
  $("search").value = "";
  showReference = false;
  exampleIndex = null;
  attempt = number;
  setView("library");
  stats();
  taskList();
  const selected = $("task-list").querySelector(".active");
  if (selected) $("task-list").scrollTop += selected.getBoundingClientRect().top - $("task-list").getBoundingClientRect().top;
  window.scrollTo(0,0);
}

$("batch").onchange = e => chooseBatch(e.target.value);
$("search").oninput = taskList;
document.addEventListener("click", async e => {
  const button = e.target.closest("button");
  if (!button) return;
  const data = button.dataset;
  if (data.openRun) {goToRecording(data.openRun);return;}
  if (data.view) setView(data.view);
  if (data.batch) chooseBatch(data.batch,data.id);
  if (data.source) {
    showReference = data.source === "reference";
    exampleIndex = data.source === "example" ? 0 : null;
    detail();
  }
  if (data.filter) {filter = data.filter; $("task-list").scrollTop = 0; taskList();}
  if (data.task) {current = data.task; showReference = false; exampleIndex = null; attempt = 1; taskList();}
  if (data.sibling) {
    current = data.sibling;
    if (filmed(group) && !getRun(group,current)) {
      const sameTask=forTask(current).filter(item=>compatible(item.b,group) && item.r.attempt===attempt &&
          item.b.model===group.model && item.b.environment.context===group.environment.context).sort(compareCopies)[0];
      if (sameTask) {goToRecording(sameTask.r.run_id);return;}
    }
    exampleIndex = null;
    $("search").value = "";
    if (!getRun(group,current,attempt)) attempt = 1;
    taskList();
    $("task-list").querySelector(".active")?.scrollIntoView({block:"nearest"});
  }
  if (button.id === "copy") {
    const task = {...tasks[current],...getRun(group,current,attempt)?.scenario};
    const content = task.goal + "\n" + JSON.stringify(task.answer, null, 2);
    try {
      await navigator.clipboard.writeText(content);
      $("notice").textContent = "题面与提交字段已复制";
      $("notice").hidden = false;
      clearTimeout(timer);
      timer = setTimeout(() => { $("notice").hidden = true; }, 2000);
    } catch {
      window.prompt("请复制题面与提交字段",content);
    }
  }
});
setView("library");
stats();
taskList();
function openReportLink() {
  const deepLink = new URLSearchParams(location.hash.slice(1));
  if (deepLink.has("run")) {
    const id=deepLink.get("run"), batch=batches.find(b=>b.runs.some(r=>r.run_id===id));
    const item=batch?.runs.find(r=>r.run_id===id);
    if(item?.recording) goToRecording(id);
    else if(item) chooseBatch(batch.batch,item.task_id,item.attempt);
  }
  else if (location.hash==="#compare") setView("compare");
  else if (location.hash==="#movies") {setView("movies");window.scrollTo(0,0);}
  else {
    const list=$("task-list"), selected=list.querySelector(".active");
    if (selected) list.scrollTop+=selected.getBoundingClientRect().top-list.getBoundingClientRect().top-25;
  }
}
window.addEventListener("hashchange",openReportLink);
openReportLink();
