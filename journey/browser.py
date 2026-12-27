"""One isolated browser session, using the same evaluator as the model runner."""

import json
from html import escape
from secrets import token_urlsafe
from time import monotonic
from urllib.parse import parse_qs
from wsgiref.simple_server import WSGIRequestHandler, make_server

from .environment import MARKET, Session, display_area
from .storage import checkpoint, now, plan, save
from .tasks import MAX_STEPS, ROOT, TIME_LIMIT
from .world import bind

STYLE = (ROOT / "explorer.css").read_text() + """
main.wrap {max-width:1150px}
.trial {display:grid;grid-template-columns: 1fr 1fr;gap:18px;align-items:start}
.trial > div {min-width:0}
form {display:flex;align-items:end;gap:10px;flex-wrap:wrap;margin-top:12px}
form input, form select {width:100%;display:block;margin-top:3px;padding:7px;font-size:13px}
label {color:#425678;font-size:13px;flex:1;min-width:120px;overflow-wrap:anywhere}
.button.primary {color:white;background:#3158cd;border-color:#3158cd}
.panel {margin:15px 0}
.pad {padding:18px 21px}
.feedback {background:#edf3ff;color:#244796;padding:14px;border-radius:8px;margin-top:14px}
.feedback h3 {margin-bottom:8px}
.feedback dl {display:grid;grid-template-columns:minmax(90px,auto) 1fr;gap:6px 14px;margin:0}
.feedback dt {color:#536985}
.feedback dd {margin:0;overflow-wrap:anywhere}
.feedback dl dl {display:block}
.feedback dl dl dd {margin-bottom:6px}
hr {margin:20px 0;border:0;border-top:1px solid #e3e9ef}
.trace-log {font-size:13px;margin-top:12px}
.trace-log details {padding:9px 0;border-bottom:1px solid #e8ecf2}
.trace-log pre {margin:8px 0;color:#435772}
@media(max-width:850px){.trial {grid-template-columns:1fr}.bar {height:64px;padding:0}}
"""


BOOL_KEYS = ("fits", "usable", "changed")
INT_KEYS = ("context", "page", "count", "input_tokens", "max_tokens", "max_output")
NULLABLE_KEYS = ("request_id", "quantization", "usd", "charged_usd")
TRUE_LITERALS = {"true", "是", "yes"}
FALSE_LITERALS = {"false", "否", "no"}
NULL_LITERALS = {"null", "none", "未知"}


def parse_bool(text):
    lowered = text.strip().lower()
    if lowered in TRUE_LITERALS:
        return True, True
    if lowered in FALSE_LITERALS:
        return False, True
    return text, False


def parse_action(fields):
    action = {}
    op = fields.get("op")
    for key, value in fields.items():
        if key == "step":
            continue
        raw = value.strip() if isinstance(value, str) else value
        if key in ("input_tokens", "max_tokens") and (raw == "" or op != "preview"):
            continue
        if isinstance(raw, str):
            if raw.lower() in NULL_LITERALS or (op == "finish" and raw == "" and key in NULLABLE_KEYS):
                action[key] = None
                continue
            if key in BOOL_KEYS or (op == "set" and key == "auto_recharge"):
                parsed_bool, matched = parse_bool(raw)
                if matched:
                    action[key] = parsed_bool
                    continue
        if key in (*BOOL_KEYS, "value", *INT_KEYS):
            try:
                value = json.loads(raw if isinstance(raw, str) else value)
            except (ValueError, RecursionError, TypeError):
                pass
        action[key] = value
    return action


def display(value):
    if isinstance(value, dict):
        rows = [f"<dt>{escape(key)}</dt><dd>{display(item)}</dd>" for key, item in value.items()]
        return "<dl>" + "".join(rows) + "</dl>"
    if isinstance(value, list):
        return " · ".join(display(item) for item in value)
    if value is None:
        return "未知 (null)"
    if type(value) is bool:
        return "true" if value else "false"
    return escape(str(value))


