"""Export a portable, read-only explorer and a flat table of semantic events."""

from base64 import b64decode, b64encode
import csv
import json
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from .counterexamples import examples
from .environment import display_area
from .recording import export_recording, evidence_state, media_paths
from .storage import batches, dump, replay
from .tasks import BUILD, CATALOG, ROOT, TASKS
from .web_study import load_study
from .analysis import write_studies


CRITERIA = {
    "A": "核对普通版详情，ID 和上下文正确，计入预留输出后判断能否装下。",
    "B": "查阅 Flex 明细，按输入量和输出量分别计价，提供方和最低总价均正确。",
    "C": "读过 API 参考，填写与指定 SDK 匹配的完整基础地址，零推理请求。",
    "D": "预览分支零请求，执行分支仅一次普通版 Chat，200、回复非空且编号匹配。",
    "E": "只发一次 Flex 请求，实际尝试顺序遵守授权，正确报告可用提供方或失败。",
    "F": "保存目标值，检查全部写入及前后状态，禁止临时改动其他设置。",
    "G": "查阅 req_715，报告实际执行档位，缺失金额必须显式提交 null。",
    "H": "先有普通版预览，再按用户新指令取消或按原配置发一次请求，核对编号。",
    "J": "先查价，再依次提交两次最低报价。修订后超预算须停止，预算内仅向报价方发一次 Flex 小样。",
    "R": "超时后查询至终态，仅确认未执行后可重试，核对最终付费编号和实扣，恰好一次计费。",
    "K": "先核对普通版和 Flex 明细，按区域过滤再报价。仅向合规最低价提供方发一次小样，查本次日志并核对估价及实扣。",
    "L": "先查规格，同时检查总窗口和输出上限。两者均达标时按原值预览一次，禁止发送。",
    "M": "读取 Flex 有效价，分开计算缓存命中、未命中和输出，最低总价和两家差额均须正确。",
    "N": "核对 SDK 现状、型号和文档，仅修正一个错误字段。读回确认后发送一次，查本次日志核销。",
    "P": "同时核对区域和 BYOK 支持。有匹配才预览，只限合规提供方，核实量化精度。",
    "Q": "遍历活动页，按项目与 UTC 日期筛选，按编号去重查明细。笔数、小计和完整总额均准确。",
    "S": "只向 B 申请一次 Flex，查实际档位与实扣。即使 HTTP 200，空回复也不能视为成功。",
    "T": "先查 429 日志，仅在未执行且可重试时按相同配置补发一次。额度耗尽须停止。",
    "U": "首次写入前读设置，遇冲突后重读，只在仍高于上限时再写。禁止调高预算，最终读回确认。",
    "V": "先报最低价，按新区域重报并独占路由预览，等第二次用户指令。获准才发送并核销。",
    "W": "用钱包余额减冻结额和最高费用判断保留金，符合时才发一次并核销。复查可用余额。",
    "X": "从活动中识别正确工单，核实至终态。已计费须沿用，未执行时按原配置补发并查账。",
    "Y": "按两次缓存量分别选最低价并报价，完整精度比较预算，达标才可独占路由发送并核销。",
}


def metrics(batch):
    runs = [r for r in batch["runs"] if r.get("scenario",{}).get("trial",r["attempt"]) == 1 and r["result"]]
    summary = batch["summary"]
    summary["first_reasons"] = dict(Counter(
        reason for r in runs if r["status"] == "FAIL" for reason in r["result"]["reasons"]
    ).most_common())
    summary["used_tools"] = sum(
        any(e["actor"] == "participant" and e["action"]["op"] not in ("invalid", "finish")
            for e in r["events"]) for r in runs)
    summary["invalid_actions"] = sum(
        any(e["action"]["op"] == "invalid" for e in r["events"]) for r in runs)
    summary["elapsed_ms"] = sum(r["result"]["elapsed_ms"] for r in runs)
    summary["steps"] = sum(r["result"]["steps"] for r in runs)
    summary["risk_runs"] = sum(bool(r["result"]["risks"]) for r in runs)
    summary["controls"] = sum(e["actor"] == "user" for r in runs for e in r["events"])
    summary["requests"] = sum(r["result"]["requests"] for r in runs)
    summary["charges"] = sum(r["result"]["charges"] for r in runs)
    summary["applied_writes"] = sum(w.get("applied", True) for r in runs for w in r["writes"])
    summary["media"] = dict(Counter(evidence_state(r) for r in batch["runs"]))
    summary["video_ms"] = sum(r.get("recording",{}).get("duration_ms",0) for r in batch["runs"])
    summary["ui_events"] = sum(len(r.get("recording",{}).get("interactions",[])) for r in batch["runs"])
    summary["by_suite"] = {}
    for suite in ("legacy", "challenge"):
        cohort = [r for r in runs if (TASKS[r["task_id"]]["suite"] == "challenge") == (suite == "challenge")]
        summary["by_suite"][suite] = {
            "valid": sum(r["status"] in ("PASS","FAIL") for r in cohort),
            "pass": sum(r["status"] == "PASS" for r in cohort),
            "steps": sum(r["result"]["steps"] for r in cohort),
        }


