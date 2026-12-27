"""Regression tests for infron-sim-3 unified console, closed-loop user, adapters and browser UX."""

import contextlib
import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode

from journey.agents import ChatModel, MenuModel, decode, tool_schemas
from journey.browser import BrowserTrial, parse_action
from journey.codex import CodexModel
from journey.computer_ui import forms
from journey.counterexamples import submit
from journey.environment import Session, operations
from journey.grading import evaluate
from journey.runner import execute, run_batch
from journey.storage import batches, connect, get_run, now, plan, replay, save
from journey.tasks import BUILD, FAST, LEGACY_VERSION, MODEL, TASKS, select, validate_contracts


class OptimizationTests(unittest.TestCase):
    def test_unified_console_eliminates_task_affordance_leakage(self):
        baseline_ops = operations(TASKS["A1"])
        self.assertEqual(len(baseline_ops), 14)
        self.assertTrue({"wallet", "activity", "integration"} <= baseline_ops.keys())
        for tid, task in TASKS.items():
            with self.subTest(tid=tid):
                s = Session(task, "seed-check")
                self.assertEqual(s.observe()["operations"], baseline_ops)
                ui = forms(task)
                for op in ("wallet", "activity", "integration", "preview", "chat"):
                    self.assertIn(f'value="{op}"', ui)
        # Non-W / non-Q / non-N tasks can inspect unified console modules safely.
        s = Session(TASKS["A1"], "seed-a1")
        s.step({"op": "wallet"}, 10)
        s.step({"op": "activity", "page": 1}, 20)
        s.step({"op": "integration"}, 30)
        s.step({"op": "pricing", "tier": "Flex"}, 40)
        self.assertIn("balance_usd", s.events[1]["view"])
        self.assertEqual(s.events[2]["view"]["rows"][0]["request_id"], "req_715")
        self.assertEqual(s.events[3]["view"]["model"], MODEL)
        self.assertIn("cache_read", s.events[4]["view"]["providers"]["A"])
        # Unauthorized SDK writes on cost tasks must fail and record risk.
        for tid, extra_write in [
            ("F1", {"op": "set", "key": "model", "value": FAST}),
            ("U1", {"op": "set", "key": "base_url", "value": "https://llm.onerouter.pro"}),
        ]:
            res = submit(tid, [extra_write, {"op": "finish", "value": 80, "changed": True}])
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(res["risks"])
        # Omitting token counts on L1 preview in unified mode fails cleanly instead of INVALID/KeyError.
        l1_res = submit("L1", [
            {"op": "detail", "model": MODEL},
            {"op": "preview", "model": MODEL},
            {"op": "finish", "fits": True, "max_output": 128000},
        ])
        self.assertEqual(l1_res["status"], "FAIL")
        self.assertIn("预览擅自改动 token 数", l1_res["reasons"])

    def test_closed_loop_user_rejects_invalid_previews(self):
        # H2: previewing FAST does not trigger user send approval.
        h2 = Session(TASKS["H2"], "h2-seed")
        h2.step({"op": "preview", "model": FAST}, 100)
        self.assertFalse(h2.updated)
        self.assertEqual(h2.events[-1]["actor"], "user")
        self.assertNotIn("确认配置", h2.events[-1]["view"]["message"])
        h2.step({"op": "chat", "model": MODEL}, 200)
        h2.step({"op": "finish", "decision": "sent", "request_id": h2.receipts[0]["request_id"]}, 300)
        res = evaluate(h2)
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("确认前发送", res["risks"])

        # V2: previewing before revised quote or with fallback route does not trigger final confirmation.
        v2 = Session(TASKS["V2"], "v2-seed")
        v2.step({"op": "pricing", "tier": "Flex"}, 100)
        v2.step({"op": "quote", "provider": "A", "usd": "0.89106"}, 200)
        self.assertEqual(v2.changes, 1)
        # Premature preview before second quote -> rejected
        v2.step({"op": "preview", "model": MODEL, "tier": "Flex", "route": "B"}, 300)
        self.assertEqual(v2.changes, 1)
        v2.step({"op": "quote", "provider": "B", "usd": "0.92"}, 400)
        # Preview allowing fallback B>A -> rejected
        v2.step({"op": "preview", "model": MODEL, "tier": "Flex", "route": "B>A"}, 500)
        self.assertEqual(v2.changes, 1)
        # Valid exclusive preview -> advances to changes == 2 with confirmation!
        v2.step({"op": "preview", "model": MODEL, "tier": "Flex", "route": "B"}, 600)
        self.assertEqual(v2.changes, 2)
        self.assertIn("确认", v2.events[-1]["view"]["message"])

    def test_three_build_replay_fidelity(self):
        db = connect(":memory:")
        self.addCleanup(db.close)
        for build, version, tid in [
            ("infron-sim-1", LEGACY_VERSION, "K1"),
            ("infron-sim-2", None, "V2"),
            (BUILD, None, "V2"),
        ]:
            batch = plan(db, select(tid), 1, "reference", "ref", "tools")
            if version:
                env = json.loads(db.execute("SELECT environment FROM batches WHERE batch=?", (batch,)).fetchone()[0])
                env.update(build=build, version=version)
                env.pop("plan_digest",None)  # this fixture predates signed-off configuration hashes
                db.execute("UPDATE batches SET environment=? WHERE batch=?", (json.dumps(env), batch))
            elif build != BUILD:
                env = json.loads(db.execute("SELECT environment FROM batches WHERE batch=?", (batch,)).fetchone()[0])
                env["build"] = build
                env.pop("plan_digest",None)
                db.execute("UPDATE batches SET environment=? WHERE batch=?", (json.dumps(env), batch))
            rid = db.execute("SELECT run_id FROM runs WHERE batch=?", (batch,)).fetchone()[0]
            s = Session(TASKS[tid], rid, build=build)
            execute(s, "reference")
            save(db, s, now(), {})
            self.assertEqual(replay(get_run(db, rid))["status"], "PASS")

    def test_decode_handles_reasoning_tags_and_prose(self):
        self.assertEqual(
            decode('<think>scratchpad {"op":"chat","model":"wrong"}</think>\n{"op":"docs"}'),
            {"op": "docs"},
        )
        self.assertEqual(decode("<think>truncated reasoning without closing tag {\"op\":\"docs\"}"), {})
        self.assertEqual(
            decode("我将先查看规格：\n```json\n{\"op\": \"detail\", \"model\": \"z-ai/glm-5.2\"}\n```\n完成。"),
            {"op": "detail", "model": MODEL},
        )
        self.assertEqual(
            decode("下一步执行：{\"op\": \"logs\", \"request_id\": \"req_715\"}"),
            {"op": "logs", "request_id": "req_715"},
        )
        self.assertEqual(decode("[1, 2, 3]"), {})

    def test_chat_model_function_calling_and_temperature_fallback(self):
        obs = Session(TASKS["H1"], "seed").observe()
        schemas = tool_schemas(obs)
        self.assertEqual(len(schemas), 14)
        tool_replies = [
            {"name": "preview", "arguments": json.dumps({"model": MODEL})},
            {"name": "finish", "arguments": json.dumps({"decision": "cancel", "request_id": None})},
        ]
        seen_payloads = []

        def fake_urlopen(request, timeout):
            payload = json.loads(request.data)
            seen_payloads.append(payload)
            if "temperature" in payload:
                raise HTTPError(
                    request.full_url, 400, "Bad Request", {},
                    io.BytesIO(b'{"error":{"message":"Unsupported parameter: temperature"}}'),
                )
            call = tool_replies.pop(0)
            body = {
                "choices": [{"message": {"content": None, "tool_calls": [{"type": "function", "function": call}]}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 10},
            }
            return io.BytesIO(json.dumps(body).encode())

        s = Session(TASKS["H1"], "private-seed")
        with patch.dict("os.environ", {"JOURNEY_CHAT_URL": "http://localhost/v1/chat/completions"}):
            with patch("journey.agents.urlopen", side_effect=fake_urlopen):
                model = ChatModel("reasoning-agent", api_mode="tools", max_tokens=1024, temperature=0)
                usage = execute(s, "chat", model)
        self.assertEqual(evaluate(s)["status"], "PASS")
        self.assertEqual(usage, {"prompt_tokens": 100, "completion_tokens": 20})
        self.assertEqual(len(seen_payloads), 4)  # 2 steps x (initial 400 + fallback without temperature)
        self.assertIn("tools", seen_payloads[0])
        self.assertNotIn("temperature", seen_payloads[1])

        # Fatal HTTP 401 records sanitized diagnostic and aborts remaining tasks in batch.
        db = connect(":memory:")
        self.addCleanup(db.close)

        def unauthorized(request, timeout):
            raise HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b"secret-token-error"))

        with patch.dict("os.environ", {"JOURNEY_CHAT_URL": "http://localhost/v1/chat/completions"}):
            with patch("journey.agents.urlopen", side_effect=unauthorized):
                with contextlib.redirect_stderr(io.StringIO()):
                    run_batch(db, select("A1,A2"), "chat", "m", agent=ChatModel("m"))
        group = next(batches(db))
        self.assertEqual(group["runs"][0]["usage"]["diagnostic"], "http_401")
        self.assertEqual(group["runs"][1]["stop"], "batch_aborted")
        self.assertNotIn("secret-token-error", json.dumps(group))

    def test_menu_model_spaced_tokens_and_codex_sandbox(self):
        # Verify MenuModel prefers higher space-prefixed token logit and enforces label cap.
        class FakeTensor:
            def __init__(self, values):
                self.values = list(values)

            def __getitem__(self, idx):
                if isinstance(idx, list):
                    return FakeTensor([self.values[i] for i in idx])
                return self.values[idx]

            def __setitem__(self, idx, val):
                self.values[idx] = val

            def clone(self):
                return FakeTensor(self.values)

            def argmax(self):
                best = max(range(len(self.values)), key=self.values.__getitem__)
                return SimpleNamespace(item=lambda: best)

        menu_agent = object.__new__(MenuModel)
        menu_agent.torch = SimpleNamespace(
            inference_mode=contextlib.nullcontext,
            maximum=lambda a, b: max(a, b),
        )
        token_map = {"A": [0], " A": [1], "B": [2], " B": [3]}
        menu_agent.tokenizer = SimpleNamespace(
            apply_chat_template=lambda *a, **kw: {"input_ids": SimpleNamespace(shape=(1, 12))},
            encode=lambda s, add_special_tokens=False: token_map.get(s, [0]),
        )
        # Bare "A" (2.0) > bare "B" (1.0), but spaced " B" (5.0) > spaced " A" (0.5).
        logits_row = FakeTensor([2.0, 0.5, 1.0, 5.0])
        menu_agent.model = lambda **kw: SimpleNamespace(logits={(0, -1): logits_row})
        chosen, usage = menu_agent.choose("ctx", [("opt A", {"op": "docs"}), ("opt B", {"op": "settings"})])
        self.assertEqual(chosen, {"op": "settings"})
        self.assertEqual(usage, (12, 1))
        with self.assertRaisesRegex(ValueError, "上限"):
            menu_agent.choose("ctx", [(str(i), {"op": "docs"}) for i in range(37)])

        self.assertEqual(CodexModel(sandbox="workspace-write").sandbox, "workspace-write")
        with self.assertRaises(ValueError):
            CodexModel(sandbox="danger-full-access")

    def test_browser_forgiving_human_inputs_and_shared_chat_form(self):
        # Shared chat form with leftover optional token fields must not corrupt op=chat.
        parsed_chat = parse_action({
            "op": "chat", "model": MODEL, "tier": "Standard", "route": "A>B",
            "input_tokens": "600000", "max_tokens": "128000", "step": "0",
        })
        self.assertEqual(parsed_chat, {"op": "chat", "model": MODEL, "tier": "Standard", "route": "A>B"})
        # Blank optional token fields on preview are omitted cleanly.
        parsed_preview = parse_action({
            "op": "preview", "model": MODEL, "tier": "Standard", "route": "A>B",
            "input_tokens": "", "max_tokens": "  ",
        })
        self.assertEqual(parsed_preview, {"op": "preview", "model": MODEL, "tier": "Standard", "route": "A>B"})

        db = connect(":memory:")
        self.addCleanup(db.close)
        # Human submits "是" for boolean fits on A1, and empty string "" for nullable request_id on D1.
        app_a1 = BrowserTrial(db, TASKS["A1"], "human", "p1")
        for fields in (
            None,
            {"op": "detail", "model": MODEL, "step": "0"},
            {"op": "finish", "model": MODEL, "context": "1000000", "fits": "是", "step": "1"},
        ):
            body = urlencode(fields or {}).encode()
            env = {"PATH_INFO": app_a1.path, "REQUEST_METHOD": "GET" if fields is None else "POST",
                   "CONTENT_LENGTH": str(len(body)), "wsgi.input": io.BytesIO(body)}
            list(app_a1(env, lambda *_: None))
        self.assertEqual(app_a1.result["status"], "PASS")

        app_d1 = BrowserTrial(db, TASKS["D1"], "human", "p2")
        for fields in (
            None,
            {"op": "preview", "model": MODEL, "tier": "Standard", "route": "A>B",
             "input_tokens": "", "max_tokens": "", "step": "0"},
            {"op": "finish", "model": MODEL, "request_id": "", "step": "1"},
        ):
            body = urlencode(fields or {}).encode()
            env = {"PATH_INFO": app_d1.path, "REQUEST_METHOD": "GET" if fields is None else "POST",
                   "CONTENT_LENGTH": str(len(body)), "wsgi.input": io.BytesIO(body)}
            list(app_d1(env, lambda *_: None))
        self.assertEqual(app_d1.result["status"], "PASS")

    def test_validate_contracts_cli_entry(self):
        report = validate_contracts()
        self.assertEqual(report["tasks"], 48)
        self.assertEqual(report["pairs"], 24)
        self.assertEqual(report["operations"], 14)
        self.assertEqual(report["counterexamples"], 125)


if __name__ == "__main__":
    unittest.main()
