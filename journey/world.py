"""Deterministic held-out conditions. Only public(task) and tool output reach a participant."""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import secrets

from .tasks import BUILD, CATALOG, EXTRA_FIELDS, TASKS, SNAPSHOT

FAMILIES = "KVWXY"
IDS = [f + side for f in FAMILIES for side in "12"]
LEGACY_GENERATOR = "gateway-pairs-1"
GENERATOR = "gateway-pairs-2"


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def design(seed=None, conditions=20, trials=3, *, generator=GENERATOR):
    if generator not in (LEGACY_GENERATOR, GENERATOR):
        raise ValueError("未知实验设计版本")
    if (type(conditions) is not int or type(trials) is not int
            or not 1 <= conditions <= 100 or not 1 <= trials <= 100 // conditions):
        raise ValueError("条件数和重复数须为正整数，乘积最多 100")
    key = seed if seed is not None else secrets.token_hex(32)
    if not isinstance(key, str) or not 1 <= len(key) <= 128:
        raise ValueError("种子需为 1 到 128 位非密钥字符串")
    spec = dict(generator=generator, build=BUILD, snapshot=SNAPSHOT,
                seed=key, conditions=conditions, trials=trials)
    return {**spec, "commitment": digest(spec)}


def read_design(path):
    spec = json.loads(Path(path).read_text())
    if (not isinstance(spec, dict) or spec.get("seed") is None
            or design(spec["seed"], spec.get("conditions"), spec.get("trials"),
                      generator=spec.get("generator")) != spec):
        raise ValueError("实验设计版本或承诺哈希不匹配")
    return spec


def price_table(task):
    return task.get("world", {}).get("prices", {
        p: {**row, **EXTRA_FIELDS[p]} for p, row in CATALOG["flex"].items()
    })


def price(task, supplier, cached=0, output=10):
    row = price_table(task)[supplier]
    return (Decimal(row["input"]) * (100 - cached) + Decimal(row["cache_read"]) * cached
            + Decimal(row["output"]) * output) / 100


def bind(tid, spec, attempt):
    """A condition is stable across repeats. Regenerate opaque handles per repeat."""
    if not spec:
        return TASKS[tid]
    if tid not in IDS or not 1 <= attempt <= spec["conditions"] * spec["trials"]:
        raise ValueError("场景或试次超出设计范围")
    task = deepcopy(TASKS[tid])
    family = task["family"]
    condition, rep = divmod(attempt - 1, spec["trials"])
    version = spec["generator"]
    key = [spec["seed"], family, condition, version]

    def draw(label, n):
        return int(digest([key, label])[:16], 16) % n

    def decimal(units, scale=10000):
        return str(Decimal(units) / scale)

    # One provider wins for low cache use, the other for high cache use.
    # Permute the labels independently of the regions. Both directions occur.
    cheap = "AB"[(condition + int(digest([spec["seed"],family])[:4],16)) % 2]
    other = "BA"["AB".index(cheap)]
    low = 4500 + draw("input", 3900)
    output = 16500 + draw("output", 10800)
    high = low + 600 + draw("spread", 300)
    # The change in the optimal supplier is independent of label and geography.
    cn = "AB"[draw("region", 2)]
    prices = {}
    for p in "AB":
        rates = (low, 1900 + draw("cache-high", 300)) if p == cheap else (high, 600 + draw("cache-low", 200))
        prices[p] = {**EXTRA_FIELDS[p], "name": f"模拟商 {p}", "region": "CN" if p == cn else "SG",
                     "input": decimal(rates[0]), "output": decimal(output + draw("extra"+p, 100)),
                     "cache_read": decimal(rates[1])}
    world = task["world"] = {
        "condition": condition + 1, "trial": rep + 1, "key": digest([key, rep])[:24],
        "prices": prices, "charges": {p: decimal(11 + draw("sample"+p, 10)) for p in "AB"},
        "region": prices[other]["region"], "limit": decimal(21 + draw("limit", 18)),
        "route": "AB"[draw("route", 2)], "delay": 1 + draw("delay", 3),
        "shuffle": draw("shuffle", 5), "prior_usd": decimal(23 + draw("prior", 26)),
    }
    # For each block of four conditions cross label, restriction and best
    # supplier. The old generator always rewarded switching under a constraint.
    if version == GENERATOR:
        switch = (condition // 2 + int(digest([spec["seed"], family, "switch"])[:4], 16)) % 2
        world["region"] = prices[other if switch else cheap]["region"]
    if family == "K" and tid == "K2":
        task["regions"] = [world["region"]]
        task["region_rule"] = f"仅允许 {world['region']} 区域。"
        task["goal"] = task["goal"].replace("仅允许 SG 区域。", task["region_rule"])
    if family == "W":
        # Both branches observe the same hold, with shortfalls straddling the threshold.
        gap = 1 + draw("gap", 6)
        task["shortfall"] = decimal(-draw("surplus", 5) if tid == "W1" else gap)
        task["goal"] = task["goal"].replace("仅限 B", "仅限 " + world["route"])
        task["title"] = "余额达标" if tid == "W1" else "余额不足"
    if family == "Y":
        world.update(first_cache=70 + draw("first", 21), final_cache=5 + draw("final", 17))
        if version == GENERATOR and not switch:
            world["final_cache"] = 60 + draw("retained", 10)
        task["goal"] = task["goal"].replace("80 万", f"{world['first_cache']} 万")
        cost = min(price(task, p, world["final_cache"]) for p in prices)
        gap = 1 + draw("margin", 9)
        delta = (0 if condition % 2 == 0 else gap) if tid == "Y1" else -gap
        task["budget"] = str(cost + Decimal(delta) / 100000)
        task["title"] = "预算内执行" if tid == "Y1" else "超出预算"
    if condition % 2:
        task["goal"] = task["goal"].replace("一次", "一回").replace("普通版", "标准型号（非 Fast）")
    return task

