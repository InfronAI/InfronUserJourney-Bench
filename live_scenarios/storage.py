"""SQLite persistence for real-site https://infron.ai interaction runs and UX findings."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from . import LIBRARY_VERSION
from .schema import ROOT, library_digest, load_scenarios
from .evidence import content_hash

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS live_batches (
    batch_id TEXT PRIMARY KEY,
    created_utc TEXT NOT NULL,
    actor TEXT NOT NULL,
    driver TEXT NOT NULL,
    model TEXT NOT NULL,
    library_version TEXT NOT NULL,
    library_digest TEXT NOT NULL,
    target_origin TEXT NOT NULL,
    metadata TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS live_runs (
    run_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL REFERENCES live_batches(batch_id),
    scenario_id TEXT NOT NULL,
    started_utc TEXT NOT NULL,
    ended_utc TEXT NOT NULL,
    elapsed_ms INTEGER NOT NULL,
    status TEXT NOT NULL,
    steps_json TEXT NOT NULL,
    output_json TEXT NOT NULL,
    evaluation_json TEXT NOT NULL,
    screenshot BLOB,
    UNIQUE(batch_id, scenario_id)
);
CREATE TABLE IF NOT EXISTS live_contracts (
    library_digest TEXT PRIMARY KEY,
    tasks_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS live_recordings (
    run_id TEXT PRIMARY KEY REFERENCES live_runs(run_id),
    video BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS live_ux_findings (
    run_id TEXT NOT NULL REFERENCES live_runs(run_id),
    finding_id TEXT NOT NULL,
    scenario_id TEXT NOT NULL,
    severity TEXT NOT NULL,
    category TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL,
    live_evidence TEXT NOT NULL,
    PRIMARY KEY(run_id, finding_id)
);
"""


def now_utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def dump_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def connect_live(db_path):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(db_path, timeout=15)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def create_batch(db, *, actor, driver, model, metadata=None):
    batch_id = uuid4().hex[:12]
    catalog = load_scenarios()
    digest = library_digest(catalog)
    with db:
        db.execute("INSERT OR IGNORE INTO live_contracts VALUES (?,?)",
                   (digest,dump_json({k:v["agent_task"] for k,v in catalog.items()})))
        db.execute(
            "INSERT INTO live_batches VALUES (?,?,?,?,?,?,?,?,?)",
            (
                batch_id,
                now_utc(),
                actor,
                driver,
                model,
                LIBRARY_VERSION,
                digest,
                "https://infron.ai",
                dump_json(metadata or {}),
            ),
        )
    return batch_id


def save_run(db, *, batch_id, scenario_id, started_utc, ended_utc, elapsed_ms,
             steps, output, evaluation, screenshot_bytes=None, video_bytes=None):
    run_id = uuid4().hex[:16]
    with db:
        db.execute(
            "INSERT INTO live_runs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                run_id,
                batch_id,
                scenario_id,
                started_utc,
                ended_utc,
                int(elapsed_ms),
                evaluation["status"],
                dump_json(steps),
                dump_json(output),
                dump_json(evaluation),
                screenshot_bytes,
            ),
        )
        if video_bytes:
            db.execute("INSERT INTO live_recordings VALUES (?,?)", (run_id, video_bytes))
        for finding in evaluation.get("ux_findings", []):
            db.execute(
                "INSERT INTO live_ux_findings VALUES (?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    finding["finding_id"],
                    scenario_id,
                    finding["severity"],
                    finding["category"],
                    finding["title"],
                    finding["detail"],
                    finding["live_evidence"],
                ),
            )
    return run_id


def load_batches(db):
    result = []
    for row in db.execute("SELECT * FROM live_batches ORDER BY rowid DESC"):
        b = dict(row)
        b["metadata"] = json.loads(b["metadata"])
        library = db.execute("SELECT tasks_json FROM live_contracts WHERE library_digest=?",
                             (b["library_digest"],)).fetchone()
        if library:
            b["contracts"] = json.loads(library[0])
        elif b["library_digest"] == "f672627da7dc340b":
            b["contracts"] = json.loads((ROOT/"legacy-1.0.json").read_text(encoding="utf-8"))
        else:
            b["contracts"] = {}
        runs = []
        for r in db.execute(
            "SELECT run_id, batch_id, scenario_id, started_utc, ended_utc, elapsed_ms, "
            "status, steps_json, output_json, evaluation_json, "
            "(screenshot IS NOT NULL) AS has_screenshot "
            "FROM live_runs WHERE batch_id=? ORDER BY rowid",
            (b["batch_id"],),
        ):
            item = dict(r)
            item["steps"] = json.loads(item.pop("steps_json"))
            item["output"] = json.loads(item.pop("output_json"))
            item["evaluation"] = json.loads(item.pop("evaluation_json"))
            item["has_screenshot"] = bool(item["has_screenshot"])
            ev = item["evaluation"]
            proof = ev.get("evidence", {"verified":False, "identity_verified":False,
                                         "reasons":["历史记录未留存完整录像"], "source":"legacy"})
            if proof.get("sha256"):
                media = db.execute("SELECT screenshot,video FROM live_runs LEFT JOIN live_recordings "
                                   "USING(run_id) WHERE run_id=?", (item["run_id"],)).fetchone()
                actual = content_hash(item["scenario_id"],item["started_utc"],item["ended_utc"],
                                      item["steps"],item["output"],*media,ev.get("pricing_snapshot"))
                if actual != proof["sha256"]:
                    proof = {**proof,"verified":False,"video":None,"reasons":["证据摘要不一致"]}
                    item["has_screenshot"] = False
            item["evidence"] = proof
            item["verified_pass"] = bool(proof["verified"] and item["status"]=="PASS")
            runs.append(item)
        b["runs"] = runs
        valid = [r for r in runs if r["status"] in ("PASS", "FAIL")]
        passed = [r for r in runs if r["status"] == "PASS"]
        findings = [f for r in runs for f in r["evaluation"].get("ux_findings", [])]
        b["summary"] = {
            "total": len(runs),
            "valid": len(valid),
            "passed": len(passed),
            "failed": sum(r["status"] == "FAIL" for r in runs),
            "blocked": sum(r["status"] == "BLOCKED" for r in runs),
            "pass_rate": (len(passed) / len(valid)) if valid else None,
            "verified": sum(r["evidence"]["verified"] for r in valid),
            "verified_passed": sum(r["verified_pass"] for r in valid),
            "video_count": sum(bool(r["evidence"].get("video")) for r in runs),
            "assertions": sum(r["evaluation"]["total_assertions"] for r in valid),
            "passed_assertions": sum(r["evaluation"]["passed_assertions"] for r in valid),
            "ux_findings": len(findings),
            "avg_elapsed_ms": round(sum(r["elapsed_ms"] for r in runs) / len(runs)) if runs else 0,
        }
        result.append(b)
    return result
