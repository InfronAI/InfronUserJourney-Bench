"""Grade answers independently from evidence provenance and UX observations."""

from decimal import Decimal
import re
from urllib.parse import parse_qs, urlsplit

PRICE = re.compile(
    r"(.+?)\s*\(?(\d+(?:\.\d+)?)%\s*off,?\s*Input\s*\$(\d+(?:\.\d+)?)/M,?"
    r"\s*Output\s*\$(\d+(?:\.\d+)?)/M\)?", re.I)
ARRAYS = {"experience_tabs", "table_headers", "collection_titles", "quickstart_languages",
          "routing_strategies", "main_nav_sections", "visited_sections"}


def price_row(value):
    m = PRICE.fullmatch(value.strip()) if isinstance(value, str) else None
    if not m or not m[1].strip() or Decimal(m[2]) > 100:
        return None
    return (" ".join(m[1].split()).casefold(), *(Decimal(x) for x in m.groups()[1:]))


def site_url(value):
    if not isinstance(value, str) or "\\" in value or any(c.isspace() for c in value):
        return False
    try:
        u = urlsplit(value)
        return u.scheme == "https" and u.netloc.lower() in {"infron.ai", "infron.ai:443"}
    except ValueError:
        return False


def matches_url(value, target):
    if not site_url(value):
        return False
    u = urlsplit(value)
    if target.startswith(("q=", "tab=")):
        target = "/models?" + target
    t = urlsplit(target)
    path = t.path
    if path.endswith("/"):
        if not u.path.startswith(path) or not u.path[len(path):].strip("/"):
            return False
    elif u.path.rstrip("/") != path.rstrip("/"):
        return False
    query = parse_qs(u.query, keep_blank_values=True)
    return all(query.get(k) == v for k, v in parse_qs(t.query).items())


def check_assertion(assertion, output, observation=None):
    field, kind, expected = assertion["field"], assertion["kind"], assertion.get("expected")
    if not isinstance(output, dict) or field not in output:
        return False, f"缺少输出字段 · {field}"
    actual = output[field]
    text = isinstance(actual, str) and bool(actual.strip())
    strings = isinstance(actual, list) and bool(actual) and all(
        isinstance(x, str) and x.strip() for x in actual)
    if kind == "field_equals":
        ok = type(actual) is type(expected) and actual == expected
    elif kind == "field_not_equals":
        ok = text and actual != expected
    elif kind == "field_contains":
        if field == "visited_sections":
            ok = strings and any(matches_url(x, expected + "/") or matches_url(x, expected) for x in actual)
        elif field in ARRAYS:
            ok = strings and expected.casefold() in {x.strip().casefold() for x in actual}
        else:
            ok = text and expected.casefold() in actual.casefold()
    elif kind == "url_contains":
        ok = matches_url(actual, expected)
    elif kind == "field_min":
        ok = type(actual) is int and actual >= expected
        if ok and observation is not None:
            ok = actual == observation.get(field)
    elif kind == "field_type":
        ok = type(actual) is {"bool": bool, "int": int, "str": str, "list": list}[expected]
        if expected == "str":
            ok = ok and text
    elif kind == "list_nonempty":
        ok = strings
    elif kind == "list_matches":
        ok = strings and len(actual) == 2 and all(re.fullmatch(expected, v, re.I) for v in actual)
    elif kind == "field_regex":
        ok = text and re.fullmatch(expected, actual.strip(), re.I) is not None
    elif kind == "price_row":
        parsed = price_row(actual)
        ok = parsed is not None
        if observation is not None:
            ok = ok and parsed == price_row(observation.get(field))
    else:
        raise ValueError(f"未知断言类型: {kind}")
    return bool(ok), (f"{field} · 通过" if ok else f"{field} 未满足 {kind} {expected!r}，实际 {actual!r}")


def evaluate_run(scenario, payload, *, observation=None):
    """Only the caller can provide a separate observation. Never trust one in an external answer."""
    sid = scenario["id"]
    blocked = payload.get("blocked") is True
    output = payload.get("output")
    output = output if isinstance(output, dict) else {}
    failures, checks, findings, states = [], [], [], {}
    if blocked or payload.get("error"):
        failures.append(str(payload.get("error") or "浏览器或网络环境受阻"))
    if not blocked:
        for a in scenario["assertions"]:
            ok, detail = check_assertion(a, output, observation)
            checks.append({"kind": a["kind"], "field": a["field"], "ok": ok, "detail": detail})
            if not ok:
                failures.append(detail)
        if sid == "L14" and all(c["ok"] for c in checks if c["field"].endswith("budget_usd")):
            if Decimal(output["default_budget_usd"]) == Decimal(output["modified_budget_usd"]):
                failures.append("预算修改前后必须不同")
        if sid == "L10":
            rows = [price_row(output.get(f"flex_rank{i}_provider")) for i in (1, 2)]
            if all(rows) and rows[0][0] == rows[1][0]:
                failures.append("两行供应商名称重复")
    signals = payload.get("ux_signals")
    signals = signals if isinstance(signals, dict) else {}
    evidence = payload.get("ux_evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    for probe in scenario["ux_probes"]:
        key = probe["trigger_field"]
        signal, detail = signals.get(key), evidence.get(key)
        if blocked or key not in signals:
            state = "untested"
        elif type(signal) is not bool:
            state = "invalid"
        elif not signal:
            state = "clear"
        elif not isinstance(detail, str) or not detail.strip():
            state = "unsubstantiated"
        else:
            state = "flagged"
            findings.append({"finding_id": probe["id"], "scenario_id": sid, "live_evidence": detail,
                             **{k: probe[k] for k in ("severity", "category", "title", "detail")}})
        states[probe["id"]] = state

    return {
        "status": "BLOCKED" if blocked else "FAIL" if failures else "PASS",
        "passed_assertions": sum(a["ok"] for a in checks),
        "total_assertions": len(checks),
        "assertion_details": checks,
        "failures": failures,
        "ux_findings": findings,
        "ux_states": states,
        "pricing_checked": sid == "L10" and observation is not None and not blocked,
    }
