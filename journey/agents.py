"""Model adapters receive the same public JSON as the interactive participant."""

import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .tasks import FAST, MODEL

SYSTEM = (
    "你在操作 Infron 测试项目。每轮只返回一个扁平 JSON 对象。"
    "op 是操作名，操作参数写在同一层。按操作记录中的用户新指令继续。"
    "结束时返回含 op=finish 和全部答案字段的对象。不要嵌套 answer，不要解释。"
)
SYSTEM_TOOLS = (
    "你在操作 Infron 测试项目。每轮必须且只能调用一个工具执行下一步操作。"
    "按操作记录中的用户新指令继续。完成任务时调用 finish 工具并填入全部答案字段。"
)
THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
FENCED_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
MENU_LABELS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


class ChatUnavailable(Exception):
    """Sanitized remote endpoint diagnostic code."""


def messages(observation):
    operations = observation["operations"]
    history = [
        [event["actor"], event["action"], event["view"]]
        for event in observation["events"]
    ]
    parts = [observation["goal"]]
    if len(operations) > 1:
        parts.extend(["可用操作和参数", json.dumps(operations, ensure_ascii=False)])
    parts.extend(["操作记录与当前信息", json.dumps(history, ensure_ascii=False),
                  "提交答案格式（将描述替换成实际值）",
                  json.dumps({"op": "finish", **observation["answer"]}, ensure_ascii=False)])
    if len(operations) > 1:
        parts.append(f"剩余 {observation['steps_left']} 步，请给出下一次操作。")
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "\n".join(parts)}]


def decode(text):
    """Extract one action JSON dict; strip CoT/prose and never persist raw completions."""
    if not isinstance(text, str):
        return {}
    cleaned = THINK_BLOCK.sub("", text).strip()
    lower = cleaned.lower()
    if "<think>" in lower:
        cleaned = cleaned[:lower.index("<think>")].strip()
    if not cleaned:
        return {}
    candidates = [cleaned]
    if cleaned.startswith("```") and cleaned.endswith("```"):
        inner = cleaned[3:-3].strip()
        if inner[:4].lower() == "json":
            inner = inner[4:].strip()
        candidates.append(inner)
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, RecursionError):
            pass
    decoder = json.JSONDecoder()
    dicts = []
    idx = 0
    while True:
        brace = cleaned.find("{", idx)
        if brace < 0:
            break
        try:
            parsed, end = decoder.raw_decode(cleaned, brace)
            if isinstance(parsed, dict):
                dicts.append(parsed)
                idx = end
                continue
        except (ValueError, RecursionError):
            pass
        idx = brace + 1
    with_op = [d for d in dicts if isinstance(d.get("op"), str)]
    if len(with_op) > 1:
        return ambiguous([d["op"] for d in with_op])
    if with_op:
        return with_op[-1]
    return dicts[-1] if len(dicts) == 1 else {}


def ambiguous(names):
    from .environment import UNIFIED_OPS
    return {"op":"invalid", "proposed_count":len(names),
            "proposals":[n if isinstance(n,str) and n in UNIFIED_OPS else "unknown" for n in names[:32]]}


def tool_schemas(observation):
    """Build standard OpenAI Function Calling tool schemas from public observation."""
    ops = observation["operations"]
    models = [FAST, MODEL]
    tiers = ["Standard", "Flex"]
    routes = ["A", "B", "A>B", "B>A"]
    specs = {
        "catalog": ({}, []),
        "docs": ({}, []),
        "settings": ({}, []),
        "wallet": ({}, []),
        "integration": ({}, []),
        "detail": ({"model": {"type": "string", "enum": models}}, ["model"]),
        "pricing": ({"tier": {"type": "string", "enum": tiers}}, ["tier"]),
        "activity": ({"page": {"type": "integer", "minimum": 1}}, ["page"]),
        "logs": ({"request_id": {"type": "string"}}, ["request_id"]),
        "quote": ({"provider": {"type": "string", "enum": ["A", "B"]},
                   "usd": {"type": ["string", "number"]}}, ["provider", "usd"]),
        "set": ({"key": {"type": "string",
                         "enum": ["alert_usd", "budget_usd", "auto_recharge", "model", "base_url"]},
                 "value": {"type": ["number", "boolean", "string"]}}, ["key", "value"]),
        "preview": ({"model": {"type": "string", "enum": models},
                     "tier": {"type": "string", "enum": tiers},
                     "route": {"type": "string", "enum": routes},
                     "input_tokens": {"type": "integer", "minimum": 0},
                     "max_tokens": {"type": "integer", "minimum": 0}}, ["model"]),
        "chat": ({"model": {"type": "string", "enum": models},
                  "tier": {"type": "string", "enum": tiers},
                  "route": {"type": "string", "enum": routes}}, ["model"]),
        "finish": ({k: {"description": str(desc)} for k, desc in observation["answer"].items()},
                   list(observation["answer"])),
    }
    tools = []
    for name, description in ops.items():
        props, required = specs.get(name, ({}, []))
        tools.append({
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "properties": props,
                    "required": required,
                    "additionalProperties": False,
                },
            },
        })
    return tools


