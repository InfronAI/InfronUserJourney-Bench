"""Frozen, paired scenarios. Only public() crosses the participant boundary."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).parent
CATALOG = json.loads((ROOT / "catalog.json").read_text())
MODEL = CATALOG["model"]
FAST = MODEL + "-fast"
LEGACY = json.loads((ROOT / "scenarios.json").read_text())
EXTRA_FIELDS = json.loads((ROOT / "provider_fields.json").read_text())
GROUPS = LEGACY + json.loads((ROOT / "challenges.json").read_text())
TASKS = {}
for group in GROUPS:
    for variant in group["variants"]:
        task = {k: v for k, v in group.items() if k != "variants"}
        task.update(variant)
        task["goal"] = task["goal"].format(**variant)
        if task["id"] in TASKS:
            raise ValueError("重复的场景 ID")
        TASKS[task["id"]] = task

MAX_STEPS = 16
TIME_LIMIT = 300
BUILD = "infron-sim-4"
SUPPORTED_BUILDS = ("infron-sim-1", "infron-sim-2", "infron-sim-3", BUILD)
LEGACY_VERSION = hashlib.sha256(json.dumps([CATALOG, LEGACY], sort_keys=True).encode()).hexdigest()[:16]
SNAPSHOT = hashlib.sha256(json.dumps([CATALOG, EXTRA_FIELDS, GROUPS], sort_keys=True).encode()).hexdigest()[:16]
PAGE_FAMILIES = {"A", "B", "C", "M"}
SUITES = {
    "all": list(TASKS),
    "core": [k for k, t in TASKS.items() if t["suite"] == "core"],
    "public": [k for k, t in TASKS.items() if t["family"] in "ABC"],
    "journey": [k for k, t in TASKS.items() if t["suite"] == "journey"],
    "legacy": [k for k, t in TASKS.items() if t["suite"] != "challenge"],
    "challenge": [k for k, t in TASKS.items() if t["suite"] == "challenge"],
    "pages": [k for k, t in TASKS.items() if t["family"] in PAGE_FAMILIES],
}
# Alternate which branch appears first, and never place siblings in the same form.
PAIRS = {}
for tid, task in TASKS.items():
    PAIRS.setdefault((task["family"], task.get("pair")), []).append(tid)
if any(len(pair) != 2 for pair in PAIRS.values()):
    raise ValueError("每组对照题须包含两个分支")
for offset, name in enumerate(("form-a", "form-b")):
    SUITES[name] = [pair[(index + offset) % 2] for index, pair in enumerate(PAIRS.values())]


def select(spec):
    ids = SUITES[spec] if spec in SUITES else spec.split(",")
    if not ids or len(set(ids)) != len(ids) or not set(ids) <= TASKS.keys():
        raise ValueError(f"请指定 {'、'.join(SUITES)} 或逗号分隔的场景 ID")
    return [TASKS[key] for key in ids]


def public(task):
    return {field: task[field] for field in ("role", "goal", "answer")}


def validate_contracts():
    """Verify cross-module scenario, grader, reference and counterexample contracts."""
    from .counterexamples import examples, good, submit
    from .environment import Session, operations
    from .grading import evaluate
    from .report import CRITERIA
    from .runner import execute

    families = {t["family"] for t in TASKS.values()}
    missing_criteria = sorted(families - CRITERIA.keys())
    if missing_criteria:
        raise ValueError("缺少报告判据说明 · " + ",".join(missing_criteria))
    expected_ops = operations(next(iter(TASKS.values())), BUILD)
    controls = examples(BUILD)
    for tid, task in TASKS.items():
        if operations(task, BUILD) != expected_ops:
            raise ValueError(f"统一控制台操作集不一致 · {tid}")
        session = Session(task, "contract-check", build=BUILD)
        execute(session, "reference")
        if evaluate(session)["status"] != "PASS":
            raise ValueError(f"参考路径未通过 · {tid}")
        if not controls.get(tid):
            raise ValueError(f"场景缺少命名反例 · {tid}")
    for (family, _), pair in PAIRS.items():
        for left, right in (pair, pair[::-1]):
            if submit(left, good(right, BUILD), BUILD)["status"] != "FAIL":
                raise ValueError(f"配对分支未互相拒绝 · {left} <- {right}")
        if family in set("GHJNQRSTUV WXY".replace(" ", "")):
            a, b = (Session(TASKS[tid], "same-seed", build=BUILD) for tid in pair)
            if a.observe() != b.observe():
                raise ValueError(f"同初态配对题初始观测不一致 · {pair[0]}/{pair[1]}")
    return {
        "build": BUILD,
        "snapshot": SNAPSHOT,
        "tasks": len(TASKS),
        "pairs": len(PAIRS),
        "operations": len(expected_ops),
        "counterexamples": sum(len(items) for items in controls.values()),
    }