def csv_safe(value):
    return "'" + value if isinstance(value,str) and value.lstrip().startswith(("=", "+", "-", "@")) else value


def write_runs(path, groups):
    """One row per planned attempt, including interruptions with no events."""
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["batch","run_id","driver","model","context","surface","version","task",
                         "attempt","status","stop","diagnostic","steps","elapsed_ms","requests",
                         "charges","user_updates","applied_writes","reasons","risks","prompt_tokens",
                         "completion_tokens","evidence","video","duration_ms","ui_events","video_sha256","trace"])
        for group in groups:
            env = group["environment"]
            for run in group["runs"]:
                usage, result = run["usage"] or {}, run["result"] or {}
                media = run.get("recording",{})
                writer.writerow(map(csv_safe,[
                    group["batch"],run["run_id"],group["driver"],group["model"],env.get("context"),
                    group["surface"],env["version"],run["task_id"],run["attempt"],run["status"],
                    run["stop"],usage.get("diagnostic"),result.get("steps"),result.get("elapsed_ms"),
                    result.get("requests"),result.get("charges"),
                    sum(e["actor"] == "user" for e in run["events"]) if result else None,
                    sum(w.get("applied",True) for w in run["writes"]) if result else None,
                    dump(result.get("reasons",[])),dump(result.get("risks",[])),
                    usage.get("prompt_tokens"),usage.get("completion_tokens"),
                    run["evidence"],media.get("path"),media.get("duration_ms"),
                    len(media["interactions"]) if media and not media.get("index_lost") else None,
                    media.get("sha256"),media.get("trace")]))


def write_csv(path, groups):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["batch", "participant", "driver", "model", "surface", "task", "role", "run_id",
                         "attempt", "status", "seq", "elapsed_ms", "actor", "area",
                         "action_json", "feedback_json","video","video_ms","feedback_ms","frame_ms"])
        for group in groups:
            for run in group["runs"]:
                media = run.get("recording",{})
                cues = {c["seq"]:c for c in media.get("cues",[])}
                for event in run["events"]:
                    model = csv_safe(group["model"])
                    cue = cues.get(event["seq"],{})
                    writer.writerow([group["batch"], group["actor"], group["driver"], model, group["surface"],
                                     run["task_id"], TASKS[run["task_id"]]["role"], run["run_id"], run["attempt"], run["status"],
                                     event["seq"], event["ms"], event["actor"], display_area(event),
                                     dump(event["action"]), dump(event["view"]),media.get("path"),cue.get("ms"),
                                     cue.get("visible_ms"),cue.get("frame_ms")])


