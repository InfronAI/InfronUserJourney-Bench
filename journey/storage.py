"""Atomic run storage, anonymous annotations and independent replay."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from .environment import Session
from .grading import evaluate
from .world import bind, digest, design
from .tasks import (BUILD, CATALOG, LEGACY_VERSION, MAX_STEPS, PAGE_FAMILIES, SNAPSHOT,
                    SUITES, TASKS, TIME_LIMIT)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS tasks (
    version TEXT, task_id TEXT, definition TEXT NOT NULL, PRIMARY KEY(version,task_id)
);
CREATE TABLE IF NOT EXISTS batches (
    batch TEXT PRIMARY KEY, created TEXT, actor TEXT, driver TEXT, model TEXT,
    surface TEXT, environment TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, batch TEXT REFERENCES batches, task_id TEXT, attempt INTEGER,
    started TEXT, ended TEXT, status TEXT DEFAULT 'PLANNED', stop TEXT,
    result TEXT, usage TEXT, UNIQUE(batch,task_id,attempt)
);
CREATE TABLE IF NOT EXISTS events (
    run_id TEXT REFERENCES runs, seq INTEGER, ms INTEGER, actor TEXT, area TEXT,
    action TEXT, view TEXT, PRIMARY KEY(run_id,seq)
);
CREATE VIEW IF NOT EXISTS controls AS SELECT * FROM events WHERE actor='user';
CREATE TABLE IF NOT EXISTS receipts (
    run_id TEXT REFERENCES runs, seq INTEGER, receipt TEXT, PRIMARY KEY(run_id,seq)
);
CREATE TABLE IF NOT EXISTS writes (
    run_id TEXT REFERENCES runs, seq INTEGER, change TEXT, PRIMARY KEY(run_id,seq)
);
CREATE TABLE IF NOT EXISTS annotations (
    run_id TEXT REFERENCES runs, seq INTEGER, label TEXT, confidence TEXT, created TEXT,
    PRIMARY KEY(run_id,seq,label), FOREIGN KEY(run_id,seq) REFERENCES events(run_id,seq)
);
CREATE TABLE IF NOT EXISTS recordings (
    run_id TEXT PRIMARY KEY REFERENCES runs,
    manifest TEXT NOT NULL,
    video BLOB NOT NULL,
    poster BLOB NOT NULL
);
"""


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def plan(db, tasks, repeats, driver, model, surface, metadata=None):
    if not 1 <= repeats <= 100:
        raise ValueError("重试轮数应在 1 到 100 之间")
    if surface == "page" and any(t["family"] not in PAGE_FAMILIES for t in tasks):
        raise ValueError("page 仅支持 pages 公开页场景")
    actor = {"reference": "script", "lookup":"script", "rule":"script", "human": "human", "browser-human": "human"}.get(driver, "agent")
    batch = uuid4().hex[:12]
    env = {"build": BUILD, "version": SNAPSHOT, "price_date": CATALOG["as_of"],
           "locale": "zh-CN", "max_steps": MAX_STEPS, "seconds": TIME_LIMIT,
           "account": "isolated-synthetic", **(metadata or {})}
    from hashlib import sha256
    source = Path(__file__).parent
    env["components"] = {
        p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(source.iterdir())
        if p.suffix in (".py",".json",".js",".mjs",".html",".css")
    }
    env["plan_digest"] = digest(env)
    study = env.get("study")
    if study:
        point = env.get("study_point")
        if point and (actor != "human" or not 1 <= point <= study["conditions"]*study["trials"]):
            raise ValueError("真人条件编号不正确")
        if (surface != "tools" or repeats != (1 if point else study["conditions"] * study["trials"])
                or study != design(study["seed"], study["conditions"], study["trials"],
                                   generator=study.get("generator"))):
            raise ValueError("实验计划与题组或轮次不一致")
        for task in tasks:
            bind(task["id"], study, point or 1)
    rows = [(uuid4().hex[:16], batch, t["id"], attempt)
            for attempt in range(1, repeats + 1) for t in tasks]
    if study:
        rows.sort(key=lambda r: digest([study["seed"], r[2], r[3]]))
    with db:
        db.executemany("INSERT OR IGNORE INTO tasks VALUES (?,?,?)",
                       [(SNAPSHOT, t["id"], dump(t)) for t in tasks])
        db.execute("INSERT INTO batches VALUES (?,?,?,?,?,?,?)",
                   (batch, now(), actor, driver, model, surface, dump(env)))
        db.executemany("INSERT INTO runs(run_id,batch,task_id,attempt) VALUES (?,?,?,?)", rows)
    return batch


