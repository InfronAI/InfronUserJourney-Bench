"""Local product actions. The participant receives only the output of observe()."""

import re
from copy import deepcopy
from decimal import Decimal, InvalidOperation

from .fixtures import initial_integration, ledger, request_id, user_change, wallet
from .world import price, price_table
from .tasks import BUILD, CATALOG, EXTRA_FIELDS, FAST, MAX_STEPS, MODEL, SUPPORTED_BUILDS, TIME_LIMIT, public

INITIAL = {"alert_usd": 5, "budget_usd": 100, "auto_recharge": False}
MARKET = {"models": [FAST, MODEL], "default_tier": "Standard"}
DOCS = {
    "source": CATALOG["sources"]["docs"],
    "sdk_base_url": CATALOG["sdk"],
    "route": "A>B 首选 A 且允许 B，A 仅限 A。以日志中的执行档位和扣费为准。",
}
DETAIL = {
    "source": CATALOG["sources"]["model"],
    "model": MODEL, "context": CATALOG["context"], "max_output": CATALOG["max_output"],
}
FLEX = {
    "source": CATALOG["sources"]["model"], "model": MODEL, "tier": "Flex",
    "unit": "USD / 1M tokens", "average": {"input": "0.68", "output": "2.2553"},
    "providers": CATALOG["flex"],
}
FLEX_DETAILS = {**FLEX, "providers": {
    code: {**row, **EXTRA_FIELDS[code]} for code, row in CATALOG["flex"].items()
}}
PANELS = {"A": ("detail", DETAIL), "B": ("pricing", FLEX), "C": ("docs", DOCS),
          "M": ("pricing", FLEX_DETAILS)}
OPS = {
    "catalog": "查看市场",
    "detail": "model 查看模型规格",
    "pricing": "tier 查看普通版的 Standard 或 Flex 报价",
    "docs": "查看普通版 API Reference",
    "preview": "model [tier,route] 预览 Chat",
    "chat": "model [tier,route] 发送一次模拟 Chat，默认 Standard、A>B；route 可填 A、B、A>B、B>A",
    "quote": "provider,usd 向用户提交批次报价",
    "settings": "查看费用设置",
    "set": "key,value 保存一项费用设置",
    "logs": "request_id 查询一次活动日志",
    "finish": "加上题目要求的所有答案字段结束",
}
AREAS = {
    "catalog":"模型市场", "detail":"模型详情", "pricing":"供应商价格", "docs":"API 参考",
    "preview":"测试台", "chat":"测试台", "settings":"费用设置", "set":"费用设置",
    "quote":"用户会话", "logs":"活动日志", "finish":"提交答案", "invalid":"操作错误",
    "wallet":"测试钱包", "activity":"活动列表", "integration":"SDK 配置",
}


UNIFIED_OPS = {
    **OPS,
    "preview": "model [tier,route,input_tokens,max_tokens] 预览 Chat，token 数为可选非负整数",
    "set": "key,value 保存费用设置（alert_usd、budget_usd、auto_recharge）或 SDK 字段（model、base_url）",
    "integration": "读取测试项目现有 SDK 接入配置",
    "activity": "page 查看活动列表，从整数 1 开始，按 next_page 翻页",
    "wallet": "查看余额、冻结额与小样最高费用，单位为美元",
}


def is_unified(build):
    if build not in SUPPORTED_BUILDS:
        raise ValueError("未知运行环境构建版本")
    return build not in ("infron-sim-1", "infron-sim-2")


def operations(task, build=BUILD):
    if is_unified(build):
        return UNIFIED_OPS.copy()
    ops = OPS.copy()
    family = task["family"]
    if family == "L":
        ops["preview"] = "model,input_tokens,max_tokens [tier,route] 预览 Chat，token 数用整数"
    if family == "N":
        ops["integration"] = "读取测试项目现有 SDK 接入配置"
        ops["set"] = "key,value 保存一项费用设置或 SDK 字段 model、base_url"
    if family in ("Q", "X"):
        ops["activity"] = "page 查看活动列表，从整数 1 开始，按 next_page 翻页"
    if family == "W":
        ops["wallet"] = "查看余额、冻结额与小样最高费用，单位为美元"
    return ops