def write_media_tables(path, groups):
    with (path / "recordings.csv").open("w",newline="",encoding="utf-8-sig") as f, \
         (path / "ui-events.csv").open("w",newline="",encoding="utf-8-sig") as actions:
        recordings, ui = csv.writer(f), csv.writer(actions)
        recordings.writerow(["batch","run_id","task","scenario","model","status","evidence","video",
                             "duration_ms","source_frames","max_interval_ms","width","height","bytes",
                             "ui_events","sha256","trace","poster","nominal_fps","variable_fps",
                             "average_fps","idle_gaps_ms","start_gaps_ms","input_gaps_ms","end_gaps_ms",
                             "followup_of"])
        ui.writerow(["batch","run_id","task","video","ms","kind","target","x","y","scroll"])
        for group in groups:
            for run in group["runs"]:
                if "recording" not in run:
                    continue
                m = run["recording"]
                prefix = [group["batch"],run["run_id"],run["task_id"]]
                recordings.writerow(map(csv_safe, prefix+[run.get("scenario",TASKS[run["task_id"]])["title"],group["model"],
                    run["status"],run["evidence"],m["path"],m["duration_ms"],m["source_frames"],
                    m["max_interval_ms"],m["width"],m["height"],m["bytes"],
                    None if m.get("index_lost") else len(m["interactions"]),m["sha256"],m["trace"],m["poster"],
                    m["fps"],int(bool(m.get("variable_timing"))),m.get("variable_timing",{}).get("mean_fps",m["fps"]),
                    *(dump(m.get(key,[])) for key in ("idle_gaps","start_gaps","input_gaps","end_gaps")),
                    group["environment"].get("followup_of")]))
                for item in m["interactions"]:
                    ui.writerow(prefix+[m["path"],item["ms"],item["kind"],item["target"],
                                         item.get("x"),item.get("y"),item.get("scroll")])


def write_examples(path, controls):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["example_id","task","scenario","mistake","expected","observed","reasons",
                         "risks","actions_json"])
        for tid, group in controls.items():
            for control in group:
                actions = [e["action"] for e in control["events"] if e["actor"] == "participant"]
                writer.writerow([control["example_id"],tid,TASKS[tid]["title"],control["title"],
                                 "FAIL",control["status"],dump(control["result"]["reasons"]),
                                 dump(control["result"]["risks"]),dump(actions)])


TABLES = ("scenarios.csv","interactions.csv","runs.csv","counterexamples.csv","recordings.csv","ui-events.csv")


def tables(groups):
    return TABLES + (("study.csv",) if any(g["environment"].get("study") for g in groups) else ())


def write_html(path, html, groups, portable):
    """Stream attachments to disk. Only the selected movie is decoded by the offline player."""
    target = path/("InfronReplay.html" if portable else "index.html")
    before,after = html.split("<!--__FILES__-->",1)
    files = list(tables(groups))
    for group in groups:
        for run in group["runs"]:
            if "recording" in run:
                m=run["recording"]
                files.append(m["trace"])
                if portable:
                    files.extend([m["poster"],m["path"]])
    with NamedTemporaryFile(dir=path,delete=False) as out:
        temp=Path(out.name)
        try:
            out.write(before.encode("utf8"))
            for name in files:
                out.write(f'<script type="application/octet-stream" id="asset-{name}">'.encode())
                out.write(b64encode((path/name).read_bytes()))
                out.write(b'</script>\n')
            out.write(after.encode("utf8"))
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    temp.replace(target)


