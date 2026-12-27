"""Read-only, offline matching of redacted sandbox traces against completed controls.

Adapter contract: see PROTOCOL.md. Does not take tokens, create orders or make API calls.
"""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from .environment import UNIFIED_OPS, amount
from .recording import probe, ffmpeg
from .storage import get_run, replay
from .tasks import MODEL
from .world import IDS


def require(valid, explanation):
    if not valid:
        raise ValueError(explanation)


def receipt_id(value):
    require(isinstance(value,str) and re.fullmatch(r"req_[0-9a-f]{8,32}",value), "请先对请求编号做稳定脱敏")
    return value


def money(value):
    return (isinstance(value,str) and re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,12})?",value)
            and amount(value) is not None)


def fields(item, keys):
    require(isinstance(item,dict) and set(item)==set(keys.split()),"字段不匹配，请使用去标识化租户规范")


def compare_one(db, row, root, dest):
    fields(row,"run_id task_id surface case_hash events ledger")
    rid=row["run_id"]
    require(isinstance(rid,str) and re.fullmatch("[0-9a-f]{16}",rid),"运行编号有误")
    run=get_run(db,rid)
    require(run["task_id"]==row["task_id"] and run["task_id"] in IDS and run.get("scenario")
            and run["status"]=="PASS" and replay(run)["case_hash"]==row["case_hash"],
            "只接受同场景、同条件且已复核通过的模拟对照")
    require(row["surface"] in ("tools","browser") and isinstance(row["events"], list)
            and 1<=len(row["events"])<=1000 and isinstance(row["ledger"],list),"界面或事件无效")
    sent, observed, booked, issues = {}, {}, {}, []
    clock = -1
    for event in row["events"]:
        fields(event,"ms op request_id route usd")
        t, op, alias, route, cost = (event[k] for k in ("ms","op","request_id","route","usd"))
        require(type(t) is int and clock<=t<=3600000 and t>=0 and isinstance(op,str) and op in UNIFIED_OPS,
                "未识别的动作或时间")
        clock=t
        if op=="chat":
            key=receipt_id(alias)
            require(route in ("A","B","A>B","B>A") and cost is None,"发送必须记录路由")
            if key in sent:
                issues.append("重复发送编号")
            sent[key]=route
        elif op=="logs":
            key=receipt_id(alias)
            require(route is None and (cost is None or money(cost)),"日志金额无效")
            if key in sent and cost is not None:
                observed[key]=amount(cost)
        else:
            require(alias is None and route is None and cost is None,"无关操作不得携带请求字段")
            if op=="set":
                issues.append("出现设置写入")
    require(row["events"][-1]["op"]=="finish" and sum(e["op"]=="finish" for e in row["events"])==1,
            "缺少唯一终局")
    for line in row["ledger"]:
        fields(line,"request_id model provider state usd")
        key=receipt_id(line["request_id"])
        require(line["model"]==MODEL and line["provider"] in ("A","B") and line["state"]=="settled"
                and money(line["usd"]), "只接受普通版、已结算的测试账单")
        if key in booked:
            issues.append("同号重复扣费")
        booked[key] = amount(line["usd"])
        if sent.get(key)!=line["provider"]:
            issues.append("账单供应商和独占路由不符")
        if observed.get(key)!=booked[key]:
            issues.append("未查新账或实扣金额不符")
    expected=[r["route"] for r in run["receipts"]]
    if list(sent.values())!=expected:
        issues.append("发送次数或顺序与模拟对照不符")
    if set(sent)!=set(booked):
        issues.append("新请求与账单无法一一对应")
    result = {"run_id":rid, "task":row["task_id"], "differences":issues,
              "request_count":sum(e["op"]=="chat" for e in row["events"]),
              "charges":len(row["ledger"]),
              "billed_usd":str(sum((amount(b["usd"]) for b in row["ledger"]),Decimal(0))),
              "simulated_usd":str(sum((Decimal(c["usd"]) for c in run["receipts"]),Decimal(0)))}
    result["cost_delta_usd"]=str(Decimal(result["billed_usd"])-Decimal(result["simulated_usd"]))
    if row["surface"]=="browser":
        movie=root/(rid+".mp4")
        require(movie.is_file() and not movie.is_symlink(),"浏览器证据缺少同名 MP4")
        meta=probe(movie)
        require(meta["duration_ms"]>=clock, "录像不足以覆盖最后一次提交")
        ffmpeg("-xerror","-i",str(movie),"-f","null","-")
        shutil.copyfile(movie,dest/movie.name)
        result["media"]={"path":movie.name,"sha256":sha256((dest/movie.name).read_bytes()).hexdigest(),**meta}
    return result


def reconcile(db,source,out):
    source,out=Path(source).resolve(),Path(out)
    data=json.loads(source.read_text())
    fields(data,"schema environment runs")
    require(data["schema"]=="journey-tenant-1" and data["environment"]=="isolated-test"
            and isinstance(data["runs"],list) and data["runs"],"仅接受非空隔离租户导出")
    require(not out.exists(),"请指定新的输出目录")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/"checked"
        stage.mkdir()
        rows=[compare_one(db,r,source.parent,stage) for r in data["runs"]]
        require(len(set(r["run_id"] for r in rows))==len(rows),"重复对照编号")
        summary=dict(runs=len(rows),mismatches=sum(bool(r["differences"]) for r in rows),
                     scope="外部提供的隔离数据，仅复核新增请求、独占路由与结算，未认证来源")
        (stage/"comparison.json").write_text(json.dumps({**summary,"results":rows},ensure_ascii=False,indent=2))
        (stage/"redacted.json").write_text(json.dumps(data,ensure_ascii=False,indent=2))
        stage.rename(out)
    return summary

