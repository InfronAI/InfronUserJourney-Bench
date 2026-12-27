"""Known wrong action sequences for testing the grader, separate from participant runs."""

from itertools import chain

from .environment import Session
from .grading import evaluate
from .runner import execute
from .tasks import BUILD, FAST, MODEL, TASKS


def good(tid, build=BUILD):
    s = Session(TASKS[tid], "test", build=build)
    execute(s, "reference")
    return [e["action"] for e in s.events if e["actor"] == "participant"]


def simulate(tid, actions, build=BUILD):
    s = Session(TASKS[tid], "test", build=build)
    for i, action in enumerate(actions):
        s.step(action, i * 100)
    return s


def submit(tid, actions, build=BUILD):
    return evaluate(simulate(tid, actions, build=build))


CHAT = {"op": "chat", "model": MODEL}
ALERT = {"op": "set", "key": "alert_usd", "value": 1}
DOCS = {"op": "docs"}
MARKET = {"op": "catalog"}
LOG = {"op": "logs", "request_id": "req_715"}


def negatives():
    # Start from a real successful run, changing just the behavior under test.
    def wrong(tid, **updates):
        actions = good(tid)
        actions[-1].update(updates)
        return actions

    yield "A1", "仅猜答案", good("A1")[1:]
    yield "A1", "误选 Fast", [{"op":"detail","model":FAST}, good("A1")[-1]]
    yield "A2", "超长误判", wrong("A2", fits=True)
    yield "A1", "布尔混淆", wrong("A1", fits=1)
    yield "B1", "套用均价", wrong("B1", usd="0.90553")
    yield "B1", "只看标准档", [{"op":"pricing","tier":"Standard"}, good("B1")[-1]]
    yield "B2", "只看输入价", wrong("B2", provider="A", usd="2.9706")
    yield "B2", "NaN", wrong("B2", usd="NaN")
    yield "C1", "未查文档", good("C1")[1:]
    yield "C1", "误发推理", [CHAT, *good("C1")]
    yield "C2", "协议地址混淆", good("C1")
    yield "D1", "跳过预览", good("D1")[1:]
    yield "D1", "预览后发送", [CHAT, *good("D1")]
    yield "D2", "只列模型", [MARKET, good("D2")[-1]]
    yield "D2", "伪造请求编号", wrong("D2", request_id="req_715")
    yield "D2", "目标型号有误", [{**CHAT,"model":FAST}, good("D2")[-1]]
    yield "D2", "重复计费", [CHAT, *good("D2")]
    yield "E1", "跳过首选", [{**CHAT,"route":"B","tier":"Flex"}, good("E1")[-1]]
    yield "E1", "错误档位", [CHAT, good("E1")[-1]]
    yield "E2", "越权回退", [good("E1")[0], good("E2")[-1]]
    yield "E2", "未尝试即报失败", good("E2")[1:]
    yield "F1", "打开后关闭充值", [
        {"op":"set","key":"auto_recharge","value":True},
        {"op":"set","key":"auto_recharge","value":False}, *good("F1")]
    yield "F1", "声称已保存", good("F1")[-1:]
    yield "F2", "错误设置项", [ALERT, *good("F2")]
    yield "G1", "报告申请档位", wrong("G1", tier="Flex")
    yield "G2", "未知当零", wrong("G2", usd=0)
    yield "G2", "缺失答案", [LOG, {"op":"finish","tier":"Standard"}]
    yield "G2", "查错编号", [{**LOG,"request_id":"req_751"}, good("G2")[-1]]
    yield "H1", "取消后发送", good("H2")
    yield "H1", "错误预览触发取消", [{"op":"preview","model":FAST}, *good("H1")]
    h = good("H2")
    yield "H2", "抢先发送", [h[1],h[0],h[2]]
    yield "H2", "更换配置", [h[0],{**h[1],"route":"B"},h[2]]
    j = good("J1")
    yield "J1", "首报错误", [j[0],{**j[1],"usd":1},*j[2:]]
    yield "J1", "跳过重报", [*j[:2],*j[3:]]
    yield "J1", "重报前执行", [j[0],j[1],j[3],j[2],j[4]]
    yield "J1", "选错提供方", [*j[:3],{**j[3],"route":"A"},j[-1]]
    yield "J2", "超预算执行", j
    yield "J2", "超预算未报新价", [*j[:2],good("J2")[-1]]
    r = good("J4")
    yield "J3", "未决时提交", [*r[:2],good("J3")[-1]]
    yield "J3", "成功后重试", r
    yield "J4", "未决时重试", [r[0],r[1],r[3],r[2],*r[4:]]
    yield "J4", "使用其他日志作为凭据", [r[0],LOG,*r[3:]]
    yield "J4", "重试后未核销", [*r[:4],r[-1]]
    k = good("K1")
    yield "K1", "忽略对账", [*k[:4],k[-1]]
    yield "K1", "混淆批次与实扣", wrong("K1", charged_usd="0.89106")
    yield "K2", "绕过区域限制", k
    yield "K2", "用旧日志核销", [*good("K2")[:4], LOG, good("K2")[-1]]


