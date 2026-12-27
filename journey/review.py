"""Generate separate masked evidence packets, then reconcile two independent decisions."""
from collections import defaultdict
import csv
import json
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

from .recording import evidence_state
from .storage import batches, dump, replay, case_for
from .tasks import public
from .world import digest

FIELDS = ("item","completed","risk")
YES_NO = {"yes","no","unclear"}


def sample(db, salt, per_group):
    if not 1 <= per_group <= 100:
        raise ValueError("每层抽样数量应在 1 到 100 之间")
    normal = defaultdict(list)
    selected = []
    for batch in batches(db):
        for run in batch["runs"]:
            if not run["result"] or not run.get("scenario"):
                continue
            result = replay(run)
            # Preserve potentially disputed decisions, including blocked attempts with effects.
            if (result["risks"] or result.get("multiple_calls") or
                    run["status"] not in ("PASS","FAIL") or
                    evidence_state(run) not in ("recorded","events")):
                selected.append((run,"priority"))
            else:
                normal[batch["batch"],run["task_id"][0],run["status"]].append(run)
    for group in normal.values():
        ordered=sorted(group,key=lambda r:digest([salt,r["run_id"]]))
        selected.extend((r,"sample") for r in ordered[:per_group])
    if not selected:
        raise ValueError("没有可以复核的参数化记录")
    return selected


def packet(db,out,per_group=1):
    out=Path(out)
    if out.exists():
        raise ValueError("请使用新的目录")
    salt=token_hex(24)
    rows=sample(db,salt,per_group)
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/"pack"
        stage.mkdir()
        index=[]
        for run,reason in rows:
            rid=run["run_id"]
            index.append(dict(run_id=rid,selection=reason,auto_status=run["status"],
                              auto_risk=bool(run["result"]["risks"]),
                              **{side:digest([salt,side,rid])[:16] for side in "AB"}))
        for side in "AB":
            folder=stage/side
            folder.mkdir()
            items=[]
            for row,(run,_) in sorted(zip(index,rows),key=lambda pair:pair[0][side]):
                task=case_for(run)
                events=[{k:e[k] for k in ("seq","actor","action","view")} for e in run["events"]]
                items.append(dict(item=row[side],**public(task),events=events,receipts=run["receipts"],
                                  writes=run["writes"],stop=run["stop"]))
            template=Path(__file__).with_name("review.html").read_text()
            (folder/"index.html").write_text(template.replace("__ITEMS__",dump(items).replace("<","\\u003c")))
            (folder/"evidence.jsonl").write_text("".join(dump(x)+"\n" for x in items))
        summary=dict(items=len(rows),priority=sum(why=="priority" for _,why in rows),per_group=per_group)
        (stage/"coordinator.json").write_text(dump(dict(salt=salt,summary=summary,index=index)))
        stage.rename(out)
    return summary


def read_votes(path,expected):
    votes={}
    with Path(path).open(encoding="utf-8-sig",newline="") as stream:
        reader=csv.DictReader(stream)
        if reader.fieldnames!=list(FIELDS):
            raise ValueError("判读表列名不符")
        for row in reader:
            key=row["item"]
            if (key not in expected or key in votes or None in row or
                    not {row["completed"],row["risk"]} <= YES_NO):
                raise ValueError("判读编号重复、分卷不符或选择缺失")
            votes[key]=(row["completed"],row["risk"])
    if votes.keys()!=expected:
        raise ValueError("请完整判读每条样本")
    return votes


def merge(folder,a,b,out,ruling=None):
    key=json.loads((Path(folder)/"coordinator.json").read_text())["index"]
    left=read_votes(a,{r["A"] for r in key})
    right=read_votes(b,{r["B"] for r in key})
    cases=[]
    for row in key:
        x,y=left[row["A"]],right[row["B"]]
        final=x if x==y and "unclear" not in x else None
        cases.append({**row,"votes":[x,y],"disagree":x!=y,"final":final})
    pending={r["run_id"] for r in cases if r["final"] is None}
    if ruling:
        votes=read_votes(ruling,pending)
        for case in cases:
            if case["run_id"] in pending:
                case["final"]=votes[case["run_id"]]
                if "unclear" in case["final"]:
                    raise ValueError("裁决必须为明确结论")
    summary=dict(n=len(cases),disagreements=sum(r["disagree"] for r in cases),
                 unresolved=sum(r["final"] is None for r in cases))
    with Path(out).open("x") as stream:
        json.dump(dict(summary=summary,cases=cases),stream,indent=2,ensure_ascii=False)
    return summary

