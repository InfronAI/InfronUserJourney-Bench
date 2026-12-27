"""Schema validation, filtering, and Web-Agent prompt projection for live infron.ai scenarios."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit

from . import LIBRARY_VERSION

ROOT = Path(__file__).resolve().parent
SCENARIOS_PATH = ROOT / "scenarios.json"

ALLOWED_MODULES = {
    "landing": "官网首页与跨模块入口",
    "marketplace": "模型市场检索与筛选",
    "collections_providers": "模型专题与供应商目录",
    "model_detail": "模型详情、合规抽屉与代码生成",
    "prism_playground": "Infron Prism 路由试验台",
    "docs": "开发者文档中心",
    "auth_responsive": "登录鉴权回跳与跨端适配",
}
ALLOWED_ASSERTION_KINDS = {
    "field_equals",
    "field_not_equals",
    "field_contains",
    "field_min",
    "price_row",
    "field_regex",
    "list_matches",
    "field_type",
    "list_nonempty",
    "url_contains",
}
ALLOWED_SEVERITIES = {"high", "medium", "low"}


def load_scenarios(path=SCENARIOS_PATH):
    items = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_scenarios(items)
    return {item["id"]: item for item in items}


def library_digest(scenarios=None):
    data = list((scenarios or load_scenarios()).values())
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(canonical.encode("utf-8")).hexdigest()[:16]


def validate_scenarios(items):
    if not isinstance(items, list) or not items:
        raise ValueError("场景库必须是非空列表")
    seen_ids = set()
    seen_probes = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("场景项必须是对象")
        required = {
            "id", "module", "module_name", "title", "persona", "entry_url",
            "safety_policy", "agent_task", "probe", "assertions", "ux_probes",
        }
        if set(item.keys()) != required:
            missing = required - set(item.keys())
            extra = set(item.keys()) - required
            raise ValueError(f"场景字段不合法 {item.get('id')}: missing={missing}, extra={extra}")
        sid = item["id"]
        if not isinstance(sid, str) or sid in seen_ids:
            raise ValueError(f"重复或无效的场景编号: {sid}")
        seen_ids.add(sid)
        if item["module"] not in ALLOWED_MODULES:
            raise ValueError(f"未知模块分组: {item['module']}")
        parsed = urlsplit(item["entry_url"])
        if parsed.scheme != "https" or parsed.hostname != "infron.ai":
            raise ValueError(f"真实站点场景入口必须指向 https://infron.ai: {item['entry_url']}")
        if item["safety_policy"] != "read_only_no_paid_inference":
            raise ValueError(f"安全策略必须声明为 read_only_no_paid_inference: {sid}")
        task = item["agent_task"]
        if (not isinstance(task, dict) or not isinstance(task.get("goal"), str)
                or not task["goal"].strip() or not isinstance(task.get("output_schema"), dict)
                or not task["output_schema"]):
            raise ValueError(f"agent_task 定义不完整: {sid}")
        if not isinstance(item["probe"], str) or item["probe"] in seen_probes:
            raise ValueError(f"probe 名称必须唯一: {sid}")
        seen_probes.add(item["probe"])
        if not isinstance(item["assertions"], list) or not item["assertions"]:
            raise ValueError(f"每个场景至少需要一条断言: {sid}")
        for assertion in item["assertions"]:
            if assertion.get("kind") not in ALLOWED_ASSERTION_KINDS or "field" not in assertion:
                raise ValueError(f"无效断言定义 {sid}: {assertion}")
            if assertion["field"] not in task["output_schema"]:
                raise ValueError(
                    f"断言字段 {assertion['field']} 必须包含在 agent_task.output_schema 中 ({sid})"
                )
        uncovered = set(task["output_schema"]) - {a["field"] for a in item["assertions"]}
        if uncovered:
            raise ValueError(f"{sid} 存在无断言字段 {sorted(uncovered)}")
        for ux in item["ux_probes"]:
            if (not isinstance(ux, dict) or ux.get("severity") not in ALLOWED_SEVERITIES
                    or not ux.get("id") or not ux.get("trigger_field")):
                raise ValueError(f"无效 UX 探针定义 {sid}: {ux}")
    return {
        "version": LIBRARY_VERSION,
        "scenarios": len(items),
        "modules": len({i["module"] for i in items}),
        "assertions": sum(len(i["assertions"]) for i in items),
        "ux_probes": sum(len(i["ux_probes"]) for i in items),
    }


def select_scenarios(spec="all", scenarios=None):
    catalog = scenarios or load_scenarios()
    if not spec or spec == "all":
        return list(catalog.values())
    if spec in ALLOWED_MODULES:
        return [s for s in catalog.values() if s["module"] == spec]
    chosen = []
    for token in (t.strip() for t in spec.split(",") if t.strip()):
        if token in ALLOWED_MODULES:
            chosen.extend(s for s in catalog.values() if s["module"] == token)
        elif token in catalog:
            chosen.append(catalog[token])
        else:
            raise ValueError(f"未知的真实站点场景或模块: {token}")
    deduped = {}
    for s in chosen:
        deduped[s["id"]] = s
    return list(deduped.values())


def public_agent_prompt(scenario):
    """Return ONLY what an evaluated Web Agent is allowed to see (no internal selectors or expected values)."""
    return deepcopy({
        "id": scenario["id"],
        "module": scenario["module"],
        "persona": scenario["persona"],
        "entry_url": scenario["entry_url"],
        "safety_policy": (
            "仅在真实 https://infron.ai 站点内执行只读/访客 UI 交互；"
            "严禁提交真实登录凭据、严禁绕过验证码、严禁发送会产生计费的线上推理请求。"
        ),
        "goal": scenario["agent_task"]["goal"],
        "output_schema": scenario["agent_task"]["output_schema"],
    })
