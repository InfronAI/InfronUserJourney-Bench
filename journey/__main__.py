"""Run `python3 -m journey --help` from the project root."""

import argparse
import json
import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

from .agents import ChatModel, LocalModel, MenuModel
from .codex import ASTRA, EFFORTS, SANDBOXES, CodexModel, version
from .pages import verify_pages
from .runner import interactive, run_batch, session_action
from .storage import batches, connect, dump, get_run, now, replay, recover_batch
from .world import design, read_design, IDS
from .tasks import PAGE_FAMILIES, public, select, validate_contracts

DEFAULT_DB = "work/journeys.sqlite"


def parser():
    cli = argparse.ArgumentParser(description="Infron 用户旅程评测")
    commands = cli.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="列出任务与目标")
    listing.add_argument("--tasks", default="all")
    commands.add_parser("validate", help="校验全量场景、统一操作集、参考路径、配对边界与反例契约")
    create = commands.add_parser("design", help="生成配对盲测私有设计文件")
    create.add_argument("--conditions",type=int,default=20)
    create.add_argument("--trials",type=int,default=3)
    create.add_argument("--seed",help="仅用于复现，省略时使用随机种子")
    create.add_argument("--out",type=Path,required=True)
    seal = commands.add_parser("recover",help="确认执行进程已结束后，封存上次已落盘的检查点")
    seal.add_argument("batch")
    seal.add_argument("--db",default=DEFAULT_DB)
    panel = commands.add_parser("human-study",help="匿名五题真人基线，按编号自动交叉分卷")
    panel.add_argument("--participant",required=True)
    panel.add_argument("--design",type=Path,required=True)
    panel.add_argument("--db",default="work/human.sqlite")
    panel.add_argument("--port",type=int,default=0)
    compare = commands.add_parser("reconcile",help="只读比对隔离租户的去标识化事件与账本")
    compare.add_argument("--db",required=True)
    compare.add_argument("--input",type=Path,required=True)
    compare.add_argument("--out",type=Path,required=True)
    pack=commands.add_parser("review-pack",help="生成两份隐藏身份和成绩的独立复核材料")
    pack.add_argument("--db",type=Path,required=True)
    pack.add_argument("--out",type=Path,required=True)
    pack.add_argument("--per-group",type=int,default=1)
    votes=commands.add_parser("review-merge",help="核对两份判读，标记分歧，可另附裁决")
    for key in ("pack","a","b","out","ruling"):
        votes.add_argument("--"+key,type=Path,required=key!="ruling")
    pages = commands.add_parser("verify-pages", help="核验官网或已下载的两个公开 HTML 页面")
    pages.add_argument("--model-html")
    pages.add_argument("--docs-html")
    run = commands.add_parser("run", help="批量评测模型或运行参考轨迹")
    run.add_argument("--driver", choices=["reference", "local", "menu", "chat", "codex","lookup","rule"], required=True)
    run.add_argument("--demos",type=Path,help="查表对照使用的公开示范 JSON")
    run.add_argument("--effort", choices=EFFORTS, default="medium")
    run.add_argument("--sandbox", choices=SANDBOXES, default="read-only",
                     help="Codex CLI 临时空目录沙箱模式，默认 read-only")
    run.add_argument("--api-mode", choices=["json", "tools"], default="json",
                     help="chat 驱动协议：json 为扁平 JSON 提示，tools 为原生 Function Calling")
    run.add_argument("--max-tokens", type=int, default=2048, help="chat 驱动单步最大生成 token 数")
    run.add_argument("--temperature", default="0",
                     help="chat 驱动采样温度，推理模型可传 none 省略该字段")
    run.add_argument("--model", help="被测模型名")
    run.add_argument("--tasks", help="默认 tools 使用 all，page 使用 public")
    run.add_argument("--repeat", type=int)
    run.add_argument("--precision", choices=["fp16", "fp32"], default="fp32")
    run.add_argument("--threads", type=int, default=6)
    play = commands.add_parser("play", help="单任务交互，标准输入输出为 JSON Lines")
    play.add_argument("task")
    play.add_argument("--actor", choices=["human", "agent"], default="agent")
    play.add_argument("--name", default="anonymous")
    session = commands.add_parser("session", help="给已运行的 Codex 会话逐步提供任务，批内不返回分数")
    session.add_argument("--model", default=ASTRA, help="当前 Codex 会话声明的模型名")
    session.add_argument("--tasks", default="all")
    session.add_argument("--context", choices=["exposed", "fresh"], required=True,
                         help="exposed 表示该会话已见过题库，fresh 表示独立参与会话")
    serve = commands.add_parser("serve", help="在本机为真人或网页 Agent 开放一轮模拟任务")
    serve.add_argument("task")
    serve.add_argument("--actor", choices=["human", "agent"], default="human")
    serve.add_argument("--name", default="anonymous")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--no-record",action="store_true",help="仅在确实不需要网页 Agent 录像时改用普通网页")
    record = commands.add_parser("record", help="在独立测试标签页执行一组网页任务，每题保存完整 MP4")
    record.add_argument("--tasks", help="任务组或逗号分隔的任务编号，默认 K1")
    record.add_argument("--resume", help="续跑中断的同版本批次，仅限尚未开始的场次")
    record.add_argument("--followup-of",help="单独建立复测批次，关联原始批次且保留首轮统计")
    record.add_argument("--controls",action="store_true",help="在录制进程内接受可见页面操作，避免跨进程争用标签页")
    touch = commands.add_parser("interact",help="查看当前网页或操作可见控件，配合 record --controls")
    touch.add_argument("slot",type=Path,help="录制器输出的交互目录")
    touch.add_argument("moves",nargs="?",default="[]",help="JSON 数组，每项是按钮名或表单字段对象")
    record.add_argument("--model", default="anonymous", help="参与网页操作的模型名，仅用于记录")
    for cmd in (record,serve):
        cmd.add_argument("--context",choices=["exposed","fresh","unspecified"],default="unspecified")
        cmd.add_argument("--space",help="已有的专用 ego-browser 任务空间，指定后不会自动关闭")
        cmd.add_argument("--page",default="p1",help="任务空间内的专用空白页")
        cmd.add_argument("--external",action="store_true",help="打印单独启动录制器的命令")
    media = commands.add_parser("verify-media",help="验证所有录像的哈希、完整解码和时间轴")
    media.add_argument("--report",help="同时检查已导出报告中的媒体文件")
    recover = commands.add_parser("recover-media",help="从本轮留存的完整标签页帧恢复尚未入库的录像")
    recover.add_argument("folder",type=Path,help="含 capture.json 和原始帧的运行编号目录")
    recover.add_argument("--reviewed-raw",action="store_true",
                         help="已逐帧核验录到结束页，但原始界面索引丢失。仅保留实际业务时间点")
    recover.add_argument("--partial",action="store_true",help="仅保留阻塞场次中断前的实录片段")
    recover.add_argument("--archive-gaps",action="store_true",help="单独存档交互缺帧的原片，标为不完整证据")
    recover.add_argument("--reviewed-end",action="store_true",help="已人工核验短暂的结束画面和输入框状态，披露采样延迟")
    recover.add_argument("--reviewed-navigation",action="store_true",help="已人工核对导航前后画面，区间只允许同一导航控件的聚焦和点击")
    for cmd in [run, play, session]:
        cmd.add_argument("--surface", choices=["tools", "page"], default="tools")
    for cmd in (run, record, serve, play):
        cmd.add_argument("--design",type=Path,help="私有设计，限定 K/V/W/X/Y 五组")
    report = commands.add_parser("report", help="导出交互式 HTML 与 CSV")
    report.add_argument("--out", default="work/report")
    report.add_argument("--portable",action="store_true",help="另存内嵌 MP4、封面、CSV 和轨迹的单文件报告")
    summary = commands.add_parser("summary", help="逐批列出首轮指标")
    replay_cmd = commands.add_parser("replay", help="从初态重放并校验判分、事件和回执")
    replay_cmd.add_argument("run_id", nargs="?")
    mark = commands.add_parser("annotate", help="按事件序号添加脱敏研究标注")
    mark.add_argument("run_id")
    mark.add_argument("seq", type=int)
    mark.add_argument("label", choices=["first_error", "help", "backtrack", "abandon",
                                      "ui_issue", "tool_issue", "corrected"])
    mark.add_argument("--confidence", choices=["low", "medium", "high"], default="medium")
    for cmd in [run, play, session, serve, record, media, recover, report, summary, replay_cmd, mark]:
        cmd.add_argument("--db", default=DEFAULT_DB)
    return cli


