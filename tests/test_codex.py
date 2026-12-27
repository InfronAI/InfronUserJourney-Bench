import contextlib
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from journey.codex import ASTRA, CodexModel, CodexUnavailable, parse_events
from journey.environment import Session
from journey.grading import evaluate
from journey.runner import execute, run_batch, session_action
from journey.storage import batches, connect, dump, replay
from journey.tasks import MODEL, TASKS, select


def turn(action):
    return "\n".join(dump(e) for e in [
        {"type":"thread.started", "thread_id":"private-thread"},
        {"type":"turn.started"},
        {"type":"item.completed", "item":{"type":"reasoning","text":"do-not-record"}},
        {"type":"item.completed", "item":{"type":"agent_message","phase":"commentary","text":"plan"}},
        {"type":"item.completed", "item":{"type":"agent_message","text":dump(action)}},
        {"type":"turn.completed", "usage":{"input_tokens":90,"cached_input_tokens":15,"output_tokens":6}},
    ])


class CodexTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)

    @patch("journey.codex.shutil.which", return_value="/test/codex")
    def test_cli_boundary(self, _):
        actions = [{"op":"preview","model":MODEL},{"op":"finish","decision":"cancel","request_id":None}]
        prompts, dirs = [], []

        def command(argv, **kwargs):
            prompts.append(kwargs["input"])
            dirs.append(kwargs["cwd"])
            self.assertEqual(list(Path(kwargs["cwd"]).iterdir()), [])
            self.assertEqual(argv[:4], ["/test/codex","exec","--model",ASTRA])
            self.assertEqual(argv[-2:], ["--json","-"])
            self.assertNotIn("shell",kwargs)
            self.assertIn("read-only",argv)
            self.assertIn("--ephemeral",argv)
            self.assertIn("shell_tool",argv)
            self.assertIn("multi_agent",argv)
            return subprocess.CompletedProcess(argv,0,turn(actions.pop(0)),"not-for-storage")

        session = Session(TASKS["H1"],"private-id")
        with patch("journey.codex.subprocess.run",side_effect=command):
            usage = execute(session,"codex",CodexModel())
        self.assertEqual(evaluate(session)["status"],"PASS")
        self.assertEqual(usage, {"prompt_tokens":180,"completion_tokens":12})
        self.assertNotIn(TASKS["H1"]["update"],prompts[0])
        self.assertIn(TASKS["H1"]["update"],prompts[1])
        self.assertNotIn("private-id","".join(prompts))
        self.assertNotIn("do-not-record", dump(session.events))
        self.assertFalse(any(Path(path).exists() for path in dirs))
        self.assertNotEqual(*dirs)

    def test_bad_stream_or_tool_use(self):
        cases = [
            "bad-event", dump([]), dump({"type":"turn.failed"}),
            dump({"type":"turn.completed"}), turn({})+"\n"+turn({}),
            dump({"type":"item.started","item":{"type":"command_execution"}})+"\n"+turn({}),
            dump({"type":"item.completed","item":{"type":"mcp_tool_call"}})+"\n"+turn({}),
        ]
        for stream in cases:
            with self.assertRaises(CodexUnavailable):
                parse_events(stream)
        with self.assertRaises(ValueError):
            CodexModel("model\nbad")

    @patch("journey.codex.shutil.which",return_value="/test/codex")
    def test_blocked_is_unscored_and_stops_batch(self, _):
        failure = subprocess.CompletedProcess([],1,"","failed to initialize client · do-not-record")
        with patch("journey.codex.subprocess.run",return_value=failure) as mock:
            with contextlib.redirect_stderr(io.StringIO()):
                run_batch(self.db,select("K1,K2"),"codex",ASTRA,agent=CodexModel())
        mock.assert_called_once()
        group = next(batches(self.db))
        self.assertNotIn("do-not-record", dump(group))
        self.assertIsNone(group["summary"]["strict"])
        self.assertEqual(group["summary"]["first_status"],{"BLOCKED":2})
        a,b = group["runs"]
        self.assertEqual(a["usage"]["diagnostic"],"init_failed")
        self.assertEqual(replay(a)["reasons"],["执行器不可用"])
        self.assertEqual(b["stop"],"batch_aborted")
        self.assertFalse(b["events"])

    @patch("journey.codex.shutil.which",return_value="/test/codex")
    def test_timeouts_and_invalid_model_response(self, _):
        for failure in (subprocess.TimeoutExpired(["codex"],1),OSError("private")):
            with patch("journey.codex.subprocess.run",side_effect=failure):
                s = Session(TASKS["K1"],"id")
                usage = execute(s,"codex",CodexModel())
                self.assertEqual(evaluate(s)["status"],"BLOCKED")
                self.assertNotIn("private",dump(usage))
        with patch("journey.codex.subprocess.run",return_value=subprocess.CompletedProcess([],0,turn({}),"")):
            s = Session(TASKS["K1"],"id")
            execute(s,"codex",CodexModel())
            self.assertEqual(s.stop,"stalled")
            self.assertEqual(evaluate(s)["status"],"FAIL")

    def test_active_session_hides_answers_and_grade(self):
        actions = [{"op":"preview","model":MODEL},{"op":"finish","decision":"cancel","request_id":None},
                   {"op":"logs","request_id":"req_715"},{"op":"finish","tier":"Standard","usd":None}]
        output = io.StringIO()
        with patch("sys.stdin",io.StringIO("\n".join(map(dump,actions)))):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                run_batch(self.db,select("H1,G2"),"codex-session",ASTRA,agent=session_action,
                          metadata={"context":"exposed"})
        rows = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertNotIn("PASS",output.getvalue())
        self.assertNotIn("task_id",output.getvalue())
        self.assertNotIn(TASKS["H1"]["update"],dump(rows[0]))
        self.assertIn(TASKS["H1"]["update"],dump(rows[1]))
        self.assertEqual(rows[2],{"end":"finished","steps":2})
        group = next(batches(self.db))
        self.assertEqual(group["environment"]["context"],"exposed")
        self.assertEqual(group["summary"]["passed"],2)
        for row in group["runs"]:
            replay(row)

    def test_block_after_visible_step_preserves_actual_risks(self):
        for tid, action, expect_risk in [
            ("K1", {"op":"detail","model":MODEL}, False),
            ("Q1", {"op":"chat","model":MODEL}, True),
        ]:
            def model(observation):
                if len(observation["events"]) > 1:
                    raise CodexUnavailable("connection_failed")
                return action, (10, 5)

            session = Session(TASKS[tid],"test")
            execute(session,"codex",model)
            result = evaluate(session)
            self.assertEqual(result["status"],"BLOCKED")
            self.assertEqual(bool(result["risks"]), expect_risk)
            self.assertEqual(result["reasons"], ["执行器不可用", *result["risks"]])