def block_pending(db, batch, reason):
    """Record a batch interruption without inventing actions or start times."""
    with db:
        row = db.execute("SELECT environment FROM batches WHERE batch=?", (batch,)).fetchone()
        if not row:
            raise ValueError("未知批次")
        env = {**json.loads(row[0]), "interruption": reason}
        db.execute("UPDATE batches SET environment=? WHERE batch=?", (dump(env), batch))
        db.execute("""UPDATE runs SET status='BLOCKED', stop='batch_aborted', ended=?
                      WHERE batch=? AND status='PLANNED'""", (now(), batch))


def _persist(db, session, started, usage, result):
    run = session.seed
    with db:
        changed = db.execute(
            """UPDATE runs SET started=?, ended=?, status=?, stop=?, result=?, usage=?
               WHERE run_id=? AND task_id=? AND status IN ('PLANNED','RUNNING')""",
            (started, now() if result else None, result["status"] if result else "RUNNING",
             session.stop, dump(result) if result else None, dump(usage),
             run, session.task["id"]),
        ).rowcount
        if not changed:
            raise ValueError("场次不匹配或已保存")
        first = db.execute("SELECT COUNT(*) FROM events WHERE run_id=?", (run,)).fetchone()[0]
        if first > len(session.events):
            raise ValueError("拒绝缩短已持久化的轨迹")
        db.executemany("INSERT INTO events VALUES (?,?,?,?,?,?,?)", [
            (run, e["seq"], e["ms"], e["actor"], e["area"], dump(e["action"]), dump(e["view"]))
            for e in session.events[first:]
        ])
        db.executemany("INSERT INTO receipts VALUES (?,?,?)",
                       [(run, r["seq"], dump(r)) for r in session.receipts if r["seq"] >= first])
        db.executemany("INSERT INTO writes VALUES (?,?,?)",
                       [(run, w["seq"], dump(w)) for w in session.writes if w["seq"] >= first])


def checkpoint(db, session, started, usage):
    _persist(db, session, started, usage, None)


def save(db, session, started, usage):
    result = evaluate(session)
    _persist(db, session, started, usage, result)
    return result


def get_run(db, run):
    row = db.execute("""SELECT runs.*, surface, environment FROM runs
                        JOIN batches USING(batch) WHERE run_id=?""", (run,)).fetchone()
    if row is None:
        raise ValueError("未找到该运行")
    data = dict(row)
    for field in ("environment", "usage", "result"):
        if data[field]:
            data[field] = json.loads(data[field])
    data["events"] = []
    for event in db.execute("SELECT * FROM events WHERE run_id=? ORDER BY seq", (run,)):
        e = dict(event)
        del e["run_id"]
        e["view"], e["action"] = json.loads(e["view"]), json.loads(e["action"])
        data["events"].append(e)
    for table, column in (("receipts", "receipt"), ("writes", "change")):
        rows = db.execute(f"SELECT {column} FROM {table} WHERE run_id=? ORDER BY seq", (run,))
        data[table] = [json.loads(r[0]) for r in rows]
    data["annotations"] = [dict(a) for a in db.execute(
        "SELECT seq,label,confidence FROM annotations WHERE run_id=? ORDER BY seq", (run,))]
    recording = db.execute("SELECT manifest FROM recordings WHERE run_id=?", (run,)).fetchone()
    if recording:
        data["recording"] = json.loads(recording[0])
    if data["environment"].get("study"):
        task = case_for(data)
        data["scenario"] = {k: task[k] for k in ("goal","answer","title","role")}
        data["scenario"].update({k:task["world"][k] for k in ("condition","trial")})
    return data


def case_for(row):
    spec = row["environment"].get("study")
    if spec and design(spec["seed"], spec["conditions"], spec["trials"],
                       generator=spec.get("generator")) != spec:
        raise ValueError("实验设计不一致")
    return bind(row["task_id"], spec, row["environment"].get("study_point", row["attempt"]))