def run_model(db, args):
    spec = read_design(args.design) if args.design else None
    tasks = select(args.tasks or (",".join(IDS) if spec else ("public" if args.surface == "page" else "all")))
    if spec and args.repeat is not None:
        raise ValueError("请在 design 中设置重复轮次")
    args.repeat = spec["conditions"] * spec["trials"] if spec else (1 if args.repeat is None else args.repeat)
    meta = {"study":spec} if spec else {}
    if spec and (args.surface!="tools" or any(t["id"] not in IDS for t in tasks)):
        raise ValueError("实验设计仅适用于 K/V/W/X/Y 的工具模式")
    if not 1 <= args.repeat <= 100 or args.threads < 1:
        raise ValueError("轮数需在 1 到 100 之间，线程数至少为 1")
    if args.surface == "page" and any(task["family"] not in PAGE_FAMILIES for task in tasks):
        raise ValueError("page 仅支持 pages 公开页场景")
    if args.driver == "reference":
        return run_batch(db, tasks, "reference", "reference-v4", args.surface, args.repeat,metadata=meta)
    if args.driver == "rule":
        from .rule import rule
        if not spec:
            raise ValueError("可见字段规则对照需要 --design")
        return run_batch(db,tasks,"rule","public-fields-v1",args.surface,args.repeat,rule,
                         {**meta,"context":"workflow-aware"})
    if args.driver == "lookup":
        from .lookup import Lookup
        if not args.demos:
            raise ValueError("请提供公开示范 --demos")
        agent = Lookup(args.demos)
        return run_batch(db,tasks,"lookup","lookup-feedback",args.surface,args.repeat,agent,
                         {**meta, "demos_sha256":agent.sha, "context":"exposed"})
    if args.driver == "codex":
        model = args.model or ASTRA
        return run_batch(db, tasks, "codex", model, args.surface, args.repeat,
                         CodexModel(model, args.effort, args.sandbox),
                         {**meta, "cli": version(), "effort": args.effort, "sandbox": args.sandbox,
                          "context": "fresh-per-decision", "generation": "codex exec · JSONL"})
    if not args.model:
        raise ValueError("请用 --model 指定模型")
    if args.driver in ("local", "menu"):
        if args.driver == "menu" and args.surface != "tools":
            raise ValueError("菜单操作仅适用于 tools")
        agent = (MenuModel if args.driver == "menu" else LocalModel)(args.model, args.precision, args.threads)
        metadata = {"model_revision": agent.version, "threads": agent.torch.get_num_threads(),
                    "generation": f"greedy · 128 tokens · CPU {args.precision.upper()}"}
    else:
        temp_arg = getattr(args, "temperature", "0")
        temp = None if str(temp_arg).lower() == "none" else float(temp_arg)
        api_mode = getattr(args, "api_mode", "json")
        max_tokens = getattr(args, "max_tokens", 2048)
        agent = ChatModel(args.model, api_mode=api_mode, max_tokens=max_tokens, temperature=temp)
        temp_label = "default-temp" if temp is None else f"temperature {temp:g}"
        metadata = {"api_mode": api_mode,
                    "generation": f"{api_mode} · {temp_label} · {max_tokens} tokens"}
    return run_batch(db, tasks, args.driver, args.model, args.surface, args.repeat, agent, {**meta,**metadata})


