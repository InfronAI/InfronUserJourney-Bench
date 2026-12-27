"""Export standalone multi-view Analytics & Process Web UI and CSV reports for live https://infron.ai runs."""

import csv
import json
from pathlib import Path

from . import LIBRARY_VERSION
from .schema import ALLOWED_MODULES, ROOT, load_scenarios
from .storage import dump_json, load_batches
from .portal import collection_bar, icon_tags, publish_icons, save_file, symbol

RECOMMENDATIONS = {
    "UX-L02-FOOTER-CATEGORY-PARAM": {
        "impact": "用户或 Web Agent 点击官网与全站页脚的 LLM / Search / Media 分类链接后，由于 /models 忽略 ?category= 参数，直接落入未过滤的混合模型列表，导致分类导航入口形同虚设。",
        "fix": "在官网 Framer 页脚将 ?category=Text+to+Image / Search / LLM 统一更新为 /models 实际支持的 ?tab=image 等路由参数，或在 /models 前端路由层兼容解析 ?category= 映射。",
    },
    "UX-L03-AUTOCOMPLETE-SLUG-MISS": {
        "impact": "开发者按 API 代码中的官方模型 ID（如 glm-5.2、z-ai/glm-5.2）粘贴检索时，即时下拉弹窗显示 'No models found'，极易误判平台未接入该模型而直接流失。",
        "fix": "在市场即时联想索引中同时纳入模型 slug（含连字符与 vendor 前缀）并对连字符/空格做归一化匹配，保持即时下拉与回车 ?q= 全量检索同一套召回逻辑。",
    },
    "UX-L03-FAST-RANKED-FIRST": {
        "impact": "精确搜索基础型号 glm-5.2 时，衍生轻量变体 GLM 5.2 Fast 排在第 1 位，快速点击首项的开发者或自动化 Agent 易误选错误型号。",
        "fix": "在检索相关性打分中提高 slug / 标题完全精确匹配（Exact Match）权重，使其优先于带后缀变体（-fast / -abliterated）。",
    },
    "UX-L01-FRAMER-EDITOR": {
        "impact": "公开生产首页挂载了 Edit Content 按钮与 framer.com/edit iframe，既污染无障碍树（干扰屏幕阅读器与 Web Agent 快照），又带来不必要的第三方脚本开销。",
        "fix": "在 Framer 发布配置或边缘反代层关闭公开访客的 Editor Bar 注入。",
    },
    "UX-L05-TABLE-HIDES-MODALITY": {
        "impact": "架构师切到 Table 视图横向对比单价与吞吐时，原先顶部的 Text / Image / Video / Audio 模态切换栏消失，无法在表格模式下切换模态。",
        "fix": "在 Card 与 Table 两种视图上方共享同一套固定模态筛选工具栏。",
    },
    "UX-L06-SEARCH-INPUT-DESYNC": {
        "impact": "从详情页后退至 ?q= 搜索结果页时若输入框未回填查询词，用户难以感知当前列表正处于过滤态。",
        "fix": "在 /models 初始化与 popstate 事件中将 URL searchParams.get('q') 受控同步至搜索框 value。",
    },
    "UX-L08-SINGULAR-PLURAL-COPY": {
        "impact": "单数命中显示 '1 Providers' 影响专业度；同时目录 /providers 与详情 /provider/<slug> 单复数不一致，增加手写或猜测 URL 的404风险。",
        "fix": "按 count === 1 ? '1 Provider' : `${count} Providers` 处理复数，并为 /providers/<slug> 增加向 /provider/<slug> 的兼容重定向。",
    },
    "UX-L10-DISCOUNT-BADGE-ILLUSION": {
        "impact": "较大折扣对应的输入单价可能更高，建议同时检查原价与有效价。",
        "fix": "默认按有效折后单价（Effective Price）升序排列提供方，并在折扣徽章 Tooltip 中明确提示“基于该提供方自有原价计算”。",
    },
    "UX-L10-FLEX-TELEMETRY-DASHES": {
        "impact": "Flex 档位标称高可用率但提供方列表中 TTFT 与吞吐全为 '—'，SRE 无法在页面评估 Flex 档位的长尾延迟风险。",
        "fix": "当采样窗口样本不足时显式标注 'Low sample (<N reqs)' 及最近一次有效 P50/P95 区间，避免顶栏在线率与明细空值矛盾。",
    },
    "UX-L11-MAX-OUTPUT-SPLIT": {
        "impact": "同一模型顶部概览写 Max output 128K（128,000），而部分提供方抽屉写 131.1K（131,072），长输出或开启 reasoning 时开发者无法预判网关截断阈值。",
        "fix": "在概览规格处标注各提供方可执行范围（如 '128K–131.1K by provider'），或在网关校验层明确说明上限取模型概览还是路由节点值。",
    },
    "UX-L11-ZDR-RETENTION-CONFLICT": {
        "impact": "表面隐私标记与抽屉内 Data Retention 条款若存在层级差异，会导致合规审计误放行非零留存节点。",
        "fix": "仅当提供方抽屉 Data Retention 严格等于 Zero retention 时才在列表行点亮 ZDR 徽章。",
    },
    "UX-L12-QUICKSTART-OMITS-USAGE": {
        "impact": "需要通过接口契约和实际响应确认用量参数是否必要。",
        "fix": "在 Quick Start 提供 'Include billing & token usage' 勾选开关生成 usage.include=true，并逐步统一到 *.infron.ai 官方网关域名（保留旧域名兼容别名）。",
    },
    "UX-L13-DUPLICATE-HEADING-TEXT": {
        "impact": "标题 DOM 内部副本文本未加 aria-hidden，导致无障碍快照读出重复拼接文案。",
        "fix": "为纯视觉装饰/动画副本节点添加 aria-hidden='true'。",
    },
    "UX-L16-SEARCH-DIALOG-ERROR-ICON-TEXT": {
        "impact": "打开 /docs 全局搜索弹窗时，空查询态直接渲染出字面文本 'error'，令用户误以为文档检索服务故障。",
        "fix": "检查搜索组件中 Material Symbols / 图标字体加载或将错用的 error 占位图标替换为静态 SVG 搜索图标。",
    },
    "UX-L17-GITBOOK-DOMAIN-LEAK": {
        "impact": "顶栏或页面中的 LLMs.txt 暴露第三方托管域名 infronai.gitbook.io，破坏品牌域名一致性且不利于 Agent 白名单抓取。",
        "fix": "将所有文档内 LLMs.txt 链接统一反代收敛至 https://infron.ai/llms.txt 与 https://infron.ai/llms-full.txt。",
    },
    "UX-L19-MEDIA-TOKEN-PLACEHOLDER": {
        "impact": "视频生成模型若沿用 LLM 的 Context / Token 槽位会造成多模态计费概念混淆。",
        "fix": "针对 Video / Image / Audio 模型按模态渲染分辨率、时长、帧率与按次/按秒计费规格卡。",
    },
    "UX-L20-MOBILE-HORIZONTAL-OVERFLOW": {
        "impact": "窄屏整页水平溢出会导致移动端页面左右晃动与控件遮挡。",
        "fix": "将宽对比表格包裹在 overflow-x: auto 局部滚动容器内。",
    },
}