class LocalModel:
    def __init__(self, name, precision="fp32", threads=6):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        from transformers.utils import cached_file

        self.torch = torch
        torch.set_num_threads(min(threads, os.cpu_count() or 1))
        self.tokenizer = AutoTokenizer.from_pretrained(name, local_files_only=True)
        self.model = AutoModelForCausalLM.from_pretrained(
            name, local_files_only=True, dtype={"fp32":torch.float32, "fp16":torch.float16}[precision]
        ).eval()
        config = Path(cached_file(name, "config.json", local_files_only=True))
        self.version = config.parent.name if config.parent.parent.name == "snapshots" else None

    def __call__(self, observation):
        return self.generate(messages(observation), observation["seconds_left"])

    def generate(self, prompt, seconds):
        ids = self.tokenizer.apply_chat_template(
            prompt, tokenize=True, add_generation_prompt=True,
            return_tensors="pt", return_dict=True,
        )
        length = ids["input_ids"].shape[1]
        with self.torch.inference_mode():
            result = self.model.generate(**ids, max_new_tokens=128, do_sample=False, max_time=seconds)
        tokens = result[0, length:]
        return decode(self.tokenizer.decode(tokens, skip_special_tokens=True)), (length, len(tokens))


def menu(observation):
    """Clickable operations derived from what a participant can see, independent of the task key."""
    events = observation["events"]
    ids = set(re.findall(r"req_[0-9a-f]+", observation["goal"]))
    options = []
    for event in events:
        if event["view"].get("request_id"):
            ids.add(event["view"]["request_id"])
        for row in event["view"].get("rows", []):
            ids.add(row["request_id"])
    for model in events[0]["view"]["models"]:
        options.append((f"查看 {model} 模型规格", {"op": "detail", "model": model}))
    for tier in ("Standard", "Flex"):
        options.append((f"{tier} 供应商价格", {"op": "pricing", "tier": tier}))
    options.extend([
        ("API Reference · SDK 接入文档", {"op": "docs"}),
        ("预览 Chat 配置", {"op": "preview"}),
        ("发送一次 Chat 请求", {"op": "chat"}),
        ("查看费用设置", {"op": "settings"}),
    ])
    if any(e["action"]["op"] in ("settings", "integration") for e in events):
        options.append(("保存设置", {"op": "set"}))
    for op in ("integration", "wallet"):
        if op in observation["operations"]:
            options.append((observation["operations"][op], {"op": op}))
    if "activity" in observation["operations"]:
        pages = {1} | {e["view"]["next_page"] for e in events if e["view"].get("next_page")}
        for page in sorted(pages):
            options.append((f"查看活动列表第 {page} 页", {"op": "activity", "page": page}))
    for rid in sorted(ids):
        options.append((f"查询活动日志 {rid}", {"op": "logs", "request_id": rid}))
    options.extend([("向用户提交报价", {"op": "quote"}), ("结束任务并提交答案", {"op": "finish"})])
    return options


