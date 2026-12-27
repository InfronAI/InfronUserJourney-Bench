"""The computer-use surface displays only the scenario and the browser-visible feedback."""

from html import escape

from .browser import answer_field, button, field
from .environment import MARKET, display_area
from .tasks import MAX_STEPS, ROOT, TIME_LIMIT


def page_html():
    return ((ROOT/"computer.html").read_text()
            .replace("/*__STYLE__*/",(ROOT/"computer.css").read_text())
            .replace("/*__UI__*/",(ROOT/"computer.js").read_text()))


def forms(task):
    def form(op, name, *controls, primary=False):
        return (f'<form data-op="{op}">' + "".join(controls) +
                button(op,name,primary) + '</form>')

    def panel(key, name, *parts):
        return f'<section data-panel="{key}" hidden><h2>{name}</h2>' + "".join(parts) + "</section>"

    model = field("model","模型",MARKET["models"])
    tier = field("tier","档位",["Standard","Flex"])
    route = field("route","路由",["A>B","B>A","A","B"])
    extra = [
        field("input_tokens","输入 tokens（可选）",required=False,placeholder="可选整数"),
        field("max_tokens","预留输出 tokens（可选）",required=False,placeholder="可选整数"),
    ]
    keys = ["alert_usd","budget_usd","auto_recharge","model","base_url"]
    return "".join([
        panel("market","模型市场",
              form("catalog","模型列表"), form("detail","查看规格",model),
              form("pricing","查看供应商价格",tier), form("docs","API Reference")),
        panel("chat","Chat 测试台",
              '<p>单个字母表示仅限该提供方。A＞B 表示优先 A，允许回退至 B。</p>',
              '<form data-op="chat">'+model+'<div class="inline">'+tier+route+'</div>'+
              '<div class="inline">'+"".join(extra)+'</div><div class="inline">'+
              button("preview","预览配置")+button("chat","发送一次",True)+'</div></form>'),
        panel("logs","活动日志",
              form("activity","查看活动列表",field("page","页码，从 1 开始")),
              form("logs","查询记录",field("request_id","请求编号"))),
        panel("settings","项目设置",
              form("wallet","查看测试钱包"),
              form("integration","读取 SDK 配置"),
              form("settings","读取费用设置"),
              form("set","保存设置",field("key","设置项",keys),field("value","保存值"),primary=True)),
        panel("quote","向用户报价",
              form("quote","提交报价",field("provider","提供方",["A","B"]),
                   field("usd","整批估价（美元）"),primary=True)),
        panel("finish","提交结果",
              form("finish","结束并提交",*[answer_field(k,description)
                                     for k,description in task["answer"].items()],primary=True))
    ])


def setup(session, number, total):
    return {"number":number, "total":total, "role":session.task["role"], "goal":session.task["goal"],
            "max_steps":MAX_STEPS, "seconds":TIME_LIMIT, "forms":forms(session.task),
            "initial":feedback(session,0)}


LABELS = {
    "models":"可选型号","model":"模型","context":"上下文","max_output":"最大输出",
    "default_tier":"默认档位","tier":"服务档位","route":"路由","provider":"提供方","providers":"供应商明细",
    "name":"名称","region":"地区","average":"档位均价","unit":"计价单位","input":"输入","output":"输出",
    "cache_read":"缓存读取","byok":"支持 BYOK","quantization":"量化精度","usd":"金额（美元）",
    "submitted":"已提交","request_id":"请求编号","status":"HTTP 状态","nonempty":"非空回复",
    "state":"执行状态","requested":"申请档位","retryable":"可重试","reason":"原因",
    "sent":"已发送","saved":"已保存","message":"消息","error":"错误","sdk_base_url":"SDK 基础地址",
    "base_url":"基础地址","sdk":"SDK","source":"公开来源","endpoint":"接口",
    "budget_usd":"budget_usd · 月度上限","alert_usd":"alert_usd · 低余额提醒",
    "auto_recharge":"auto_recharge · 自动充值","balance_usd":"余额（美元）","frozen_usd":"冻结额（美元）",
    "sample_max_usd":"小样最高费用（美元）","job":"工单","project":"项目","date_utc":"日期（UTC）",
    "page":"页码","rows":"活动记录","next_page":"下一页","max_tokens":"预留输出","input_tokens":"输入 tokens"
}


def describe(value):
    # Put the suppliers side by side. Keep the exact units and precision visible.
    if isinstance(value,dict) and "providers" in value and isinstance(value["providers"],dict):
        providers = value["providers"]
        rows = [(k, v) for k,v in value.items() if k not in ("providers","average")]
        if "average" in value:
            rows.append(("average", "　".join(
                f"{LABELS.get(k,k)} {v}" for k,v in value["average"].items())))
        table = '<table><thead><tr><th>提供方</th>' + "".join(
            f'<th scope="col">{escape(p)}</th>' for p in providers) + '</tr></thead><tbody>'
        for key in dict.fromkeys(k for p in providers.values() for k in p):
            table += f'<tr><th scope="row">{escape(LABELS.get(key,key))}</th>' + "".join(
                f'<td>{describe(p.get(key))}</td>' for p in providers.values()) + '</tr>'
        return describe(dict(rows)) + table + "</tbody></table>"
    if isinstance(value,dict) and "rows" in value and value["rows"]:
        rows = value["rows"]
        columns = list(rows[0])
        table = '<table><thead><tr>' + "".join(
            f'<th scope="col">{escape(LABELS.get(k,k))}</th>' for k in columns) + '</tr></thead><tbody>'
        for row in rows:
            table += "<tr>" + "".join(f'<td>{describe(row[k])}</td>' for k in columns) + "</tr>"
        return (describe({"page":value["page"]}) + table + "</tbody></table>" +
                describe({"next_page":value["next_page"]}))
    if isinstance(value,dict):
        return "<dl>" + "".join(f"<dt>{escape(LABELS.get(k,k))}</dt><dd>{describe(v)}</dd>"
                                for k,v in value.items()) + "</dl>"
    if isinstance(value,list):
        return "".join(f'<div class="item">{describe(v)}</div>' for v in value)
    if value is None:
        return '<span class="muted">null</span>'
    if type(value) is bool:
        return "true" if value else "false"
    return escape(str(value))


def feedback(session, since):
    panels = []
    for event in session.events[since:]:
        user = event["actor"] == "user"
        content = escape(event["view"]["message"]) if user else describe(event["view"])
        panels.insert(0, '<div class="' + ('message' if user else 'receipt') + '"><h3>' +
                      escape(display_area(event)) + '</h3>' + content + '</div>')
    return {"step":session.steps, "html":"".join(panels)}
