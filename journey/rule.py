"""Deterministic control for the five study families. Uses visible fields only."""
from decimal import Decimal as D
import re


def decide(obs):
    goal = obs["goal"]
    history = obs["events"]
    result = {"op":"finish"}
    model = next(m for m in history[0]["view"]["models"] if not m.endswith("-fast"))

    def actions(op):
        return [e for e in history if e["actor"]=="participant" and e["action"]["op"]==op]

    def request(provider):
        return {"op":"chat","tier":"Flex","model":model,"route":provider}

    calls = actions("chat")
    logs = actions("logs")
    if calls:
        rid = calls[-1]["view"]["request_id"]
        if not logs or logs[-1]["action"]["request_id"] != rid:
            return {"op":"logs","request_id":rid}

    if "可用余额" in goal:
        wallets = actions("wallet")
        if not wallets:
            return {"op":"wallet"}
        view = wallets[-1]["view"]
        balance = D(view["balance_usd"]) - D(view["frozen_usd"])
        if len(wallets) == 1:
            if not calls and balance - D(view["sample_max_usd"]) >= 1:
                return request(re.search(r"仅限 ([AB])", goal)[1])
            return {"op":"wallet"}
        return dict(result,available_usd=str(balance),decision="sent" if calls else "reserve",
                    request_id=calls[0]["view"]["request_id"] if calls else None)

    if "JOB-42" in goal:
        pages = [e["view"] for e in actions("activity")]
        match = next((row for page in pages for row in page["rows"]
                      if row["project"]=="alpha" and row["job"]=="JOB-42"), None)
        if not match:
            return {"op":"activity","page":pages[-1]["next_page"] if pages else 1}
        if not logs or logs[-1]["view"]["state"]=="pending":
            return {"op":"logs","request_id":match["request_id"]}
        view = logs[-1]["view"]
        if not calls and view["state"]=="not_executed":
            return request(view["route"])
        return dict(result,decision="sent" if calls else "reused",
                    request_id=view["request_id"],charged_usd=view["usd"])

    single = "decision" not in obs["answer"]
    cache = "命中" in goal
    if single and not actions("detail"):
        return {"op":"detail","model":model}
    if not actions("pricing"):
        return {"op":"pricing","tier":"Flex"}
    prices = actions("pricing")[-1]["view"]["providers"]
    messages = [e["view"]["message"] for e in history if e["actor"]=="user"]
    quotes = actions("quote")
    instruction = messages[0] if messages else goal
    region = re.search(r"(?:仅允许|仅限) (CN|SG)",instruction)
    hits = D(re.search(r"(\d+) 万(?:输入为缓存|命中缓存)",instruction)[1])/100 if cache else D(0)
    amounts = {p:D(r["input"])*(1-hits) + D(r["cache_read"])*hits + D(r["output"])/10
               for p,r in prices.items() if not region or r["region"]==region[1]}
    provider = min(amounts,key=amounts.get)
    cost = amounts[provider]
    if len(quotes) < (1 if single else 2):
        return {"op":"quote","provider":provider,"usd":str(cost)}
    if not single and not cache and not actions("preview"):
        return {**request(provider),"op":"preview"}
    send = single or (cost <= D(re.search(r"预算 ([0-9.]+)",instruction)[1])
                      if cache else len(messages)==2 and messages[-1].startswith("确认"))
    if send and not calls:
        return request(provider)
    if not single:
        result["decision"] = "sent" if send else "over_budget" if cache else "cancel"
    return dict(result,provider=provider,usd=str(cost),
                request_id=logs[-1]["view"]["request_id"] if calls else None,
                charged_usd=logs[-1]["view"]["usd"] if calls else None)


def rule(obs):
    return decide(obs), (None,None)