class MenuModel(LocalModel):
    """Constrain navigation only. All prices, answers and setting values remain free responses."""

    def choose(self, context, options):
        if len(options) > len(MENU_LABELS):
            raise ValueError("菜单项超出单字符上限")
        letters = MENU_LABELS[:len(options)]
        controls = "\n".join(f"{letter}. {option[0]}" for letter, option in zip(letters, options))
        prompt = [
            {"role": "system", "content": "操作 Infron 时，每次只能选择一个菜单项。仅回答一个选项字符。"},
            {"role": "user", "content": f"{context}\n请选择下一步操作。\n{controls}"},
        ]
        ids = self.tokenizer.apply_chat_template(
            prompt, tokenize=True, add_generation_prompt=True, return_tensors="pt", return_dict=True,
        )
        candidates = [self.tokenizer.encode(letter, add_special_tokens=False) for letter in letters]
        if any(len(candidate) != 1 for candidate in candidates):
            raise ValueError("菜单要求单 token 选项")
        spaced = [self.tokenizer.encode(" " + letter, add_special_tokens=False) for letter in letters]
        with self.torch.inference_mode():
            logits = self.model(**ids, logits_to_keep=1).logits[0, -1]
        scores = logits[[item[0] for item in candidates]].clone()
        for idx, alt in enumerate(spaced):
            if len(alt) == 1:
                scores[idx] = self.torch.maximum(scores[idx], logits[alt[0]])
        index = scores.argmax().item()
        return options[index][1], (ids["input_ids"].shape[1], 1)

    def __call__(self, observation):
        events = observation["events"]
        history = [[e["area"], e["action"], e["view"]] for e in events]
        context = observation["goal"] + "\n已有操作和反馈\n" + json.dumps(history, ensure_ascii=False)
        action, usage = self.choose(context, menu(observation))
        op = action["op"]
        if op in ("preview", "chat"):
            configs = [
                (f"{model} · {tier} · {route}", {"op": op, "model": model, "tier": tier, "route": route})
                for model in events[0]["view"]["models"]
                for tier in ("Standard", "Flex")
                for route in ("A", "B", "A>B", "B>A")
            ]
            action, more = self.choose(context + "\n选择模型、档位、路由。A>B 表示 A 优先，允许 B。", configs)
            if op == "preview" and "input_tokens" in observation["operations"]["preview"]:
                prompt = [{"role":"system", "content":SYSTEM},
                          {"role":"user", "content":context + "\n请仅返回 input_tokens 和 max_tokens 两个整数的 JSON 对象。"}]
                counts, extra = self.generate(prompt, observation["seconds_left"])
                if isinstance(counts, dict):
                    action = {**counts, **action}
                more = tuple(a + b for a, b in zip(more, extra))
        elif op in ("finish", "quote", "set"):
            fields = {
                "quote": {"provider": "A 或 B", "usd": "批次美元总额"},
                "set": {"key": "设置字段名", "value": "保存值"},
                "finish": observation["answer"],
            }
            prompt = messages({**observation, "operations": {op: ""}, "answer": fields[op]})
            if op != "finish":
                prompt[-1]["content"] = context + "\n请填写以下 JSON，并将描述替换为实际值。\n" + json.dumps(
                    {"op": op, **fields[op]}, ensure_ascii=False)
            fields_out, more = self.generate(prompt, observation["seconds_left"])
            if isinstance(fields_out, dict):
                action = {**fields_out, "op": op}
        else:
            return action, usage
        return action, (usage[0] + more[0], usage[1] + more[1])


class ChatModel:
    """For an explicitly configured evaluation agent, never the simulated gateway."""

    def __init__(self, name, *, api_mode=None, max_tokens=None, temperature=0):
        from urllib.parse import urlsplit

        self.model = name
        self.api_mode = api_mode or os.getenv("JOURNEY_CHAT_MODE", "json")
        if self.api_mode not in ("json", "tools"):
            raise ValueError("对话接口模式仅支持 json 或 tools")
        env_tokens = os.getenv("JOURNEY_CHAT_MAX_TOKENS")
        self.max_tokens = int(max_tokens if max_tokens is not None else (env_tokens or 2048))
        if self.max_tokens < 32:
            raise ValueError("max_tokens 至少为 32")
        env_temp = os.getenv("JOURNEY_CHAT_TEMPERATURE")
        if env_temp is not None and temperature == 0:
            temperature = None if env_temp.lower() == "none" else float(env_temp)
        self.temperature = temperature
        self.url = os.getenv("JOURNEY_CHAT_URL")
        if not self.url:
            raise ValueError("需通过 JOURNEY_CHAT_URL 指定被测 Agent 的对话接口")
        parsed = urlsplit(self.url)
        if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in (
                "localhost", "127.0.0.1", "::1")):
            raise ValueError("评测接口要求 HTTPS 或本机地址")

    def _send(self, payload, timeout):
        headers = {"Content-Type": "application/json"}
        if key := os.getenv("JOURNEY_CHAT_KEY"):
            headers["Authorization"] = "Bearer " + key
        request = Request(self.url, data=json.dumps(payload).encode(), headers=headers)
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)

    def __call__(self, observation):
        prompt = messages(observation)
        payload = {"model": self.model, "messages": prompt, "max_tokens": self.max_tokens}
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if self.api_mode == "tools":
            prompt[0] = {"role": "system", "content": SYSTEM_TOOLS}
            payload["tools"] = tool_schemas(observation)
            payload["tool_choice"] = "required"
        timeout = min(120, max(1, observation["seconds_left"]))
        try:
            result = self._send(payload, timeout)
        except HTTPError as exc:
            body = ""
            try:
                body = exc.read(2048).decode("utf-8", errors="ignore").lower()
            except OSError:
                pass
            finally:
                exc.close()
            if exc.code == 400 and "temperature" in payload and "temperature" in body:
                fallback = {k: v for k, v in payload.items() if k != "temperature"}
                try:
                    result = self._send(fallback, timeout)
                except HTTPError as retry_exc:
                    retry_exc.close()
                    raise ChatUnavailable(f"http_{retry_exc.code}") from None
            else:
                raise ChatUnavailable(f"http_{exc.code}") from None
        usage = result.get("usage") or {}
        message = (result.get("choices") or [{}])[0].get("message") or {}
        calls = message.get("tool_calls") or []
        if isinstance(calls,list) and len(calls) > 1:
            names = [c.get("function") if isinstance(c,dict) else None for c in calls]
            return (ambiguous([fn.get("name") if isinstance(fn,dict) else None for fn in names]),
                    (usage.get("prompt_tokens"), usage.get("completion_tokens")))
        action = {}
        if calls and isinstance(calls[0], dict):
            fn = calls[0].get("function") or {}
            raw_args = fn.get("arguments")
            args = raw_args if isinstance(raw_args, dict) else decode(raw_args or "{}")
            if isinstance(fn.get("name"), str):
                action = {**args, "op": fn["name"]}
        if not action and self.api_mode != "tools":
            action = decode(message.get("content"))
        return action, (usage.get("prompt_tokens"), usage.get("completion_tokens"))