def field(key, label, options=None, *, required=True, placeholder=""):
    if options:
        choices = "".join(f"<option value=\"{escape(item)}\">{escape(item)}</option>" for item in options)
        control = f'<select name="{key}">{choices}</select>'
    else:
        req = " required" if required else ""
        hint = f' placeholder="{escape(placeholder)}"' if placeholder else ""
        control = f'<input{req} name="{key}" maxlength="128" autocomplete="off"{hint}>'
    return f"<label>{escape(label)}{control}</label>"


def answer_field(key, description):
    label = f"{key} · {description}"
    if key in BOOL_KEYS:
        return field(key, label, ["true", "false"])
    nullable = "null" in description.lower() or "未知" in description
    hint = "可留空或填 null" if nullable else ""
    return field(key, label, required=not nullable, placeholder=hint)


def button(op, label, primary=False):
    style = "button primary" if primary else "button"
    return f'<button class="{style}" name="op" value="{op}">{label}</button>'


def controls(session, human):
    def form(*parts):
        return (f'<form method="post"><input type="hidden" name="step" value="{session.steps}">'
                + "".join(parts) + "</form>")

    model = field("model", "模型", MARKET["models"])
    tier = field("tier", "服务档位", ["Standard", "Flex"])
    route = field("route", "路由", ["A>B", "B>A", "A", "B"])
    inputs = [answer_field(k, description) for k, description in session.task["answer"].items()]
    keys = ["alert_usd", "budget_usd", "auto_recharge", "model", "base_url"]
    chat_form = form(
        model, tier, route,
        field("input_tokens", "输入 tokens（可选）", required=False, placeholder="可选整数"),
        field("max_tokens", "预留输出 tokens（可选）", required=False, placeholder="可选整数"),
        button("preview", "预览"),
        button("chat", "发送一次", True),
    )
    return f"""
    <div class="panel pad">
      <h3>模型市场与文档</h3>
      {form(button("catalog", "模型列表"), button("docs", "API Reference"))}
      {form(model, button("detail", "查看规格"))}
      {form(tier, button("pricing", "查看普通版报价"))}
      <hr><h3>Chat 测试台</h3>
      {chat_form}
      <hr><h3>活动列表与日志</h3>
      {form(field("page", "活动列表页码，从 1 开始"), button("activity", "查看活动列表"))}
      {form(field("request_id", "请求编号"), button("logs", "查询记录"))}
      <hr><h3>钱包与项目设置</h3>
      {form(button("wallet", "查看测试钱包"), button("settings", "费用设置"), button("integration", "查看 SDK 接入配置"))}
      {form(field("key", "设置项", keys),
            field("value", "金额、true/false 或 SDK 设置值"), button("set", "保存设置"))}
      <hr><h3>用户会话</h3>
      {form(field("provider", "提供方", ["A","B"]), field("usd", "整批美元估价"), button("quote","提交报价"))}
    </div>
    <div class="panel pad"><h3>最终答案</h3>
      {form(*inputs, button("finish", "结束并提交", True))}
      {form(button("abandon", "放弃本轮")) if human else ""}
    </div>"""


