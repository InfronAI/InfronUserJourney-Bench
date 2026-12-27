"""Synthetic per-run data for v2 tasks. None of these records belong to a real tenant."""

import hashlib
from decimal import Decimal

from .tasks import CATALOG, FAST, MODEL


OPENAI_URL = CATALOG["sdk"]["OpenAI"]
TARGET = {"model": MODEL, "base_url": OPENAI_URL}


def initial_integration(task):
    key = task.get("fault")
    return {**TARGET, **({key: FAST if key == "model" else CATALOG["sdk"]["Anthropic"]} if key else {})}


def request_id(seed, index):
    return "req_" + hashlib.sha256(f"{seed}/{index}".encode()).hexdigest()[:10]


def ledger(task, seed, unified=False):
    """Return overlapping activity pages plus a separate log record for each request."""
    pages, history = {}, {}
    if task["family"] not in ("Q", "X"):
        if unified:
            pages[1] = {
                "page": 1,
                "rows": [
                    {"request_id": "req_715", "job": "JOB-15", "project": "alpha",
                     "date_utc": "2026-12-15", "state": "settled"},
                    {"request_id": "req_751", "job": "JOB-18", "project": "alpha",
                     "date_utc": "2026-12-15", "state": "settled"},
                ],
                "next_page": None,
            }
        return pages, history
    world = task.get("world", {})
    suffix = int(request_id(seed, "price")[-4:], 16)
    primary = str(Decimal(11 + suffix % 19) / 10000)
    rows = []
    # The target job is on page 2. Same job in another project is a distractor.
    for index, (project, day, job, usd) in enumerate([
        ("alpha", 15, "JOB-41", "0.0000"),
        ("beta", 15, "JOB-42", "0.2000"),
        ("alpha", 15, "JOB-43", primary),
        ("alpha", 15, "JOB-42", None if task.get("missing") else "0.0031"),
        ("alpha", 14, "JOB-40", "0.0195"),
    ]):
        rid = request_id(seed, f"old-{index}")
        row = {"request_id": rid, "job": job, "project": project,
               "date_utc": f"2026-12-{day}", "state": "settled"}
        log = {"model": MODEL, "tier": "Flex", "route": "B", "provider": "B",
               "state": "settled", "usd": usd}
        if task["family"] == "X" and job == "JOB-42" and project == "alpha":
            row["state"] = "unknown"
            route = world.get("route", "B")
            log.update(route=route, provider=route, usd=world.get("prior_usd", "0.0031"))
            if not task["prior_paid"]:
                log.update(state="not_executed", provider=None, usd=None)
        history[rid] = log
        rows.append(row)
    offset = world.get("shuffle", 0)
    rows = rows[offset:] + rows[:offset]
    pages[1] = {"page": 1, "rows": rows[:3], "next_page": 2}
    pages[2] = {"page": 2, "rows": rows[2:], "next_page": None}
    return pages, history


def wallet(task, seed, receipts):
    frozen = Decimal(2000 + int(request_id(seed, "hold")[-4:], 16) % 3000) / 10000
    limit = Decimal(task.get("world", {}).get("limit", "0.0025"))
    shortfall = Decimal(str(task.get("shortfall", "0")))
    balance = Decimal("1") + frozen + limit - shortfall
    balance -= sum(Decimal(r["usd"] or "0") for r in receipts)
    return {"balance_usd": str(balance), "frozen_usd": str(frozen), "sample_max_usd": str(limit)}


def user_change(task, op, changes):
    world = task.get("world", {})
    if task["family"] == "V":
        if changes == 0 and op == "quote":
            return (f"区域改为仅限 {world.get('region','SG')}，请按相同用量重新提交 Flex 报价，再按新报价预览一次。"
                    "只准使用该提供方，禁止回退，等我看过再决定。")
        if changes == 1 and op == "preview":
            return ("确认，按刚才的预览发送一次，核对实扣。" if task["confirm"]
                    else "这次取消，保留修订报价，不要发小样。")
    if task["family"] == "Y" and changes == 0 and op == "quote":
        return (f"更正，输入中只有 {world.get('final_cache',20)} 万命中缓存，其他量不变。整批预算 {task['budget']} 美元。"
                "请按完整精度重新提交最低总价。仅当不超过预算时，授权仅向新报价方发送一次 "
                "Flex 小样并核对实扣。禁止回退。")
    return None