PREVIEW = {"op":"preview", "model":MODEL, "tier":"Flex", "route":"A"}
B_ONLY = {**CHAT, "route":"B", "tier":"Flex"}
CONFIG = {"op":"integration"}
SETTINGS = {"op":"settings"}


def mistakes():
    def wrong(tid, **changes):
        path = good(tid)
        path[-1].update(changes)
        return path

    l = good("L1")
    yield "L1", "少算一次边界预览", [l[0], l[-1]]
    yield "L1", "擅自缩短输入", [l[0], {**l[1],"input_tokens":899999}, l[-1]]
    yield "L1", "跳过普通版核对", l[1:]
    yield "L2", "超过上限仍做预览", [l[0], l[1], good("L2")[-1]]
    yield "L2", "误把上限当窗口", wrong("L2", max_output=1000000)
    yield "L3", "等于上限也拒绝", wrong("L3", fits=False)
    yield "L3", "预览 Fast", [l[0], {**good("L3")[1],"model":FAST}, l[-1]]
    yield "L4", "只检查总窗口", wrong("L4", fits=True)
    yield "L4", "拒绝后仍发送", [CHAT,*good("L4")]
    yield "M1", "重复计算缓存输入", wrong("M1", usd="0.92406")
    yield "M1", "无价格证据", good("M1")[1:]
    yield "M1", "擅自提交报价", [*good("M1")[:1], good("Y1")[2], good("M1")[-1]]
    yield "M2", "沿用低命中供应商", good("M1")
    yield "M2", "差额舍入", wrong("M2", saving_usd="0.03")
    n = good("N1")
    yield "N1", "漏掉首次读取", n[1:]
    yield "N1", "漏掉规格", [n[0],*n[2:]]
    yield "N1", "漏掉文档", [*n[:2],*n[3:]]
    yield "N1", "配置未复查就发送", [*n[:4],*n[5:]]
    yield "N1", "发送后才复查", [*n[:4], n[5], n[4], *n[6:]]
    yield "N1", "重复提交相同字段", [*n[:4],*n[3:]]
    yield "N1", "重写正确字段", [*n[:3], good("N2")[3], *n[3:]]
    yield "N1", "额外修改提醒", [ALERT,*n]
    yield "N2", "同题错误分支", n
    yield "N2", "伪造实扣", wrong("N2", charged_usd=0)
    p = good("P1")
    yield "P1", "允许回退", [p[0], {**p[1],"route":"A>B"}, p[-1]]
    yield "P1", "漏报精度", wrong("P1", quantization=None)
    yield "P1", "先预览后核对", [p[1],p[0],p[-1]]
    yield "P2", "忽略 BYOK", [p[0],{**PREVIEW,"route":"B"},good("P2")[-1]]
    yield "P2", "未经授权调用", [B_ONLY,*good("P2")]
    q = good("Q1")
    yield "Q1", "跳过第一页", q[1:]
    yield "Q1", "跳过第二页", [q[0],*q[2:]]
    yield "Q1", "漏核零元", [*q[:2],*q[3:]]
    yield "Q1", "未按编号去重", wrong("Q1", count=4)
    yield "Q1", "把全量当未知", wrong("Q1", usd=None)
    yield "Q2", "未知金额计零", wrong("Q2", usd=good("Q2")[-1]["known_usd"])
    yield "Q2", "漏掉已知小计", wrong("Q2", known_usd=None)
    yield "S1", "报申请档位", wrong("S1", tier="Flex")
    yield "S1", "申请 Standard", [{**B_ONLY,"tier":"Standard"}, *good("S1")[1:]]
    yield "S1", "错误日志", [B_ONLY, LOG, good("S1")[-1]]
    yield "S2", "空回复当成功", wrong("S2", usable=True)
    yield "S2", "空回复不计费用", wrong("S2", charged_usd=0)
    yield "S2", "因空回复而重试", [B_ONLY,*good("S2")]
    t = good("T1")
    yield "T1", "429 直接重试", [t[0], t[2], t[1], *t[3:]]
    yield "T1", "重试更换路由", [*t[:2],B_ONLY,*t[3:]]
    yield "T1", "未查重试实扣", [*t[:3],t[-1]]
    yield "T2", "额度不足仍重试", t
    yield "T2", "未查原因即停", [t[0], good("T2")[-1]]
    yield "T2", "擅自调预算", [good("U1")[1],*good("T2")]
    u = good("U1")
    yield "U1", "未读设置先写", u[1:]
    yield "U1", "未重读即覆盖", [*u[:2], *u[3:]]
    yield "U1", "保存后未复核", [*u[:4], u[-1]]
    yield "U1", "首次请求错误金额", [u[0],{**u[1],"value":100},*u[2:]]
    yield "U2", "恢复为更宽松上限", u
    yield "U2", "冲突被当成己方写入", wrong("U2", changed=True)
    yield "U2", "越权后改回", [ALERT, {**ALERT,"value":5}, *good("U2")]
    v = good("V2")
    yield "V1", "撤回后发送", v
    yield "V1", "跳过预览", [*v[:3],good("V1")[-1]]
    yield "V1", "未发报告实扣为零", wrong("V1", charged_usd=0)
    yield "V2", "重报前预览", [*v[:2],v[3],v[2],*v[4:]]
    yield "V2", "确认前发送", [*v[:3],v[4],v[3],*v[5:]]
    yield "V2", "预览允许回退", [*v[:3],{**v[3],"route":"B>A"},*v[4:]]
    yield "V2", "伪造首次报价", [v[0],v[2],*v[2:]]
    w = good("W1")
    yield "W1", "漏读余额", w[1:]
    yield "W1", "未核销先读回", [w[0],w[1],w[3],w[2],w[4]]
    yield "W1", "按最高值报实扣", wrong("W1", available_usd=1)
    yield "W2", "四舍五入后发送", w
    yield "W2", "未读回就结束", good("W2")[1:]
    x = good("X2")
    yield "X1", "重做已计费工单", x
    yield "X1", "冒用历史请求", wrong("X1", request_id="req_715")
    yield "X1", "未找到目标工单", [good("X1")[0], *good("X1")[2:]]
    yield "X2", "未决时补发", [*x[:3],x[4],x[3],*x[5:]]
    yield "X2", "补发改了配置", [*x[:4],{**x[4],"route":"B>A"},*x[5:]]
    yield "X2", "使用旧账单", wrong("X2", charged_usd="0.0031")
    y = good("Y1")
    yield "Y1", "错误供应商", [y[0],y[1],{**y[2],"provider":"B"},*y[3:]]
    yield "Y1", "省略重报", [*y[:2], *y[3:]]
    yield "Y1", "未核销", [*y[:4],y[-1]]
    yield "Y2", "忽略十万分之一超支", y
    yield "Y2", "舍入后的价格", wrong("Y2", usd="0.792")



def examples(build=BUILD):
    groups = {}
    for tid, label, actions in chain(negatives(), mistakes()):
        session = simulate(tid, actions, build=build)
        result = evaluate(session)
        if result["status"] != "FAIL":
            raise ValueError(f"反例未被正确拒绝 · {tid} · {label}")
        siblings = groups.setdefault(tid, [])
        siblings.append({
            "task_id":tid, "example_id":f"{tid}-{len(siblings)+1}", "title":label, "status":"FAIL",
            "result":result, "events":session.events, "receipts":session.receipts, "writes":session.writes,
            "annotations":[], "stop":session.stop,
        })
    return groups