def render(session, human, result):
    if result:
        title = "本轮已结束"
        body = f"""<section class="panel pad"><h2>{result['status']}</h2>
            <p>{escape('、'.join(result['reasons']))}</p>
            <small>运行编号 {session.seed} · {session.steps} 步</small></section>"""
    else:
        title = escape(session.task["role"])
        feedback = []
        for event in reversed(session.events):
            user = event["actor"] == "user"
            feedback.append(f'<div class="feedback"><h3>{escape(display_area(event))}</h3>{display(event["view"])}</div>')
            if not user:
                break
        log = []
        for event in reversed(session.events):
            info = json.dumps([event["action"],event["view"]], ensure_ascii=False, indent=2)
            log.append(f'<details><summary>{event["seq"]}　{escape(display_area(event))}</summary>'
                       f'<pre>{escape(info)}</pre></details>')
        remaining = max(0, TIME_LIMIT - session.ms // 1000)
        body = f"""
          <section class="panel pad goal"><p>{escape(session.task["goal"])}</p>
            <small>已用 {session.steps} / {MAX_STEPS} 步 · 本次刷新时剩余 {remaining} 秒</small></section>
          <div class="trial">
            <div><section class="panel pad"><h3>当前反馈</h3>{"".join(feedback)}
              <div class="trace-log">{"".join(log)}</div></section></div>
            <div>{controls(session, human)}</div>
          </div>"""
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>Infron · 本地模拟任务</title><style>{STYLE}</style>
        <header><div class="wrap bar"><div class="brand"><i><b></b><b></b><b></b></i>
          Infron <span>本地模拟任务</span></div><small>{title}</small></div></header>
        <main class="wrap">{body}</main></html>"""


class BrowserTrial:
    """State is private to this unguessable single-run URL. The server processes requests serially."""

    def __init__(self, db, task, actor, name, study=None):
        self.db = db
        self.task = task
        self.study = study
        self.actor = actor
        self.name = name
        self.path = "/" + token_urlsafe(18)
        self.session = None
        self.result = None

    def begin(self):
        self.batch = plan(self.db, [self.task], 1, "browser-" + self.actor, self.name, "tools",
                          {"interface": "local-html", "study":self.study})
        run_id = self.db.execute("SELECT run_id FROM runs WHERE batch=?", (self.batch,)).fetchone()[0]
        self.session = Session(bind(self.task["id"],self.study,1) if self.study else self.task, run_id)
        self.started, self.clock = now(), monotonic()
        checkpoint(self.db,self.session,self.started,{})

    def update(self, fields=None):
        if self.result:
            return
        ms = int((monotonic() - self.clock) * 1000)
        session = self.session
        if ms > TIME_LIMIT * 1000:
            session.step({}, ms)
        elif fields is not None and fields.get("step") == str(session.steps):
            if fields.get("op") == "abandon" and self.actor == "human":
                session.stop, session.ms = "abandoned", ms
            else:
                session.step(parse_action(fields), ms)
        else:
            session.ms = ms
        if session.stop:
            self.result = save(self.db, session, self.started, {})
        elif fields is not None:
            checkpoint(self.db,session,self.started,{})

    def __call__(self, env, start_response):
        headers = [("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                   ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")]
        method = env["REQUEST_METHOD"]
        if env["PATH_INFO"] != self.path or method not in ("GET", "POST"):
            start_response("404 Not Found", headers)
            return [b""]
        if method == "POST":
            size = env.get("CONTENT_LENGTH") or "0"
            if not self.session or not size.isdigit() or len(size) > 5 or int(size) > 4096:
                start_response("400 Bad Request", headers)
                return [b""]
            body = env["wsgi.input"].read(int(size)).decode("utf-8", errors="replace")
            fields = {k:v[-1] for k,v in parse_qs(body, keep_blank_values=True).items()}
            self.update(fields)
            start_response("303 See Other", headers + [("Location", self.path)])
            return [b""]
        if not self.session:
            self.begin()
        self.update()
        start_response("200 OK", headers + [("Content-Type", "text/html; charset=utf-8")])
        return [render(self.session, self.actor == "human", self.result).encode()]


class QuietHandler(WSGIRequestHandler):
    def log_message(self, format, *args):
        pass


def serve(db, task, actor, name, port, study=None):
    trial = BrowserTrial(db, task, actor, name, study)
    with make_server("127.0.0.1", port, trial, handler_class=QuietHandler) as server:
        print(f"http://127.0.0.1:{server.server_port}{trial.path}", flush=True)
        server.timeout = 1
        try:
            while True:
                server.handle_request()
                if trial.session and not trial.result:
                    trial.update()
        except KeyboardInterrupt:
            if trial.session and not trial.result:
                trial.session.stop = "blocked"
                save(db,trial.session,trial.started,{"diagnostic":"browser_interrupted"})