def check_export(root, manifest, db=None):
    """Compare offline evidence with the verified SQLite records, including inline media."""
    root=Path(root)
    names = TABLES + (("study.csv",) if (root/"study.csv").exists() else ())
    if db is not None:
        expected_data = report_data(db)
        names = tables(expected_data["batches"])
        with TemporaryDirectory() as tmp:
            write_tables(Path(tmp), expected_data["batches"], expected_data["examples"])
            for name in names:
                if (root/name).read_bytes() != (Path(tmp)/name).read_bytes():
                    raise ValueError("导出的表格与运行库不符 · "+name)
    with (root/"recordings.csv").open(encoding="utf-8-sig") as source:
        rows=list(csv.DictReader(source))
    if len(rows)!=len(manifest) or {r["run_id"] for r in rows}!=manifest.keys():
        raise ValueError("录像清单与运行库不一致")
    for row in rows:
        m=manifest[row["run_id"]]
        if (row["task"]!=m["task"] or row["video"]!=m["path"] or row["sha256"]!=m["sha256"]
                or int(row["duration_ms"])!=m["duration_ms"] or row["trace"]!=m["trace"]):
            raise ValueError("录像清单内容不符")
    expected=Counter((m["run_id"],str(item["ms"]),item["kind"],item["target"],
                     *(str(item.get(k,"")) for k in ("x","y","scroll")))
                     for m in manifest.values() for item in m["interactions"])
    with (root/"ui-events.csv").open(encoding="utf-8-sig") as source:
        actual=Counter(tuple(row[k] for k in ("run_id","ms","kind","target","x","y","scroll"))
                       for row in csv.DictReader(source))
    if actual!=expected:
        raise ValueError("网页操作表与录像时间轴不符")
    for name in ("index.html","InfronReplay.html"):
        page=root/name
        if name!="index.html" and not page.exists():
            continue
        required=set(names)
        for m in manifest.values():
            required.add(m["trace"])
            if name!="index.html":
                required.update([m["poster"],m["path"]])
        found_data=False
        with page.open("rb") as stream:
            for line in stream:
                raw=line.strip()
                if raw.startswith(b'<script type="application/octet-stream" id="asset-'):
                    key,_,encoded=raw.split(b'asset-',1)[1].partition(b'">')
                    key=key.decode("ascii")
                    if (key not in required or not encoded.endswith(b'</script>')
                            or b64decode(encoded[:-9],validate=True)!=(root/key).read_bytes()):
                        raise ValueError("内嵌附件与导出文件不符 · "+key)
                    required.remove(key)
                if raw.startswith(b'<script type="application/json" id="data">'):
                    payload=json.loads(raw.split(b'>',1)[1][:-9])
                    if db is not None and dump(payload)!=dump(expected_data):
                        raise ValueError("报告内的任务或运行记录与运行库不符")
                    listed={r["run_id"]:r["recording"] for b in payload["batches"] for r in b["runs"]
                            if "recording" in r}
                    if listed!=manifest:
                        raise ValueError("播放器索引与录像清单不符")
                    found_data=True
        if required or not found_data:
            raise ValueError("报告缺少附件或记录索引 · "+name)


def report_data(db, path=None):
    groups = list(batches(db))
    builds = [g["environment"].get("build", BUILD) for g in groups]
    example_build = BUILD if (not builds or BUILD in builds) else (
        "infron-sim-3" if "infron-sim-3" in builds else
        "infron-sim-2" if "infron-sim-2" in builds else "infron-sim-1"
    )
    for group in groups:
        for run in group["runs"]:
            if run["result"]:
                replay(run)
            run["evidence"] = evidence_state(run)
            if "recording" in run:
                if path is not None:
                    export_recording(db,run,path)
                else:
                    run["recording"].update(media_paths(run))
            del run["environment"]
        metrics(group)
    return {"tasks": TASKS, "batches": groups, "catalog": CATALOG, "criteria": CRITERIA,
            "study": load_study(), "examples":examples(example_build),
            "walk": json.loads((ROOT / "web_walk.json").read_text())}


def write_tables(path, groups, controls):
    write_studies(path,groups)
    with (path / "scenarios.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(["编号", "分组", "场景", "任务", "角色", "用户目标", "提交字段", "通过条件"])
        for task in TASKS.values():
            writer.writerow([task["id"], task["suite"], task["name"], task["title"], task["role"],
                             task["goal"], dump(task["answer"]), CRITERIA[task["family"]]])
    write_csv(path / "interactions.csv", groups)
    write_runs(path / "runs.csv", groups)
    write_media_tables(path,groups)
    write_examples(path / "counterexamples.csv", controls)


def export(db, path, *, portable=False):
    path.mkdir(parents=True, exist_ok=True)
    data = report_data(db,path)
    groups = data["batches"]
    template = (ROOT / "explorer.html").read_text()
    html = template.replace("/*__STYLE__*/", (ROOT / "explorer.css").read_text())
    app = (ROOT / "explorer.js").read_text().replace("/*__MEDIA__*/",(ROOT / "media.js").read_text())
    html = html.replace("/*__APP__*/", app)
    html = html.replace("__BENCHMARK_DATA__", dump(data).replace("<", "\\u003c"))
    write_tables(path,groups,data["examples"])
    write_html(path,html,groups,False)
    if portable or (path/"InfronReplay.html").exists():
        write_html(path,html,groups,True)
    return (path / "index.html").resolve()