def main(args):
    if args.command == "design":
        spec = design(args.seed,args.conditions,args.trials)
        args.out.parent.mkdir(parents=True,exist_ok=True)
        import os
        with os.fdopen(os.open(args.out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as file:
            file.write(dump(spec)+"\n")
        print(dump({"commitment":spec["commitment"],"planned":len(IDS)*args.conditions*args.trials}))
        return
    if args.command == "list":
        for task in select(args.tasks):
            print(dump({"id": task["id"], "title": task["title"], **public(task)}))
        return
    if args.command == "validate":
        print(dump(validate_contracts()))
        return
    if args.command == "verify-pages":
        print(dump(verify_pages(args.model_html, args.docs_html)))
        return
    if args.command == "interact":
        from .computer import interact
        print(dump(interact(args.slot,json.loads(args.moves))))
        return
    if args.command == "review-merge":
        from .review import merge
        print(dump(merge(args.pack,args.a,args.b,args.out,args.ruling)))
        return
    if args.command == "review-pack":
        from .review import packet
        with closing(sqlite3.connect(args.db.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            db.row_factory=sqlite3.Row
            print(dump(packet(db,args.out,args.per_group)))
        return
    if args.command == "reconcile":
        from .tenant import reconcile
        with closing(sqlite3.connect(Path(args.db).resolve().as_uri()+"?mode=ro",uri=True)) as db:
            db.row_factory=sqlite3.Row
            print(dump(reconcile(db,args.input,args.out)))
        return
    if args.command not in ("play", "run", "serve", "session", "record","human-study") and not Path(args.db).is_file():
        raise ValueError("未找到数据库，使用 --db 指定已有运行库")
    with closing(connect(args.db)) as db:
        if args.command == "run":
            run_model(db, args)
        elif args.command == "human-study":
            from .human import serve_panel
            serve_panel(db, read_design(args.design),args.participant,args.port)
        elif args.command == "recover":
            print(f"已封存 {recover_batch(db,args.batch)} 场")
        elif args.command == "record" or (args.command == "serve" and args.actor=="agent" and not args.no_record):
            from .computer import record
            tasks, name = (args.tasks,args.model) if args.command=="record" else (args.task,args.name)
            resume = getattr(args,"resume",None)
            selected = select(tasks or "K1") if tasks or not resume else None
            if args.command=="serve" and len(selected)!=1:
                raise ValueError("serve 只接受一个场景，多题请使用 record")
            record(db,selected,name,args.context,space=args.space,page=args.page,
                   external=args.external,resume=resume,controls=getattr(args,"controls",False),
                   followup_of=getattr(args,"followup_of",None),
                   study=read_design(args.design) if args.design else None)
        elif args.command == "verify-media":
            from .recording import verify_media
            count = verify_media(db,args.report)
            manifests = [json.loads(row[0]) for row in db.execute("SELECT manifest FROM recordings")]
            partial = sum(bool(m.get("partial")) for m in manifests)
            lost = sum(bool(m.get("index_lost")) for m in manifests)
            variable = sum(bool(m.get("variable_timing")) for m in manifests)
            degraded = sum(bool(m.get("degraded_gaps")) for m in manifests)
            delayed = sum(bool(m.get("navigation_gaps")) for m in manifests)
            print(f"{count} 段录像文件及索引校验通过 · 含 {partial} 段中断片段、{lost} 段仅有业务索引、"
                  f"{variable} 段可变帧率、{delayed} 段导航缺帧、{degraded} 段降级存档")
        elif args.command == "recover-media":
            from .recording import store_capture
            meta = store_capture(db,args.folder,args.folder.name,reviewed_raw=args.reviewed_raw,
                                 partial=args.partial,reviewed_end=args.reviewed_end,
                                 reviewed_navigation=args.reviewed_navigation,archive_gaps=args.archive_gaps)
            print(f"已恢复 {meta['run_id']} · {meta['duration_ms']/1000:.2f}s")
        elif args.command == "session":
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", args.model):
                raise ValueError("无效的模型名")
            run_batch(db, select(args.tasks), "codex-session", args.model, args.surface,
                      agent=session_action, metadata={"context": args.context,
                          "generation": "本机 Codex 会话 · JSONL", "identity": "participant-declared"})
        elif args.command in ("play", "serve"):
            tasks = select(args.task)
            if len(tasks) != 1 or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", args.name):
                raise ValueError("交互模式仅接受一个场景和匿名编号")
            spec = read_design(args.design) if args.design else None
            if spec and spec["conditions"] * spec["trials"] != 1:
                raise ValueError("单题交互请使用一组条件、一次试次")
            if args.command == "serve":
                from .browser import serve
                return serve(db, tasks[0], args.actor, args.name, args.port, spec)
            driver = "human" if args.actor == "human" else "stdio"
            run_batch(db, tasks, driver, args.name, args.surface, agent=interactive,
                      metadata={"study":spec} if spec else None)
        elif args.command == "replay":
            if args.run_id:
                row = get_run(db, args.run_id)
                print(json.dumps({**row, "verified": replay(row)}, ensure_ascii=False, indent=2))
            else:
                count = skipped = 0
                for batch in batches(db):
                    for row in batch["runs"]:
                        if row["status"] == "PLANNED" or row["stop"] == "batch_aborted":
                            skipped += 1
                            continue
                        replay(row)
                        count += 1
                print(f"{count} 场重放一致，{skipped} 场无可重放记录")
        elif args.command == "annotate":
            with db:
                db.execute("INSERT OR REPLACE INTO annotations VALUES (?,?,?,?,?)",
                           (args.run_id, args.seq, args.label, args.confidence, now()))
        elif args.command == "summary":
            for batch in batches(db):
                print(dump({k: v for k, v in batch.items() if k not in ("runs", "environment")}))
        elif args.command == "report":
            from .report import export
            print(export(db, Path(args.out),portable=args.portable))
            if args.portable:
                print((Path(args.out)/"InfronReplay.html").resolve())


def cli_main():
    cli = parser()
    try:
        main(cli.parse_args())
    except (ValueError, OSError, sqlite3.Error, ImportError, KeyError, IndexError, subprocess.SubprocessError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    cli_main()
