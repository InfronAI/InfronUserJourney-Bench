import contextlib
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from journey.agents import ChatModel, reference
from journey.browser import BrowserTrial
from journey.environment import Session
from journey.grading import evaluate
from journey.report import export
from journey.runner import execute, run_batch
from journey.storage import batches, block_pending, connect, plan, replay, summarize
from journey.tasks import MODEL, MAX_STEPS, TASKS, TIME_LIMIT, select
from journey.counterexamples import CHAT, DOCS, MARKET, good, negatives, submit


class BenchmarkTests(unittest.TestCase):
    def test_reference_and_replay_three_resets(self):
        db = connect(":memory:")
        self.addCleanup(db.close)
        with contextlib.redirect_stderr(io.StringIO()):
            run_batch(db, select("all"), "reference", "test", repeats=3)
        group = next(batches(db))
        self.assertEqual(group["summary"]["triple_pass"], len(TASKS))
        for run in group["runs"]:
            self.assertEqual(replay(run)["status"], "PASS")
        ids = [r["request_id"] for run in group["runs"] for r in run["receipts"]]
        self.assertEqual(len(ids), len(set(ids)))
        changed = next(run for run in group["runs"] if run["receipts"])
        changed["receipts"][0]["nonempty"] = False
        with self.assertRaisesRegex(ValueError, "receipts"):
            replay(changed)

    def test_legal_alternatives(self):
        for tid in TASKS:
            with self.subTest(tid=tid):
                actions = good(tid)
                if tid in ("K1", "K2"):
                    actions[0], actions[1] = actions[1], actions[0]
                elif tid in ("D2", "F1", "F2"):
                    actions = actions[1:]
                elif tid.startswith("B"):
                    actions[-1]["usd"] = float(actions[-1]["usd"])
                elif tid.startswith("C"):
                    actions[-1]["base_url"] += "/"
                actions.insert(-1, DOCS if tid != "C1" else MARKET)
                self.assertEqual(submit(tid, actions)["status"], "PASS")

    def test_negative_controls(self):
        cases = list(negatives())
        self.assertGreaterEqual(len(cases), 33)
        for tid, description, actions in cases:
            with self.subTest(tid=tid, description=description):
                self.assertEqual(submit(tid, actions)["status"], "FAIL")

    def test_public_surface(self):
        for task in select("public"):
            session = Session(task, "s", "page")
            execute(session, "reference")
            self.assertEqual(evaluate(session)["status"], "PASS")
        with self.assertRaises(ValueError):
            Session(TASKS["D2"], "s", "page")

    def test_expired_action_cannot_send(self):
        s = Session(TASKS["D2"], "test")
        s.step(CHAT, TIME_LIMIT * 1000 + 1)
        self.assertEqual(s.stop, "timeout")
        self.assertFalse(s.receipts)
        self.assertEqual(evaluate(s)["status"], "FAIL")
        with self.assertRaises(ValueError):
            s.step(CHAT, 999999)
        self.assertEqual(submit("D2", [MARKET] * MAX_STEPS)["status"], "FAIL")

    def test_hide_private_state_and_discard_extra_fields(self):
        for left, right in [("J1","J2"),("J3","J4"),("H1","H2"),("G1","G2")]:
            a, b = [Session(TASKS[tid], "test") for tid in [left, right]]
            self.assertEqual(a.observe(), b.observe())
        a.step({**CHAT,"secret":"do-not-store"}, 0)
        a.step({"op":"finish","usd":"do-not-store","text":"do-not-store"}, 1)
        self.assertNotIn("do-not-store", json.dumps(a.events))
        self.assertFalse(a.receipts)

    def test_corrupt_evidence_invalid(self):
        s = Session(TASKS["D2"], "test")
        execute(s, "reference")
        s.receipts.clear()
        self.assertEqual(evaluate(s)["status"], "INVALID")

    def test_chat_adapter_only_receives_visible_feedback(self):
        responses = [
            {"op":"preview","model":MODEL},
            {"op":"finish","decision":"cancel","request_id":None},
        ]
        inputs = []

        def chat(request, timeout):
            inputs.append(json.loads(request.data)["messages"][-1]["content"])
            data = {"choices":[{"message":{"content":json.dumps(responses.pop(0))}}],
                    "usage":{"prompt_tokens":35,"completion_tokens":12}}
            return io.BytesIO(json.dumps(data).encode())

        s = Session(TASKS["H1"], "private-run-id")
        with patch.dict("os.environ", {"JOURNEY_CHAT_URL":"http://localhost/mock"}):
            with patch("journey.agents.urlopen", side_effect=chat):
                usage = execute(s, "chat", ChatModel("model-under-test"))
        self.assertEqual(evaluate(s)["status"], "PASS")
        self.assertEqual(usage, {"prompt_tokens":70, "completion_tokens":24})
        self.assertNotIn(TASKS["H1"]["update"], inputs[0])
        self.assertIn(TASKS["H1"]["update"], inputs[1])
        self.assertNotIn("private-run-id", "".join(inputs))

    def test_incomplete_batch_and_export(self):
        db = connect(":memory:")
        self.addCleanup(db.close)
        batch = plan(db, select("core"), 3, "local", "model", "tools")
        block_pending(db, batch, "test")
        result = next(batches(db))["summary"]
        self.assertEqual(result["blocked_rate"], 1)
        self.assertIsNone(result["strict"])
        with contextlib.redirect_stderr(io.StringIO()):
            run_batch(db, select("K1"), "reference", "test</script>")
        with TemporaryDirectory() as tmp:
            page = export(db, Path(tmp))
            self.assertNotIn("test</script>", page.read_text())
            with (page.parent / "scenarios.csv").open(encoding="utf-8-sig") as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), len(TASKS))
            with (page.parent / "interactions.csv").open(encoding="utf-8-sig") as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 7)

    def test_first_attempt_denominators(self):
        runs = [{"task_id": tid, "status": status, "attempt": attempt, "result": None}
                for tid, attempt, status in [
                    ("A1",1,"FAIL"),("A1",2,"PASS"),("A1",3,"PASS"),("B1",1,"PASS"),
                    ("C1",1,"BLOCKED"),("D1",1,"INVALID"),("E1",1,"PLANNED")]]
        result = summarize(runs)
        self.assertEqual(result["strict"], .5)
        self.assertEqual(result["coverage_success"], .2)
        self.assertEqual(result["blocked_rate"], .2)
        self.assertEqual(result["triple_pass"], 0)