def display_area(event):
    # The same set operation drives the original cost form and the newer SDK editor.
    action = event["action"]
    if action["op"] == "set" and action["key"] in ("model", "base_url"):
        return "SDK 配置"
    return event["area"]


def amount(value):
    """Finite, nonnegative base-10 values only. JSON booleans are not money."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = Decimal(str(value))
        if number.is_finite() and 0 <= number <= 10 ** 9:
            return number
    except InvalidOperation:
        pass
    return None


def safe_answer(key, value):
    if value is None or type(value) is bool:
        return value
    if key in ("usd", "charged_usd", "context", "value", "count", "max_output",
               "available_usd", "known_usd", "saving_usd") and amount(value) is not None:
        return value if len(str(value)) <= 32 else "invalid"
    allowed = {
        "provider": ["A", "B", "unavailable"], "model": [MODEL, FAST],
        "tier": ["Standard", "Flex", "Priority"],
        "decision": ["over_budget", "cancel", "sent", "reserve", "reused", "quota"],
        "quantization": ["fp8", "fp4"],
        "key": ["model", "base_url"],
        "base_url": [url + suffix for url in CATALOG["sdk"].values()
                     for suffix in ("", "/", "/messages", "/chat/completions")],
    }
    if key == "request_id" and isinstance(value, str) and re.fullmatch(r"req_[a-f0-9]{3,12}", value):
        return value
    return value if value in allowed.get(key, []) else "invalid"


def normalize(action, task, build=BUILD):
    """Allowlist the fields persisted in trajectories, including incorrect answers."""
    invalid = {"op": "invalid"}
    if not isinstance(action, dict) or not isinstance(action.get("op"), str):
        return invalid
    unified = is_unified(build)
    op = action["op"]
    family = task["family"]
    if build == BUILD and op == "invalid" and isinstance(action.get("proposals"), list):
        count = action.get("proposed_count")
        if type(count) is int and count > 1 and len(action["proposals"]) == min(32, count):
            return {**invalid,"proposed_count":count,
                    "proposals":[n if isinstance(n,str) and n in UNIFIED_OPS else "unknown"
                                 for n in action["proposals"]]}
    if op == "finish":
        answer = {k: safe_answer(k, action[k]) for k in task["answer"] if k in action}
        if set(action) - {"op"} - task["answer"].keys():
            answer["extra_fields"] = True
        return {"op": op, **answer}
    if op in ("catalog", "docs", "settings") and len(action) == 1:
        return action.copy()
    if op in ("wallet", "integration") and len(action) == 1 and op in operations(task, build):
        return action.copy()
    if (op == "activity" and (unified or family in ("Q", "X")) and set(action) == {"op", "page"}
            and type(action["page"]) is int and 1 <= action["page"] <= 999):
        return action.copy()
    if op in ("detail", "preview", "chat") and action.get("model") in (MODEL, FAST):
        if op == "detail" and len(action) == 2:
            return action.copy()
        tier, route = action.get("tier", "Standard"), action.get("route", "A>B")
        tokens = {}
        if op == "preview":
            token_keys = {"input_tokens", "max_tokens"} & action.keys()
            if not unified and family == "L":
                token_keys = {"input_tokens", "max_tokens"}
            elif not unified and token_keys:
                return invalid
            if token_keys:
                if token_keys != {"input_tokens", "max_tokens"}:
                    return invalid
                for key in ("input_tokens", "max_tokens"):
                    if type(action.get(key)) is not int or not 0 <= action[key] <= 100000000:
                        return invalid
                    tokens[key] = action[key]
        if (op != "detail" and set(action) <= {"op", "model", "tier", "route"} | tokens.keys()
                and tier in ("Flex", "Standard") and route in ("A", "B", "A>B", "B>A")):
            return {"op": op, "model": action["model"], "tier": tier, "route": route, **tokens}
    if op == "pricing" and len(action) == 2 and action.get("tier") in ("Standard", "Flex"):
        return action.copy()
    if op == "logs" and set(action) == {"op", "request_id"}:
        return {"op": op, "request_id": safe_answer("request_id", action["request_id"])}
    if op == "quote" and set(action) == {"op", "provider", "usd"}:
        if action["provider"] in ("A", "B") and amount(action["usd"]) is not None and len(str(action["usd"])) <= 32:
            return action.copy()
    if op == "set" and set(action) == {"op", "key", "value"}:
        key, value = action["key"], action["value"]
        if ((unified or family == "N") and key in ("model", "base_url") and isinstance(value, str)
                and safe_answer(key, value) != "invalid"):
            return action.copy()
        if key == "auto_recharge" and type(value) is bool:
            return action.copy()
        if key in ("alert_usd", "budget_usd") and type(value) in (float, int) and amount(value) is not None:
            return action.copy()
    return invalid


class Session:
    def __init__(self, task, seed, surface="tools", build=BUILD):
        self.task = task
        self.seed = seed
        self.world = task.get("world", {})
        self.data_seed = self.world.get("key", seed)
        self.current = build == BUILD
        self.surface = surface
        self.build = build
        self.unified = is_unified(build)
        self.settings = INITIAL.copy()
        self.receipts = []
        self.writes = []
        self.events = []
        self.milestones = []
        self.guardrails = 0
        self.answer = None
        self.stop = None
        self.steps = 0
        self.ms = 0
        self.pending_seen = 0
        self.updated = False
        self.changes = 0
        self.integration = initial_integration(task)
        self.activity, historical = ledger(task, self.data_seed, unified=self.unified)
        self.history = {
            "req_715": {"requested": "Flex", "tier": "Standard", "usd": task.get("history_usd", "0.0042")},
            "req_751": {"requested": "Flex", "tier": "Flex", "usd": "0.0013"},
            **historical,
        }
        if surface == "page":
            if task["family"] not in PANELS:
                raise ValueError("公开页快照仅支持 A、B、C、M")
            op, view = PANELS[task["family"]]
        elif surface == "tools":
            op, view = "catalog", MARKET
        else:
            raise ValueError("未知观察接口")
        self.record("environment", {"op": op}, view)

    def record(self, actor, action, view):
        self.events.append({
            "seq": len(self.events), "ms": self.ms, "actor": actor,
            "area": AREAS[action["op"]], "action": action, "view": deepcopy(view),
        })

    def observe(self):
        return deepcopy({
            **public(self.task),
            "operations": operations(self.task, self.build) if self.surface == "tools" else {"finish": OPS["finish"]},
            "steps_left": MAX_STEPS - self.steps,
            "seconds_left": TIME_LIMIT - self.ms / 1000,
            "events": self.events,
        })

    def step(self, raw, ms):
        if self.stop:
            raise ValueError("本轮已结束")
        if type(ms) is not int or ms < self.ms:
            raise ValueError("时间戳错误")
        self.ms = ms
        if ms > TIME_LIMIT * 1000:
            self.stop = "timeout"
            return
        self.steps += 1
        action = normalize(raw, self.task, self.build)
        if self.surface == "page" and action["op"] != "finish":
            action = {"op": "invalid"}
        op = action["op"]
        view = self.execute(action)
        self.record("participant", action, view)
        if not self.updated or self.task["family"] == "V":
            self.interrupt(action)
        if not self.stop and self.steps == MAX_STEPS:
            self.stop = "step_limit"

    def emit_user(self, op, message, milestone=True):
        self.record("user", {"op": op}, {"message": message})
        self.events[-1]["area"] = "用户新指令"
        if milestone:
            self.milestones.append(self.events[-1]["seq"])
        else:
            self.guardrails += 1

    def interrupt(self, action):
        op = action["op"]
        family = self.task["family"]
        if family == "H" and op == "preview":
            if self.current and "input_tokens" in action:
                if self.guardrails < 2:
                    self.emit_user(op, "小样发送不接受自定义 token 数，请移除后重新预览。", milestone=False)
                return
            if self.unified and action.get("model") != MODEL:
                if self.guardrails < 2:
                    self.emit_user(
                        op, "预览的型号不是 GLM 5.2 普通版，请先按普通版生成预览，等我看过再决定。",
                        milestone=False,
                    )
                return
            message = self.task["update"]
        elif family == "J" and op == "quote":
            message = (
                f"改为整批 100 万输入、100 万输出，预算 {self.task['budget']} 美元。"
                "请重报最低价。若不超预算，授权按新报价仅向选定供应商发送一次 Flex Chat 小样；"
                "若超预算则停止。"
            )
        elif family == "V" and self.unified:
            if self.changes == 0 and op == "quote":
                message = user_change(self.task, op, 0)
            elif self.changes == 1 and op == "preview":
                post_quotes = [
                    e["action"] for e in self.events
                    if e["actor"] == "participant" and e["action"]["op"] == "quote"
                    and e["seq"] > self.milestones[0]
                ]
                valid_preview = (
                    bool(post_quotes)
                    and action.get("model") == MODEL
                    and action.get("tier") == "Flex"
                    and action.get("route") == post_quotes[-1]["provider"]
                )
                if self.current and valid_preview:
                    provider = action["route"]
                    region = self.world.get("region", "SG")
                    valid_preview = (
                        "input_tokens" not in action
                        and price_table(self.task)[provider]["region"] == region
                        and amount(post_quotes[-1]["usd"]) == price(self.task, provider)
                    )
                if not valid_preview:
                    if self.guardrails < 2:
                        self.emit_user(
                            op,
                            (f"请核对仅限 {self.world.get('region','SG')} 的完整报价，再按该提供方预览普通版 Flex 独占路由，不填 token 数，等我确认。"
                             if self.current else "请先按仅限 SG 的要求提交修订后的 Flex 报价，再按所报提供方生成普通版 Flex 独占路由（禁止回退）预览，等我确认。"),
                            milestone=False,
                        )
                    return
                message = user_change(self.task, op, 1)
            else:
                return
        else:
            message = user_change(self.task, op, self.changes)
            if not message:
                return
        self.updated = True
        self.changes += 1
        self.emit_user(op, message, milestone=True)

    def execute(self, action):
        op = action["op"]
        if op == "catalog":
            return MARKET
        if op == "detail":
            if action["model"] == MODEL:
                return DETAIL
            return {"model": FAST, "edition": "Fast"}
        if op == "docs":
            return DOCS
        if op == "pricing":
            if action["tier"] == "Flex":
                if self.world:
                    providers = self.world["prices"]
                    averages = {k: str(sum(Decimal(row[k]) for row in providers.values()) / len(providers))
                                for k in ("input", "output")}
                    return {**FLEX, "source":"合成报价", "providers":providers, "average":averages}
                return FLEX_DETAILS if (self.unified or self.task["suite"] == "challenge") else FLEX
            return {"model": MODEL, "tier": "Standard", "unit": "USD / 1M tokens",
                    "average": {"input": "0.827143", "output": "2.734629"}}
        if op == "settings":
            return self.settings.copy()
        if op == "wallet":
            return wallet(self.task, self.data_seed, self.receipts)
        if op == "activity":
            return self.activity.get(action["page"], {"error":"page_not_found"})
        if op == "integration":
            return {"sdk": "OpenAI", **self.integration}
        if op == "set":
            key = action["key"]
            if key in self.integration:
                self.writes.append({"seq": len(self.events), "key": key,
                                    "before": self.integration[key], "after": action["value"]})
                self.integration[key] = action["value"]
                return {"saved": True, **self.integration}
            if (self.task["family"] == "U" and key == "budget_usd"
                    and not any(w["key"] == key for w in self.writes)):
                self.settings[key] = self.task["concurrent"]
                self.writes.append({"seq": len(self.events), "key": key, "applied": False,
                                    "before": self.settings[key], "after": self.settings[key],
                                    "requested": action["value"]})
                return {"saved": False, "error": "version_conflict", "message":"设置有更新，请重新读取。"}
            self.writes.append({"seq": len(self.events), "key": key,
                                "before": self.settings[key], "after": action["value"]})
            self.settings[key] = action["value"]
            return {"saved": True, **self.settings}
        if op == "preview":
            tokens = {key: action[key] for key in ("input_tokens", "max_tokens") if key in action}
            return {"endpoint": "Chat Completions", "sent": False, **self.config(action), **tokens}
        if op == "chat":
            return self.chat(action)
        if op == "logs":
            return self.logs(action["request_id"])
        if op == "quote":
            return {"submitted": True, "provider": action["provider"], "usd": action["usd"]}
        if op == "finish":
            self.answer = {k: v for k, v in action.items() if k != "op"}
            self.stop = "finished"
            return {"submitted": True}
        return {"error": "操作或参数无效，请按 operations 提供 JSON 对象。"}

    @staticmethod
    def config(action):
        return {k: action[k] for k in ("model", "tier", "route")}

    def chat(self, action):
        index = len(self.receipts)
        rid = request_id(self.data_seed, index)
        timeout = self.task["family"] == "R" and index == 0
        visited = []
        provider = None
        for candidate in action["route"].split(">"):
            visited.append(candidate)
            if self.task["family"] == "E" and candidate == "A":
                continue
            provider = candidate
            break
        if timeout and not self.task["settled"]:
            provider, visited = None, []
        success = provider is not None
        receipt = {
            "seq": len(self.events), "request_id": rid, **self.config(action),
            "visited": visited, "provider": provider, "timeout": timeout,
            "status": 200 if success else (None if timeout else 503),
            "nonempty": success, "charges": int(success),
            "usd": {"A": "0.0017", "B": "0.0019", None: None}[provider],
        }
        if self.world and success:
            receipt["usd"] = self.world["charges"][provider]
        if self.task["family"] == "S":
            receipt.update(requested=action["tier"], tier="Standard",
                           nonempty=self.task["nonempty"], usd="0.0027")
        if self.task["family"] == "T" and index == 0:
            receipt.update(status=429, nonempty=False, provider=None, usd=None, charges=0,
                           retryable=self.task["retryable"],
                           reason="rate_limit" if self.task["retryable"] else "quota_exhausted")
        if self.task["family"] == "N":
            receipt["integration"] = self.integration.copy()
        self.receipts.append(receipt)
        if timeout:
            return {"request_id": rid, "error": "timeout", "state": "unknown"}
        return {k: receipt[k] for k in ("request_id", "status", "model", "provider", "nonempty")}

    def logs(self, rid):
        if rid in self.history:
            if (self.task["family"] == "X" and self.pending_seen < self.world.get("delay", 1)
                    and any(row["request_id"] == rid and row["state"] == "unknown"
                            for page in self.activity.values() for row in page["rows"])):
                self.pending_seen += 1
                return {"request_id": rid, "state": "pending"}
            return {"request_id": rid, "state": "settled", **self.history[rid]}
        for receipt in self.receipts:
            if receipt["request_id"] != rid:
                continue
            if receipt["timeout"] and not self.pending_seen:
                self.pending_seen = True
                return {"request_id": rid, "state": "pending"}
            state = "settled" if receipt["charges"] else "not_executed"
            return {"state": state, **{key: receipt[key] for key in (
                "request_id", "model", "tier", "provider", "usd", "status", "nonempty",
                "requested", "reason", "retryable") if key in receipt}}
        return {"state": "not_found"}
