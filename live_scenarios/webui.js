"use strict";
(() => {
  const DATA = JSON.parse(document.getElementById("reportData").textContent);
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[c]);

  const scenarioIds = Object.keys(DATA.scenarios);
  let activeTab = "process";
  let selectedBatch = DATA.batches[0];
  let moduleFilter = "all";
  let severityFilter = "all";
  let currentId = selectedBatch?.runs[0]?.scenario_id || scenarioIds[0];
  let stepIdx = 0;

  const CATEGORY_NAMES = {
    search_discoverability: "搜索与可发现性",
    state_persistence: "路由与状态保持",
    data_consistency: "数据与口径一致性",
    code_template_trap: "代码模板与接入协议",
    dom_hygiene: "生产 DOM 卫生",
    copy_i18n: "文案与国际化",
    responsive_layout: "移动端自适应布局"
  };

  function getRun(batchObj, sid) {
    return batchObj?.runs.find(r => r.scenario_id === sid);
  }

  function allFindings() {
    const seen = new Map();
    for (const b of [selectedBatch].filter(Boolean)) {
      for (const r of b.runs) {
        for (const f of (r.evaluation?.ux_findings || [])) {
          if (!seen.has(f.finding_id)) {
            seen.set(f.finding_id, {
              ...f,
              run_id: r.run_id,
              screenshot_rel: r.screenshot_rel,
              recommendation: DATA.recommendations[f.finding_id]?.fix || "",
              impact: DATA.recommendations[f.finding_id]?.impact || ""
            });
          }
        }
      }
    }
    const order = { high: 0, medium: 1, low: 2 };
    return [...seen.values()].sort((a, b) => (order[a.severity] ?? 9) - (order[b.severity] ?? 9));
  }

  const rate = (n,d) => d ? `${n} / ${d} (${+(n*100/d).toFixed(1)}%)` : "—";
  const activeRuns = () => selectedBatch?.runs || [];
  function renderHeaderAndKpis() {
    const b = selectedBatch, rows=activeRuns(), t=b?.summary;
    $("batchSelect").innerHTML = DATA.batches.map(v =>
      `<option value="${esc(v.batch_id)}" ${v===b?"selected":""}>${esc(v.model)} · ${v.runs.length} 场 · ${esc(v.batch_id)}</option>`
    ).join("") || '<option>暂无批次</option>';
    $("versionNote").textContent=b ? [b.library_version,b.library_digest,b.created_utc,
      b.actor==="agent"?"外部提交 · 身份未核实":"自动化脚本"].join("  /  ") : "";
    const reviewed = rows.flatMap(r=>Object.values(r.evaluation.ux_states||{}));
    const measured = reviewed.filter(s=>["clear","flagged"].includes(s)).length;
    const cards=[
      ["答案通过率",t?rate(t.passed,t.valid):"—",`有效 ${t?.valid||0} · 失败 ${t?.failed||0} · 阻塞 ${t?.blocked||0}`],
      ["已验证操作通过",t?rate(t.verified_passed,t.valid):"—","分母为有效场次 · 已核实过程 "+(t?.verified||0)+" 场"],
      ["断言通过率",t?rate(t.passed_assertions,t.assertions):"—","按原题库判定 · 跳过受阻项"],
      ["MP4 留存", t?.total ? `${t.video_count} / ${t.total}` : "—",
       `${rows.reduce((a,r)=>a+r.steps.length,0)} 步 · ${rows.filter(r=>r.screenshot_rel).length} 张截图`],
      ["UX 线索",measured || t?.ux_findings ? String(t.ux_findings) : "—",
       reviewed.length ? `已测 ${measured} / ${reviewed.length} 项 · 需人工复核` : "未提供逐项检查状态"]
    ];
    $("heroKpis").innerHTML = cards.map(([label,val,sub])=>
      `<div class="card kpi"><span class="label">${esc(label)}</span><strong>${esc(val)}</strong><span class="sub">${esc(sub)}</span></div>`).join("");
  }

  const table = (columns,body)=>`<div class="scroll-table"><table><thead><tr>${columns.map(c=>`<th>${c}</th>`).join("")}</tr></thead><tbody>${body||`<tr><td colspan="${columns.length}">暂无数据</td></tr>`}</tbody></table></div>`;
  const badge = r=>`<span class="badge ${esc(r.status)}">${esc(r.status)}</span>`;
  const jump = r=>`<button data-jump-sid="${esc(r.scenario_id)}">${esc(r.scenario_id)}　${esc(DATA.scenarios[r.scenario_id]?.title)}</button>`;
  const issues = r=>[...r.evaluation.failures,...r.evidence.reasons].map(esc).join(" · ");
  function renderProcess() {
    const rows=activeRuns();
    const peak=Math.max(1,...rows.map(r=>r.elapsed_ms));
    $("view-process").innerHTML=`<div class="card mb-16">
      <div class="section-head"><h2>本批任务与证据</h2>
      <span class="muted">选择任务查看步骤、原始输出与录像</span></div>
      <div class="insight"><strong>${selectedBatch?.actor==="agent"?"外部回答按提交内容评分":"操作验证需要连续录制和关键动作"}</strong>
      <p>${selectedBatch ? "答案通过只能说明符合对应批次的规则。已验证操作还需原生录制、完整时钟、截图和关键动作。外部声明或历史截图单独展示。" : "尚未导入运行数据。可在场景页了解测试目标。"}</p></div>
      ${table(["任务","答案","操作验证","用时及步数","录像","UX 线索"],rows.map(r=>`<tr>
        <td>${jump(r)}</td><td>${badge(r)}</td><td>${r.evidence.verified?"已核实":"未核实"}</td>
        <td>${r.elapsed_ms?(r.elapsed_ms/1000).toFixed(2)+" s":"—"} · ${r.steps.length} 步
          <div class="bar-track"><div class="bar-fill ${r.status==="FAIL"?"high":r.status==="BLOCKED"?"warn":""}" style="width:${r.elapsed_ms*100/peak}%"></div></div></td>
        <td>${r.video_rel?`<a href="${esc(r.video_rel)}">MP4</a>`:"—"}</td>
        <td>${r.evaluation.ux_findings.length || (Object.values(r.evaluation.ux_states||{}).includes('clear')?'0':'—')}</td></tr>`).join(""))}
    </div>`;
  }

  function renderAnalytics() {
    const rows=activeRuns();
    const lines=Object.entries(DATA.modules).map(([key,name])=>{
      const group=rows.filter(r=>DATA.scenarios[r.scenario_id]?.module===key);
      const ok=group.filter(r=>r.status!=="BLOCKED");
      return `<tr><td>${esc(name)}</td><td>${rate(ok.filter(r=>r.status==="PASS").length,ok.length)}</td>
        <td>${rate(ok.filter(r=>r.verified_pass).length,ok.length)}</td>
        <td>${group.length?group.length-ok.length:'—'}</td>
        <td>${rate(group.filter(r=>r.video_rel).length,group.length)}</td></tr>`;
    }).join("");
    $("view-analytics").innerHTML=`<div class="card mb-16"><div class="section-head"><h2>分模块结果</h2></div>
      ${table(["模块","答案通过","操作验证通过","阻塞","MP4 留存"],lines)}</div>
      <div class="card"><div class="section-head"><h2>需复核的记录</h2></div>
      ${table(["任务","判定与证据缺口"],rows.filter(r=>issues(r)).map(r=>`<tr><td>${jump(r)}</td><td>${issues(r)}</td></tr>`).join(""))}</div>`;
  }

  function renderCompare() {
    const opposite=DATA.batches.find(b=>b.actor!==selectedBatch.actor && b.library_digest===selectedBatch.library_digest);
    const pairs=activeRuns().flatMap(r=>{
      const other=getRun(opposite,r.scenario_id);
      if (!other || [r,other].some(x=>x.status==="BLOCKED")) return [];
      const fields=new Set([...Object.keys(r.output),...Object.keys(other.output)]);
      const diff=[...fields].filter(k=>JSON.stringify(r.output[k])!==JSON.stringify(other.output[k]));
      return [`<tr><td>${jump(r)}</td><td>${badge(r)}</td><td>${badge(other)}</td><td>${fields.size?rate(fields.size-diff.length,fields.size):"—"}</td>
        <td>${diff.map(k=>`<details><summary>${esc(k)}</summary><pre>${esc(JSON.stringify([r.output[k],other.output[k]],null,2))}</pre></details>`).join("")||"—"}</td></tr>`];
    });
    $("view-compare").innerHTML=`<div class="card"><div class="section-head"><h2>相同题库的重合任务</h2></div>
      <p class="muted">${opposite?`当前批次与最近的另一类批次 ${esc(opposite.batch_id)} 对照。按字段原值比较，差异需要复核语义。`:"没有其他来源的同版本批次"}</p>
      ${table(["任务","当前答案","对照答案","字段完全一致","差异"],pairs.join(""))}</div>`;
  }


  function renderExplorer() {
    const entries = Object.values(DATA.scenarios);
    const mods = [["all", "全部"], ...Object.entries(DATA.modules)];
    $("moduleFilters").innerHTML = mods.map(([k, label]) => {
      const cnt = entries.filter(s => k === "all" || s.module === k).length;
      return `<button data-mod="${k}" class="${moduleFilter === k ? "active" : ""}">${esc(label)} ${cnt}</button>`;
    }).join("");

    const visible = entries.filter(s => moduleFilter === "all" || s.module === moduleFilter);
    if (visible.length && !visible.some(s => s.id === currentId)) {
      currentId = visible[0].id;
      stepIdx = 0;
    }

    $("scenarioList").innerHTML = visible.map(s => {
      const r = getRun(selectedBatch, s.id);
      const st = r ? r.status : "NONE";
      const uxN = r?.evaluation?.ux_findings?.length || 0;
      return `<button class="scenario-item ${s.id === currentId ? "active" : ""}" data-sid="${s.id}">
        <span class="sid">${s.id}</span>
        <span style="min-width:0;flex:1">
          <strong style="display:block;font-size:13px">${esc(s.title)}</strong>
          <span class="muted">${esc(DATA.modules[s.module])}${uxN ? ` · ⚠ ${uxN} UX` : ""}</span>
        </span>
        ${r ? `<span class="badge ${st}">${st}</span>` : '<span class="muted">未测</span>'}
      </button>`;
    }).join("");

    renderScenarioDetail();
  }

  function renderScenarioDetail() {
    const s = DATA.scenarios[currentId];
    const r = getRun(selectedBatch, currentId);
    const contract = selectedBatch ? selectedBatch.contracts[currentId] : s.agent_task;
    const findings = r?.evaluation?.ux_findings || [];
    const steps = r?.steps || [];
    if (stepIdx >= steps.length) stepIdx = Math.max(0, steps.length - 1);
    const activeStep = steps[stepIdx];

    const checks = (r?.assertion_details || []).map(item => `
      <div class="assertion-chip ${item.ok ? "" : "fail"}">
        <strong>${item.ok ? "✓" : "✗"} <code>${esc(item.kind)}</code> · <code>${esc(item.field)}</code></strong>
        <div class="muted" style="margin-top:2px">${esc(item.detail)}</div>
      </div>
    `).join("");

    const playerHtml = steps.length ? `
      <div class="step-player">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
          <strong>实站交互步骤时间轴回放（第 ${stepIdx + 1} / ${steps.length} 步）</strong>
          <div style="display:flex;gap:6px">
            <button id="prevStep" ${stepIdx === 0 ? "disabled" : ""}>‹ 上一步</button>
            <button id="nextStep" ${stepIdx >= steps.length - 1 ? "disabled" : ""}>下一步 ›</button>
          </div>
        </div>
        <div class="step-pills">
          ${steps.map((st, idx) =>
            `<button class="step-pill ${idx === stepIdx ? "active" : ""}" data-step-idx="${idx}">${esc(st.seq)}. ${esc(st.action)} (${(st.ms / 1000).toFixed(1)}s)</button>`
          ).join("")}
        </div>
        ${activeStep ? `<div class="step-box">
          <div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:4px">
            <span>动作：<code>${esc(activeStep.action)}</code></span>
            <span class="muted">${r.evidence.timeline_valid ? "距开始" : "原始记录值（时钟未核实）"}　${(activeStep.ms / 1000).toFixed(2)} s</span>
          </div>
          <div class="muted" style="word-break:break-all;margin-bottom:5px">记录地址　<code>${esc(activeStep.url)}</code></div>
          <div><strong>观测记录：</strong>${esc(activeStep.detail)}</div>
        </div>` : ""}
      </div>
    ` : `<p class="muted" style="margin:12px 0">本场未保存步骤。</p>`;

    const uxHtml = findings.length ? `
      <h3 style="margin:14px 0 8px;font-size:15px">本场景检出的线上真实 UX 问题 (${findings.length})</h3>
      ${findings.map(f => {
        const rec = DATA.recommendations[f.finding_id] || {};
        return `<div class="finding ${esc(f.severity)}">
          <div><span class="badge sev-${esc(f.severity)}">${esc(f.severity.toUpperCase())}</span> <strong>${esc(f.finding_id)} · ${esc(f.title)}</strong></div>
          <p style="margin-top:6px;font-size:13.2px">${esc(f.detail)}</p>
          ${f.live_evidence ? `<p class="muted" style="margin-top:5px">记录的证据　<code>${esc(f.live_evidence)}</code></p>` : ""}
          ${rec.fix ? `<div class="fix-box"><strong>产品修复建议：</strong>${esc(rec.fix)}</div>` : ""}
        </div>`;
      }).join("")}
    ` : "";

    $("scenarioDetail").innerHTML = `
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
        <span class="sid">${s.id}</span>
        <span class="muted">${esc(s.module_name)} · 用户角色：${esc(s.persona)}</span>
        ${r ? `<span class="badge ${r.status}" style="margin-left:auto">${r.status} · ${r.evaluation.passed_assertions}/${r.evaluation.total_assertions} 断言通过 · ${(r.elapsed_ms / 1000).toFixed(2)}s</span>` : ""}
      </div>
      <h2 style="margin:8px 0 4px;font-size:20px">${esc(s.title)}</h2>
      <p class="muted">真实入口 URL：<a href="${esc(s.entry_url)}" target="_blank" rel="noopener">${esc(s.entry_url)} ↗</a></p>

      <h3 style="margin:14px 0 6px;font-size:15px">Web Agent 评估提示词 (Natural-Language Goal)</h3>
      <p style="background:#f5f8ff;padding:11px 14px;border-radius:9px;border:1px solid #dfe8fb">${esc(contract?.goal || "此批次未保留任务版本")}</p>

      ${r ? `<div class="insight" style="margin-top:16px"><strong>${r.evidence.verified?"过程已验证":"过程未验证"}</strong><p>${issues(r)}</p>
        ${r.evaluation.pricing_snapshot?`<details><summary>供应商行原始观测</summary><pre>${esc(JSON.stringify(r.evaluation.pricing_snapshot,null,2))}</pre></details>`:""}
        <p>${r.evidence.sha256?`证据摘要　<code>${esc(r.evidence.sha256)}</code>`:""}</p></div>`:""}
      ${r?.video_rel ? `<video controls playsinline preload="metadata" id="runVideo" src="${esc(r.video_rel)}"></video>
        <a download href="${esc(r.video_rel)}">下载本场 MP4</a>` : ""}
      ${playerHtml}
      ${uxHtml}

      ${r?.screenshot_rel ? `
        <h3 style="margin:14px 0 8px;font-size:15px">https://infron.ai 现场实测截图（点击放大）</h3>
        <img class="shot" data-zoom="${esc(r.screenshot_rel)}" data-caption="${esc(s.id)} · ${esc(s.title)}" src="${esc(r.screenshot_rel)}" alt="${esc(s.id)} live screenshot">
      ` : ""}

      ${checks ? `<h3 style="margin:16px 0 6px;font-size:15px">逐条结构化断言核验明细 (${r.evaluation.passed_assertions}/${r.evaluation.total_assertions})</h3><div class="assertion-list">${checks}</div>` : ""}

      <div class="grid-2" style="margin-top:16px;margin-bottom:0">
        <div>
          <h3 style="margin-bottom:6px;font-size:14.5px">实站结构化提取结果 (Actual Output)</h3>
          <pre>${esc(JSON.stringify(r ? r.output : {}, null, 2))}</pre>
        </div>
        <div>
          <h3 style="margin-bottom:6px;font-size:14.5px">要求输出契约 (Output Schema)</h3>
          <pre>${esc(JSON.stringify(contract?.output_schema || {}, null, 2))}</pre>
        </div>
      </div>
    `;
  }

  // ==================== TAB 5: UX FINDINGS & RECOMMENDATIONS ====================
  function renderFindings() {
    const all = allFindings();
    const filtered = all.filter(f => severityFilter === "all" || f.severity === severityFilter);
    const counts = {
      all: all.length,
      high: all.filter(f => f.severity === "high").length,
      medium: all.filter(f => f.severity === "medium").length,
      low: all.filter(f => f.severity === "low").length
    };

    $("view-findings").innerHTML = `
      <div class="card">
        <div class="section-head">
          <h2>五、https://infron.ai UX 线索与复核建议（共 ${all.length} 项）</h2>
          <div class="filters" style="margin-bottom:0">
            ${[
              ["all", `全部 ${counts.all}`],
              ["high", `HIGH 高优 ${counts.high}`],
              ["medium", `MEDIUM 中优 ${counts.medium}`],
              ["low", `LOW 低优 ${counts.low}`]
            ].map(([k, label]) =>
              `<button data-sev="${k}" class="${severityFilter === k ? "active" : ""}">${esc(label)}</button>`
            ).join("")}
          </div>
        </div>
        <p class="muted" style="margin-bottom:14px">按当前批次列出已有证据的提示。未测或缺少证据时，无法判断产品是否存在问题。影响与修复建议需要复核。</p>

        ${filtered.map(f => `
          <div class="finding ${esc(f.severity)}">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <span class="badge sev-${esc(f.severity)}">${esc(f.severity.toUpperCase())}</span>
              <span class="sid">${esc(f.scenario_id)}</span>
              <strong>${esc(f.finding_id)} · ${esc(f.title)}</strong>
              <span class="muted">· 类别：${esc(CATEGORY_NAMES[f.category] || f.category)}</span>
              <button style="margin-left:auto;padding:4px 10px;font-size:12px" data-jump-sid="${esc(f.scenario_id)}">查看实站回放与截图 ↗</button>
            </div>
            <p style="margin-top:8px;font-size:13.5px">${esc(f.detail)}</p>
            ${f.live_evidence ? `<p class="muted" style="margin-top:6px"><strong>记录的证据　</strong><code>${esc(f.live_evidence)}</code></p>` : ""}
            <div class="fix-box">
              ${f.impact ? `<div style="margin-bottom:5px"><strong>待验证的影响　</strong>${esc(f.impact)}</div>` : ""}
              <div><strong>建议修复方案：</strong>${esc(f.recommendation || "统一前后端路由协议与展示字段口径。")}</div>
            </div>
          </div>
        `).join("")}
      </div>
    `;
  }

  function switchTab(tab) {
    activeTab = tab;
    for (const btn of document.querySelectorAll("[data-tab]")) {
      btn.classList.toggle("active", btn.dataset.tab === tab);
      btn.setAttribute("aria-pressed", String(btn.dataset.tab === tab));
    }
    for (const sec of document.querySelectorAll("main > section[data-view]")) {
      sec.hidden = sec.dataset.view !== tab;
    }
    if (tab === "process") renderProcess();
    if (tab === "analytics") renderAnalytics();
    if (tab === "compare") renderCompare();
    if (tab === "explorer") renderExplorer();
    if (tab === "findings") renderFindings();
  }

  document.addEventListener("click", e => {
    const zoomImg = e.target.closest("[data-zoom]");
    if (zoomImg) {
      $("lightboxImg").src = zoomImg.dataset.zoom;
      $("lightboxCaption").textContent = zoomImg.dataset.caption || "";
      $("lightbox").hidden = false;
      return;
    }
    if (e.target.id === "lightbox" || e.target.id === "lightboxClose") {
      $("lightbox").hidden = true;
      return;
    }
    const btn = e.target.closest("button, [data-jump-sid], [data-jump-agent]");
    if (!btn) return;
    if (btn.dataset.tab) {
      location.hash = btn.dataset.tab;
      switchTab(btn.dataset.tab);
      return;
    }
    if (btn.dataset.jumpSid) {
      moduleFilter = "all";
      currentId = btn.dataset.jumpSid;
      stepIdx = 0;
      location.hash = "explorer";
      switchTab("explorer");
      window.scrollTo(0, 0);
      return;
    }
    if (btn.dataset.mod) {
      moduleFilter = btn.dataset.mod;
      renderExplorer();
      return;
    }
    if (btn.dataset.sid) {
      currentId = btn.dataset.sid;
      stepIdx = 0;
      renderExplorer();
      return;
    }
    if (btn.dataset.stepIdx != null || btn.id==="prevStep" || btn.id==="nextStep") {
      stepIdx = btn.dataset.stepIdx != null ? Number(btn.dataset.stepIdx) : Math.max(0,stepIdx+(btn.id==="prevStep"?-1:1));
      renderScenarioDetail();
      const r=getRun(selectedBatch,currentId);
      const player=$("runVideo");
      if (player && r.evidence.timeline_valid && r.steps[stepIdx]) player.currentTime=r.steps[stepIdx].ms/1000;
      return;
    }
    if (btn.dataset.sev) {
      severityFilter = btn.dataset.sev;
      renderFindings();
    }
  });

  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && !$("lightbox").hidden) $("lightbox").hidden = true;
  });

  $("batchSelect")?.addEventListener("change", e => {
    selectedBatch = DATA.batches.find(b => b.batch_id === e.target.value) || DATA.batches[0];
    currentId = selectedBatch?.runs[0]?.scenario_id || scenarioIds[0];
    stepIdx = 0;
    severityFilter = moduleFilter = "all";
    renderHeaderAndKpis();
    switchTab(activeTab);
  });

  if (typeof window !== "undefined") window.addEventListener("hashchange", () => {
    const id=location.hash.slice(1);
    if (["process","analytics","compare","explorer","findings"].includes(id) && activeTab!==id) switchTab(id);
  });
  renderHeaderAndKpis();
  const initHash = location.hash.replace("#", "");
  switchTab(["process", "analytics", "compare", "explorer", "findings"].includes(initHash) ? initHash : "process");
})();