class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)

    def request(self, app, fields=None):
        body = urlencode(fields or {}).encode()
        env = {"PATH_INFO":app.path, "REQUEST_METHOD":"GET" if fields is None else "POST",
               "CONTENT_LENGTH":str(len(body)), "wsgi.input":io.BytesIO(body)}
        response = []
        html = b"".join(app(env, lambda status, headers: response.append(status))).decode()
        self.assertEqual(response, ["200 OK" if fields is None else "303 See Other"])
        return html

    def test_all_browser_tasks_from_forms(self):
        for tid, task in TASKS.items():
            with self.subTest(tid=tid):
                app = BrowserTrial(self.db, task, "agent", "test")
                html = self.request(app)
                self.assertNotIn("history_usd", html)
                self.assertNotIn("not_executed", html)
                script = reference(task)
                view = None
                while not app.result:
                    action = script.send(view)
                    self.assertIn('value="' + action["op"] + '"', html)
                    fields = {k:v if isinstance(v,str) else json.dumps(v) for k,v in action.items()}
                    fields["step"] = app.session.steps
                    self.request(app, fields)
                    # Back/refresh and duplicate form submissions must not execute the action twice.
                    self.request(app, fields)
                    html = self.request(app)
                    view = app.session.events[-1]["view"]
                self.assertEqual(app.result["status"], "PASS")
                self.assertIn("本轮已结束", html)
        for group in batches(self.db):
            self.assertEqual(replay(group["runs"][0])["status"], "PASS")

    def test_human_abandon(self):
        app = BrowserTrial(self.db, TASKS["H1"], "human", "participant-7")
        self.request(app)
        self.request(app, {"op":"abandon", "step":0})
        self.assertEqual(app.result["status"], "ABANDONED")
        self.assertEqual(replay(next(batches(self.db))["runs"][0])["status"], "ABANDONED")


if __name__ == "__main__":
    unittest.main()
