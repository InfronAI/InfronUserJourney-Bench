"use strict";
(() => {
  const $ = id => document.getElementById(id);
  let presented = 0, timer, state = "waiting", pending = null, changes = [], version = 0;
  let task;
  const panels = () => [...document.querySelectorAll("[data-panel]")];
  const tabs = () => [...document.querySelectorAll("[data-tab]")];
  function select(panel) {
    for (const section of panels()) section.hidden = section.dataset.panel !== panel;
    for (const tab of tabs()) tab.setAttribute("aria-pressed", String(tab.dataset.tab === panel));
    $("controls").scrollTop = 0;
  }
  function name(el) {
    if (!(el instanceof Element)) return "document";
    const panel = el.closest("[data-panel]")?.dataset.panel;
    if (el.closest("[data-tab]")) return "nav." + el.closest("[data-tab]").dataset.tab;
    if (el.closest("button[name=op]")) return "op." + el.closest("button[name=op]").value;
    if (el.matches("input,select")) return el.closest("form").dataset.op + "." + el.name;
    if (el.closest("details")) return "history";
    return panel || (el.closest("#feed") ? "feedback" : "page");
  }
  function mark(kind, target, extra = {}, at = Date.now()) {
    if (state !== "active" || !presented) return;
    const last = changes.at(-1);
    if (last && kind === last.kind && last.target === target && at - last.at < 200) {
      if (kind === "scroll") { Object.assign(last, {at, ...extra}); return; }
      if (kind === "input") return;
    }
    changes.push({kind, target, at, ...extra});
  }
  function locate(e) {
    if (state !== "active" || !e.isTrusted) return;
    const dot = $("pointer");
    dot.hidden = false;
    dot.style.transform = "translate("+(e.clientX-7)+"px,"+(e.clientY-7)+"px)";
    if (e.type === "pointerdown") {
      dot.classList.remove("pulse");
      void dot.offsetWidth;
      dot.classList.add("pulse");
    }
  }
  document.addEventListener("pointermove",locate,true);
  document.addEventListener("pointerdown",locate,true);
  document.addEventListener("click", e => {
    if (e.isTrusted) mark("click",name(e.target),{x:Math.round(e.clientX),y:Math.round(e.clientY)});
    const tab = e.target.closest("[data-tab]");
    if (tab && !pending) select(tab.dataset.tab);
  },true);
  document.addEventListener("input", e => mark("input",name(e.target)),true);
  document.addEventListener("change", e => mark("change",name(e.target)),true);
  document.addEventListener("focusin", e => mark("focus",name(e.target)),true);
  document.addEventListener("toggle", e => mark("toggle",name(e.target)),true);
  document.addEventListener("scroll", e => {
    const target = e.target === document ? document.documentElement : e.target;
    mark("scroll",name(target),{scroll:Math.round(target.scrollTop)});
  },true);
  document.addEventListener("submit", e => {
    e.preventDefault();
    if (pending || state !== "active" || !e.isTrusted || !e.submitter) return;
    const op = e.submitter.value;
    const submitted = Date.now();
    mark("submit","op."+op,{},submitted);
    pending = {step:version, submitted, fields:{...Object.fromEntries(new FormData(e.target)),op}};
    $("pending").hidden = false;
    $("controls").inert = true;
  });
  function render(response) {
    version = response.step;
    $("steps").textContent = "已用 " + version + " / " + task.max_steps + " 步";
    const current = $("feed").querySelector(".current");
    if (current) {
      const summary = document.createElement("summary");
      summary.textContent = "步骤 " + (version - 1) + "　" + current.querySelector("h3").textContent;
      const details = document.createElement("details");
      details.append(summary, ...current.childNodes);
      current.replaceWith(details);
    }
    const card = document.createElement("div");
    card.className = "current";
    card.innerHTML = response.html;
    $("feed").prepend(card);
    $("feed").scrollTop = 0;
    pending = null;
    $("pending").hidden = true;
    $("controls").inert = false;
  }
  function tick() {
    const left = Math.max(0, task.seconds-Math.floor((Date.now()-presented)/1000));
    $("timer").textContent = "剩余 " + Math.floor(left/60) + ":" + String(left%60).padStart(2,"0");
  }
  window.trial = {
    arm(data) {
      task = data;
      $("rec").textContent = "准备录制";
      $("rec").classList.remove("live");
      $("count").textContent = "任务 " + data.number + " / " + data.total;
      $("timer").textContent = "";
      $("end").hidden = true;
      $("app").hidden = true;
      $("waiting").hidden = false;
      $("waiting").innerHTML = '<h1>网页交互评测</h1><p>只录制本标签页。请使用模拟数据，不要输入真实凭证或个人信息。</p><button class="primary" id="begin">开始本轮</button>';
      $("begin").onclick = e => {
        if (e.isTrusted) { state = "opening"; $("begin").disabled = true; }
      };
      state = "ready";
      return true;
    },
    present() {
      if (state !== "opening") throw new Error("Cannot open trial");
      $("rec").textContent = "录制中";
      $("rec").classList.add("live");
      $("goal").textContent = task.goal;
      $("role").textContent = task.role;
      $("controls").innerHTML = task.forms;
      $("feed").replaceChildren();
      select("market");
      render(task.initial);
      $("waiting").hidden = true;
      $("app").hidden = false;
      window.scrollTo(0,0);
      presented = Date.now();
      changes = [];
      state = "active";
      tick();
      timer = setInterval(tick,1000);
      return presented;
    },
    poll() {
      return {state, pending, events:changes.splice(0)};
    },
    respond(response) {
      if (state !== "active") throw new Error("Trial not active");
      if (response.finished) {
        clearInterval(timer);
        pending = null;
        state = "done";
        $("app").hidden = true;
        $("end").hidden = false;
        $("pointer").hidden = true;
        $("end-title").textContent = response.finished === "finished" ? "已提交本轮结果" : "本轮已结束";
        $("end-text").textContent = "共 " + response.step + " 步 · " + response.note;
        $("end-answer").innerHTML = response.submission || "";
        window.scrollTo(0,0);
      } else {
        render(response);
      }
      return Date.now();
    },
    saved(last) {
      $("rec").textContent = "录制结束";
      $("rec").classList.remove("live");
      if (last) $("end-text").textContent = "本批次已完成，运行记录和录像已交给评测器。";
      return true;
    }
  };
})();