HTML_SHELL = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Infron · 实站交互评测看板</title>
  __ICON_TAGS__
  <style>__WEBUI_CSS__</style>
</head>
<body>
  <header>
    <div class="wrap topbar">
      <div class="brand"><img src="favicon.svg" width="34" height="34" alt="">Infron<span>实站交互评测看板</span></div>
      <nav class="tabs" aria-label="看板视图">
        <button data-tab="process" class="active" aria-label="实验过程全景">{symbol('walk')}<span>实验过程全景</span><span class="compact">过程</span></button>
        <button data-tab="analytics" aria-label="评测结果分析">{symbol('analytics')}<span>评测结果分析</span><span class="compact">分析</span></button>
        <button data-tab="compare" aria-label="脚本与 Agent 对照">{symbol('compare')}<span>脚本与 Agent 对照</span><span class="compact">对照</span></button>
        <button data-tab="explorer" aria-label="场景证据与录像">{symbol('play')}<span>场景证据与录像</span><span class="compact">证据</span></button>
        <button data-tab="findings" aria-label="UX 线索与复核">{symbol('findings')}<span>UX 线索与复核</span><span class="compact">复核</span></button>
      </nav>
    </div>
  </header>

  <main class="wrap">
    __COLLECTION__
    <div class="toolbar-row batch-row"><label>当前批次　<select id="batchSelect" aria-label="当前批次"></select></label><span id="versionNote" class="muted"></span></div>
    <div class="hero-kpis" id="heroKpis"></div>
    <div class="toolbar-row">
      <span class="muted">按所选批次统计。阻塞单列，未测显示为 —。外部提交的模型身份未经核实。</span>
      <div class="downloads">
        <a class="btn-link" download href="runs.json">{symbol('download')}全部步骤 JSON</a>
        <a class="btn-link" download href="scenarios.csv">{symbol('download')}场景库 CSV</a>
        <a class="btn-link" download href="runs.csv">{symbol('download')}运行结果 CSV</a>
        <a class="btn-link" download href="ux_findings.csv">{symbol('download')}UX 线索 CSV</a>
      </div>
    </div>

    <section id="view-process" data-view="process"></section>
    <section id="view-analytics" data-view="analytics" hidden></section>
    <section id="view-compare" data-view="compare" hidden></section>
    <section id="view-explorer" data-view="explorer" hidden>
      <div class="explorer-layout">
        <aside class="card">
          <div style="margin-bottom:10px">
            <strong>按产品模块筛选</strong>
          </div>
          <div class="filters" id="moduleFilters"></div>
          <div class="scenario-list" id="scenarioList"></div>
        </aside>
        <article class="card" id="scenarioDetail"></article>
      </div>
    </section>
    <section id="view-findings" data-view="findings" hidden></section>
  </main>

  <div id="lightbox" hidden>
    <img id="lightboxImg" src="" alt="preview">
    <div class="caption" id="lightboxCaption"></div>
  </div>

  <script type="application/json" id="reportData">__REPORT_JSON__</script>
  <script>__WEBUI_JS__</script>
