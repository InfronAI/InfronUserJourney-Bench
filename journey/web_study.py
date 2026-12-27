"""Check a shared, manually recorded public UI walk. This never creates scored runs."""

import json
from decimal import Decimal

from .tasks import CATALOG, EXTRA_FIELDS, ROOT, SUITES, TASKS


def check_study(study):
    events = study["events"]
    overview, rates, baidu, alibaba, sdk = [event["facts"] for event in events]
    if study["status"] != "UNSCORED":
        raise ValueError("公开页走查须与独立运行分开")
    expected_ids = set(SUITES["pages"])
    if {r["task"] for r in study["answers"]} != expected_ids or len(study["answers"]) != len(expected_ids):
        raise ValueError("网页核对清单中存在重复或缺失的题目")
    checks = [
        overview["model"] == CATALOG["model"],
        int(overview["context_label"].removesuffix("M")) * 1_000_000 == CATALOG["context"],
        int(overview["output_label"].removesuffix("K")) * 1000 == CATALOG["max_output"],
        sdk == CATALOG["sdk"],
    ]
    for supplier in (baidu, alibaba):
        code = supplier["provider"]
        source = {**CATALOG["flex"][code], **EXTRA_FIELDS[code]}
        checks.extend(supplier[k] == source[k] for k in ("region","byok","quantization"))
        checks.extend(rates[code][k] == source[k] for k in ("name","input","output","cache_read"))
    study["aligned"] = all(checks)
    study["output_notes"] = {item.get("provider", "overview"):item["output_label"]
                             for item in (overview, alibaba, baidu)}
    for row in study["answers"]:
        task = TASKS[row["task"]]
        answer = row["answer"]
        family = task["family"]
        if family == "A":
            context = int(overview["context_label"][:-1]) * 1_000_000
            expected = {"model":overview["model"], "context":context, "fits":task["tokens"]+1000 <= context}
            evidence = 1
        elif family == "C":
            expected = {"base_url":sdk[task["sdk"]]}
            evidence = 5
        else:
            hit = Decimal(task.get("cached",0)) / 100
            output = Decimal(task.get("output",10)) / 100
            costs = {code:Decimal(r["input"])*(1-hit) + Decimal(r["cache_read"])*hit
                     + Decimal(r["output"])*output for code,r in rates.items()}
            expected = {"provider":min(costs,key=costs.get),"usd":min(costs.values())}
            if family == "M":
                expected["saving_usd"] = max(costs.values()) - min(costs.values())
            evidence = 2
        row["matches"] = (row["evidence"] == evidence and answer.keys() == expected.keys()
                          and all(Decimal(str(answer[k])) == v if isinstance(v,Decimal)
                                  else type(answer[k]) is type(v) and answer[k] == v
                                  for k,v in expected.items()))
    return study


def load_study():
    return check_study(json.loads((ROOT / "web_study.json").read_text()))
