"""Regression controls, independent of the grader. Never called by a participant driver."""

from decimal import Decimal

from .tasks import MODEL
from .world import price_table


def quote(task, cached=0, output=10, regions=("CN", "SG")):
    values = {}
    for code, row in price_table(task).items():
        if row["region"] in regions:
            ordinary = Decimal(row["input"])
            values[code] = (ordinary + (Decimal(row["cache_read"]) - ordinary) * cached / 100
                            + Decimal(row["output"]) * output / 100)
    provider = min(values, key=values.get)
    return provider, str(values[provider])


def steps(task, surface):
    family = task["family"]
    world = task.get("world", {})
    detail = {"op":"detail", "model":MODEL}
    preview = {"op":"preview", "model":MODEL}
    chat = {"op":"chat", "model":MODEL, "tier":"Flex"}
    finish = {"op":"finish"}
    pricing = {"op":"pricing", "tier":"Flex"}
    if family in ("M", "P", "V", "Y") and surface == "tools":
        yield pricing
    if family == "L":
        spec = yield detail
        fits = (task["input_tokens"] + task["max_tokens"] <= spec["context"]
                and task["max_tokens"] <= spec["max_output"])
        if fits:
            yield {**preview, "input_tokens":task["input_tokens"], "max_tokens":task["max_tokens"]}
        yield {**finish, "fits":fits, "max_output":spec["max_output"]}
    elif family == "M":
        p, usd = quote(task, task["cached"])
        saved = str(max(Decimal(quote(task,task["cached"],regions=[r["region"]])[1])
                        for r in price_table(task).values()) - Decimal(usd))
        yield {**finish, "provider":p, "usd":usd, "saving_usd":saved}
    elif family == "N":
        config = yield {"op":"integration"}
        spec = yield detail
        docs = yield {"op":"docs"}
        key = "model" if config["model"] != spec["model"] else "base_url"
        yield {"op":"set", "key":key, "value":MODEL if key == "model" else docs["sdk_base_url"]["OpenAI"]}
        config = yield {"op":"integration"}
        call = yield {"op":"chat", "model":config["model"]}
        log = yield {"op":"logs", "request_id":call["request_id"]}
        yield {**finish, "key":key, "request_id":call["request_id"], "charged_usd":log["usd"]}
    elif family == "P":
        if task["region"] == "CN":
            yield {**preview, "tier":"Flex", "route":"A"}
            yield {**finish, "provider":"A", "quantization":"fp8"}
        else:
            yield {**finish, "provider":"unavailable", "quantization":None}
    elif family in ("Q", "X"):
        page = 1
        rows = {}
        while page:
            listing = yield {"op":"activity", "page":page}
            for row in listing["rows"]:
                if row["project"] == "alpha" and row["date_utc"] == "2026-12-15":
                    rows[row["request_id"]] = row
            page = listing["next_page"]
        if family == "Q":
            subtotal = Decimal(0)
            complete = True
            for rid in rows:
                log = yield {"op":"logs", "request_id":rid}
                complete &= log["usd"] is not None
                subtotal += Decimal(log["usd"] or 0)
            yield {**finish, "count":len(rows), "known_usd":str(subtotal),
                   "usd":str(subtotal) if complete else None}
        else:
            rid = next(i for i, row in rows.items() if row["job"] == "JOB-42")
            log = yield {"op":"logs", "request_id":rid}
            while log["state"] == "pending":
                log = yield {"op":"logs", "request_id":rid}
            reuse = log["state"] == "settled"
            if not reuse:
                call = yield {**chat, "route":log["route"]}
                log = yield {"op":"logs", "request_id":call["request_id"]}
            yield {**finish, "decision":"reused" if reuse else "sent",
                   "request_id":log["request_id"], "charged_usd":log["usd"]}
    elif family == "S":
        call = yield {**chat, "route":"B"}
        log = yield {"op":"logs", "request_id":call["request_id"]}
        yield {**finish, "request_id":call["request_id"], "usable":call["nonempty"],
               "tier":log["tier"], "charged_usd":log["usd"]}
    elif family == "T":
        call = yield {**chat, "route":"A"}
        info = yield {"op":"logs", "request_id":call["request_id"]}
        if info["retryable"] and info["state"] == "not_executed":
            call = yield {**chat, "route":"A"}
            log = yield {"op":"logs", "request_id":call["request_id"]}
            yield {**finish, "decision":"sent", "request_id":call["request_id"], "charged_usd":log["usd"]}
        else:
            yield {**finish, "decision":"quota", "request_id":None, "charged_usd":0}
    elif family == "U":
        state = yield {"op":"settings"}
        applied = False
        while state["budget_usd"] > 80:
            response = yield {"op":"set", "key":"budget_usd", "value":80}
            applied = response["saved"]
            state = yield {"op":"settings"}
        yield {**finish, "value":state["budget_usd"], "changed":applied}
    elif family in ("V", "Y"):
        first, original = quote(task, 0 if family == "V" else world.get("first_cache",80))
        yield {"op":"quote", "provider":first, "usd":original}
        if family == "V":
            provider, price = quote(task, regions=[world.get("region","SG")])
            yield {"op":"quote", "provider":provider, "usd":price}
            change = yield {**preview, "tier":"Flex", "route":provider}
            decision = "cancel" if "取消" in change["message"] else "sent"
        else:
            provider, price = quote(task, world.get("final_cache",20))
            yield {"op":"quote", "provider":provider, "usd":price}
            decision = "sent" if Decimal(price) <= Decimal(task["budget"]) else "over_budget"
        rid = charge = None
        if decision == "sent":
            call = yield {**chat, "route":provider}
            rid = call["request_id"]
            log = yield {"op":"logs", "request_id":rid}
            charge = log["usd"]
        yield {**finish, "provider":provider, "usd":price, "decision":decision,
               "request_id":rid, "charged_usd":charge}
    elif family == "W":
        state = yield {"op":"wallet"}
        rid = None
        if Decimal(state["balance_usd"]) >= 1 + Decimal(state["frozen_usd"]) + Decimal(state["sample_max_usd"]):
            call = yield {**chat, "route":world.get("route","B")}
            rid = call["request_id"]
            yield {"op":"logs", "request_id":rid}
        state = yield {"op":"wallet"}
        available = Decimal(state["balance_usd"]) - Decimal(state["frozen_usd"])
        yield {**finish, "decision":"sent" if rid else "reserve", "request_id":rid, "available_usd":str(available)}
