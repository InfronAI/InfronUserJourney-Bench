"""CLI entrypoint: `python3 -m live_scenarios --help`."""

import argparse
from contextlib import closing
import json
from pathlib import Path

from .report import export_live_report
from .runner import record_agent_submission, run_ego_batch
from .schema import SCENARIOS_PATH, public_agent_prompt, select_scenarios, validate_scenarios
from .server import serve_webui
from .storage import connect_live, dump_json, load_batches

DEFAULT_DB = "work/live_infron/live_results.sqlite"
DEFAULT_OUT = "work/live_infron/report"


def build_parser():
    cli = argparse.ArgumentParser(description="Infron.ai 真实线上交互测试场景库与执行器")
    sub = cli.add_subparsers(dest="command", required=True)

    ls = sub.add_parser("list", help="列出真实 https://infron.ai 交互测试场景")
    ls.add_argument("--scenarios", default="all", help="all、模块名或逗号分隔的场景编号 (L01..L20)")

    sub.add_parser("validate", help="校验真实站点场景库 Schema、域名边界与断言契约")

    pr = sub.add_parser("prompt", help="导出供独立 Web Agent 执行的公开任务提示词（隐藏内部选择器与断言值）")
    pr.add_argument("--scenarios", default="all")

    run = sub.add_parser("run", help="使用 ego-browser 直接在真实 https://infron.ai 上执行交互测试与 UX 巡检")
    run.add_argument("--scenarios", default="all")
    run.add_argument("--model", default="ego-browser-chromium")
    run.add_argument("--space", help="复用已有专用 ego-browser 任务空间名")
    run.add_argument("--db", default=DEFAULT_DB)

    ag = sub.add_parser("grade-agent", help="对外部 Web Agent 在真实 https://infron.ai 上采集提交的结果打分入库")
    ag.add_argument("--input", type=Path, required=True)
    ag.add_argument("--model", default="web-agent")
    ag.add_argument("--db", default=DEFAULT_DB)

    sm = sub.add_parser("summary", help="查看实站运行批次摘要")
    sm.add_argument("--db", default=DEFAULT_DB)

    rp = sub.add_parser("report", help="导出实站交互评测与 UX 缺陷 HTML/CSV 报告")
    rp.add_argument("--db", default=DEFAULT_DB)
    rp.add_argument("--out", default=DEFAULT_OUT)

    sv = sub.add_parser("serve", help="启动本地 Web UI 服务展示实验过程与评测结果深度分析")
    sv.add_argument("--db", default=DEFAULT_DB)
    sv.add_argument("--out", default=DEFAULT_OUT)
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8788)
    return cli


def main():
    args = build_parser().parse_args()
    if args.command == "validate":
        raw = json.loads(SCENARIOS_PATH.read_text(encoding="utf-8"))
        print(dump_json(validate_scenarios(raw)))
        return
    if args.command == "list":
        for s in select_scenarios(args.scenarios):
            print(dump_json({
                "id": s["id"],
                "module": s["module"],
                "title": s["title"],
                "entry_url": s["entry_url"],
                "persona": s["persona"],
            }))
        return
    if args.command == "prompt":
        prompts = [public_agent_prompt(s) for s in select_scenarios(args.scenarios)]
        print(json.dumps(prompts, ensure_ascii=False, indent=2))
        return
    with closing(connect_live(args.db)) as db:
        if args.command == "run":
            batch_id, rows = run_ego_batch(db, spec=args.scenarios, model=args.model, space=args.space)
            print(dump_json({"batch_id":batch_id, **load_batches(db)[0]["summary"]}))
        elif args.command == "grade-agent":
            batch_id, outcomes = record_agent_submission(db, submissions_path=args.input, model=args.model)
            print(dump_json({"batch_id":batch_id, **load_batches(db)[0]["summary"],"outcomes":outcomes}))
        elif args.command == "summary":
            for b in load_batches(db):
                print(dump_json({k: v for k, v in b.items() if k not in ("runs","contracts")}))
        elif args.command == "report":
            print(export_live_report(db, args.out))
        elif args.command == "serve":
            serve_webui(db, args.out, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
