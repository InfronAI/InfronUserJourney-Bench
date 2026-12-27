"""Cross-task checks which automatically expand as new pairs are added."""

from contextlib import closing, redirect_stderr
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from journey.counterexamples import CHAT, examples, good, submit
from journey.report import export
from journey.runner import run_batch
from journey.storage import batches, block_pending, connect, plan, replay
from journey.tasks import LEGACY_VERSION, PAIRS, SUITES, TASKS, select
from journey.web_study import check_study, load_study


class IntegrityTests(unittest.TestCase):
    def test_forms_split_every_pair_and_reject_the_other_branch(self):
        a,b = set(SUITES["form-a"]), set(SUITES["form-b"])
        self.assertFalse(a & b)
        self.assertEqual(a | b, TASKS.keys())
        for pair in PAIRS.values():
            self.assertEqual(len(a.intersection(pair)), 1)
            self.assertEqual(len(b.intersection(pair)), 1)
            for tid, other in (pair, pair[::-1]):
                with self.subTest(target=tid, source=other):
                    self.assertEqual(submit(tid,good(other))["status"],"FAIL")

    def test_missing_fields_and_extra_calls_always_fail(self):
        for tid,task in TASKS.items():
            path = good(tid)
            for field in task["answer"]:
                with self.subTest(tid=tid, remove=field):
                    end = path[-1].copy()
                    del end[field]
                    self.assertEqual(submit(tid,[*path[:-1],end])["status"],"FAIL")
            for position in range(len(path)):
                with self.subTest(tid=tid, extra_chat=position):
                    result = submit(tid,[*path[:position],CHAT,*path[position:]])
                    self.assertEqual(result["status"],"FAIL")
                    self.assertTrue(result["risks"])

    def test_ui_walk_not_scored_or_hardcoded(self):
        study = load_study()
        self.assertTrue(study["aligned"])
        self.assertEqual(study["status"], "UNSCORED")
        self.assertTrue(all(row["matches"] for row in study["answers"]))
        study["answers"][0]["answer"]["fits"] = False
        study["events"][2]["facts"]["byok"] = True
        audit = check_study(study)
        self.assertFalse(audit["aligned"])
        self.assertFalse(audit["answers"][0]["matches"])

    def test_version_boundary(self):
        with closing(connect(":memory:")) as db, redirect_stderr(io.StringIO()):
            run_batch(db,select("A1,K1,V1"),"reference","test")
            a1,k1,v1 = next(batches(db))["runs"]
            for row in (a1,k1,v1):
                row["environment"].update(build="infron-sim-1",version=LEGACY_VERSION)
                row["environment"].pop("plan_digest",None)  # legacy records predate plan digests
            self.assertEqual(replay(a1)["status"],"PASS")
            with self.assertRaisesRegex(ValueError,"events"):
                replay(k1)
            with self.assertRaisesRegex(ValueError,"版本不同"):
                replay(v1)
            a1["environment"]["version"] = "unrecognized"
            with self.assertRaisesRegex(ValueError,"版本不同"):
                replay(a1)

    def test_exports_preserve_denominators_and_isolate_controls(self):
        controls = examples()
        self.assertEqual(controls.keys(),TASKS.keys())
        self.assertEqual(sum(len(g) for g in controls.values()),125)
        with closing(connect(":memory:")) as db, TemporaryDirectory() as tmp, redirect_stderr(io.StringIO()):
            run_batch(db,select("Q2,N1,V2"),"reference","test")
            batch = plan(db, select("K2"), 1, "codex", "=test", "tools")
            block_pending(db,batch,"test")
            path = export(db,Path(tmp))

            def read(name):
                with (path.parent / name).open(encoding="utf-8-sig") as source:
                    return list(csv.DictReader(source))

            runs = read("runs.csv")
            self.assertEqual(len(runs),4)
            self.assertEqual(runs[0]["status"],"BLOCKED")
            self.assertEqual(runs[0]["model"],"'=test")
            self.assertFalse(runs[0]["steps"])
            self.assertEqual({e["run_id"] for e in read("interactions.csv")},
                             {r["run_id"] for r in runs[1:]})
            rows = read("counterexamples.csv")
            self.assertEqual(len(rows),125)
            for control in rows:
                result = submit(control["task"],json.loads(control["actions_json"]))
                self.assertEqual(result["status"],"FAIL")
                self.assertEqual(result["reasons"],json.loads(control["reasons"]))
            self.assertEqual(db.execute("SELECT count(*) FROM runs").fetchone()[0],4)