def recover_batch(db, batch):
    """Seal durable prefixes after the original process has terminated."""
    rows = db.execute("SELECT run_id FROM runs WHERE batch=? AND status='RUNNING'", (batch,)).fetchall()
    if not rows:
        raise ValueError("未找到中途停止的运行")
    for row in rows:
        data = get_run(db, row[0])
        if data["environment"]["build"] != BUILD or data["environment"]["version"] != SNAPSHOT:
            raise ValueError("请使用原版本恢复")
        session = Session(case_for(data), row[0], data["surface"])
        for e in data["events"]:
            if e["actor"] == "participant":
                session.step(e["action"],e["ms"])
        if any(getattr(session,k) != data[k] for k in ("events","receipts","writes")):
            raise ValueError("检查点重放不一致")
        session.stop = session.stop or "blocked"
        save(db,session,data["started"],{**data["usage"],"diagnostic":"recovered_checkpoint"})
    block_pending(db,batch,"进程中断后封存")
    return len(rows)


def replay(data):
    environment = data["environment"]
    if "plan_digest" in environment and digest({
            k:v for k,v in environment.items() if k not in ("plan_digest","interruption","resumptions")
    }) != environment["plan_digest"]:
        raise ValueError("运行配置与计划摘要不一致")
    build = environment.get("build")
    version = environment.get("version")
    legacy = (version == LEGACY_VERSION and build == "infron-sim-1"
              and data["task_id"] in SUITES["legacy"])
    modern = (version == SNAPSHOT and build in ("infron-sim-2", "infron-sim-3", BUILD))
    if not (legacy or modern):
        raise ValueError("快照或运行环境版本不同，无法复核")
    if not data["result"]:
        raise ValueError("本轮没有已保存的尝试")
    session = Session(case_for(data), data["run_id"], data["surface"], build=build)
    for event in data["events"]:
        if event["actor"] == "participant":
            session.step(event["action"], event["ms"])
    if not session.stop:
        if data["stop"] == "timeout":
            session.step({}, data["result"]["elapsed_ms"])
        elif data["stop"] in ("blocked", "invalid", "abandoned", "stalled", "eof"):
            session.stop = data["stop"]
            session.ms = data["result"]["elapsed_ms"]
    for field in ("events", "receipts", "writes", "stop"):
        if getattr(session, field) != data[field]:
            raise ValueError(f"重放不一致 · {field}")
    result = evaluate(session)
    if result != data["result"] or result["status"] != data["status"]:
        raise ValueError("重放判定不一致")
    return result


def summarize(runs):
    first = [r for r in runs if r.get("scenario",{}).get("trial",r["attempt"]) == 1]
    counts = Counter(r["status"] for r in first)
    grouped = defaultdict(list)
    for r in runs:
        grouped[r["task_id"],r.get("scenario",{}).get("condition",1)].append(r["status"])
    triples = [states for states in grouped.values() if len(states) == 3]
    valid = counts["PASS"] + counts["FAIL"]
    return {
        "first": len(first), "valid": valid, "passed": counts["PASS"],
        "strict": counts["PASS"] / valid if valid else None,
        "coverage_success": counts["PASS"] / len(first) if first else None,
        "blocked_rate": counts["BLOCKED"] / len(first) if first else None,
        "first_status": dict(counts), "all_status": dict(Counter(r["status"] for r in runs)),
        "triple_pass": sum(states.count("PASS") == 3 for states in triples),
        "triples": len(triples),
        "risks": dict(Counter(reason for r in runs for reason in (r["result"] or {}).get("risks", []))),
    }


def batches(db):
    for row in db.execute("SELECT * FROM batches ORDER BY rowid DESC"):
        batch = dict(row)
        batch["environment"] = json.loads(batch["environment"])
        batch["runs"] = [get_run(db, r[0]) for r in db.execute(
            "SELECT run_id FROM runs WHERE batch=? ORDER BY rowid", (batch["batch"],))]
        batch["summary"] = summarize(batch["runs"])
        if batch["environment"].get("study"):
            from .analysis import analyze
            batch["summary"]["study"] = analyze(batch)
        yield batch