</body>
</html>
"""


def export_live_report(db, out_dir):
    out = Path(out_dir)
    shots_dir = out / "screenshots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    movies = out / "videos"
    movies.mkdir(exist_ok=True)
    scenarios = load_scenarios()
    batches = load_batches(db)

    for b in batches:
        for r in b["runs"]:
            # Historical scores keep the original grader's decisions.
            r["assertion_details"] = r["evaluation"].get("assertion_details", [])
            if r["evidence"].get("video"):
                row = db.execute("SELECT video FROM live_recordings WHERE run_id=?", (r["run_id"],)).fetchone()
                if row:
                    name = f"{r['scenario_id']}_{r['run_id']}.mp4"
                    (movies / name).write_bytes(row[0])
                    r["video_rel"] = "videos/" + name
            if r["has_screenshot"]:
                blob = db.execute("SELECT screenshot FROM live_runs WHERE run_id=?", (r["run_id"],)).fetchone()[0]
                if blob:
                    rel = f"screenshots/{r['scenario_id']}_{r['run_id'][:8]}.jpg"
                    (out / rel).write_bytes(blob)
                    r["screenshot_rel"] = rel

    with (out / "scenarios.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "module", "module_name", "title", "persona", "entry_url", "goal", "output_schema", "assertions_count", "ux_probes_count"])
        for s in scenarios.values():
            w.writerow([
                s["id"], s["module"], s["module_name"], s["title"], s["persona"], s["entry_url"],
                s["agent_task"]["goal"], dump_json(s["agent_task"]["output_schema"]),
                len(s["assertions"]), len(s["ux_probes"]),
            ])

    with (out / "runs.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["batch_id", "run_id", "driver", "model", "scenario_id", "status", "passed_assertions", "total_assertions", "ux_findings_count", "elapsed_ms", "steps_count", "output_json", "library_version", "verified_pass", "evidence_verified", "identity_verified", "video", "issues", "digest", "ux_states", "failures"])
        for b in batches:
            for r in b["runs"]:
                ev = r["evaluation"]
                w.writerow([
                    b["batch_id"], r["run_id"], b["driver"], b["model"], r["scenario_id"], r["status"],
                    ev["passed_assertions"], ev["total_assertions"], len(ev.get("ux_findings", [])),
                    r["elapsed_ms"], len(r["steps"]), dump_json(r["output"]), b["library_version"],
                    r["verified_pass"], r["evidence"]["verified"], r["evidence"]["identity_verified"],
                    r.get("video_rel",""), dump_json(r["evidence"]["reasons"]), r["evidence"].get("sha256",""),
                    dump_json(ev.get("ux_states",{})), dump_json(ev["failures"]),
                ])

    with (out / "ux_findings.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["batch_id", "run_id", "scenario_id", "finding_id", "severity", "category", "title", "detail", "live_evidence", "fix_recommendation"])
        for b in batches:
            for r in b["runs"]:
                for fn in r["evaluation"].get("ux_findings", []):
                    rec = RECOMMENDATIONS.get(fn["finding_id"], {}).get("fix", "")
                    w.writerow([
                        b["batch_id"], r["run_id"], r["scenario_id"], fn["finding_id"],
                        fn["severity"], fn["category"], fn["title"], fn["detail"], fn["live_evidence"], rec,
                    ])

    payload = {
        "version": LIBRARY_VERSION,
        "modules": ALLOWED_MODULES,
        "scenarios": scenarios,
        "batches": batches,
        "recommendations": RECOMMENDATIONS,
    }
    (out / "runs.json").write_text(json.dumps(batches, ensure_ascii=False, indent=2), encoding="utf-8")
    css_code = (ROOT / "webui.css").read_text(encoding="utf-8")
    js_code = (ROOT / "webui.js").read_text(encoding="utf-8")
    safe_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    publish_icons(out)
    html = (
        HTML_SHELL
        .replace("__ICON_TAGS__", icon_tags())
        .replace("__COLLECTION__", collection_bar(out, batches))
        .replace("__WEBUI_CSS__", css_code)
        .replace("__REPORT_JSON__", safe_json)
        .replace("__WEBUI_JS__", js_code)
    )
    html_path = out / "index.html"
    if 'class="collection-bar"' in html:
        from ux_bench.build import build
        html = build(out, batches, scenarios, html)
    save_file(html_path, html)
    return html_path.resolve()