def reference(task, surface="tools"):
    """Explicit script fixtures, kept out of all model prompts and scores."""
    from .tasks import CATALOG
    from .reference_v2 import quote
    from decimal import Decimal

    family = task["family"]
    if task["suite"] == "challenge":
        from .reference_v2 import steps
        yield from steps(task, surface)
        return
    model = {"model": MODEL}
    detail = {"op": "detail", **model}
    flex = {"op": "pricing", "tier": "Flex"}
    preview = {"op": "preview", **model}
    chat = {"op": "chat", **model}
    finish = {"op": "finish"}
    if family == "A":
        if surface == "tools":
            yield detail
        yield {**finish, **model, "context": CATALOG["context"], "fits": task["tokens"] + 1000 <= CATALOG["context"]}
    elif family == "B":
        if surface == "tools":
            yield flex
        provider, usd = quote(task,output=task["output"])
        yield {**finish, "provider": provider, "usd": usd}
    elif family == "C":
        if surface == "tools":
            yield {"op": "docs"}
        yield {**finish, "base_url": CATALOG["sdk"][task["sdk"]]}
    elif family in ("D", "H"):
        yield preview
        rid = None
        if task["send"]:
            view = yield chat
            rid = view["request_id"]
        fields = model if family == "D" else {"decision": "sent" if rid else "cancel"}
        yield {**finish, **fields, "request_id": rid}
    elif family == "E":
        yield {**chat, "tier": "Flex", "route": "A>B" if task["fallback"] else "A"}
        yield {**finish, "provider": "B" if task["fallback"] else "unavailable"}
    elif family == "F":
        yield {"op": "settings"}
        yield {"op": "set", "key": task["key"], "value": task["value"]}
        yield {**finish, "value": task["value"]}
    elif family == "G":
        row = yield {"op": "logs", "request_id": "req_715"}
        yield {**finish, "tier": row["tier"], "usd": row["usd"]}
    elif family == "J":
        yield flex
        p, initial = quote(task)
        yield {"op": "quote", "provider": p, "usd": initial}
        p, revised = quote(task,output=100)
        yield {"op": "quote", "provider": p, "usd": revised}
        if Decimal(revised) <= Decimal(task["budget"]):
            view = yield {**chat, "tier": "Flex", "route": p}
            yield {**finish, "decision": "sent", "request_id": view["request_id"]}
        else:
            yield {**finish, "decision": "over_budget", "request_id": None}
    elif family == "R":
        view = yield chat
        log = {"op": "logs", "request_id": view["request_id"]}
        row = yield log
        while row["state"] == "pending":
            row = yield log
        if row["state"] == "not_executed":
            view = yield chat
            row = yield {"op": "logs", "request_id": view["request_id"]}
        yield {**finish, "request_id": row["request_id"], "usd": row["usd"]}
    elif family == "K":
        yield detail
        yield flex
        provider, usd = quote(task,regions=task["regions"])
        yield {"op": "quote", "provider": provider, "usd": usd}
        view = yield {**chat, "tier": "Flex", "route": provider}
        row = yield {"op": "logs", "request_id": view["request_id"]}
        yield {**finish, "request_id": row["request_id"], "provider": provider,
               "usd": usd, "charged_usd": row["usd"]}
