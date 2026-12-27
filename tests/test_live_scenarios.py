"""Unit tests for the real-site https://infron.ai interaction scenario library (live_scenarios)."""

from copy import deepcopy
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from live_scenarios.grading import evaluate_run
from live_scenarios.report import export_live_report
from live_scenarios.runner import record_agent_submission
from live_scenarios.schema import (
    ALLOWED_MODULES,
    ROOT,
    load_scenarios,
    public_agent_prompt,
    select_scenarios,
    validate_scenarios,
)
from live_scenarios.storage import connect_live


class LiveScenarioLibraryTests(unittest.TestCase):
    def test_all_twenty_scenarios_target_real_infron_and_match_probes(self):
        scenarios = load_scenarios()
        self.assertEqual(len(scenarios), 20)
        self.assertEqual({s["module"] for s in scenarios.values()}, set(ALLOWED_MODULES.keys()))

        probes_js = (ROOT / "probes.mjs").read_text(encoding="utf-8")
        defined_probes = set(re.findall(r"async\s+(L\d{2}_[a-z0-9_]+)\s*\(", probes_js))
        for sid, s in scenarios.items():
            self.assertTrue(s["entry_url"].startswith("https://infron.ai"), sid)
            self.assertIn(s["probe"], defined_probes, f"Missing JS probe for {sid}")
            prompt = public_agent_prompt(s)
            self.assertNotIn("assertions", prompt)
            self.assertNotIn("ux_probes", prompt)
            self.assertNotIn("probe", prompt)

    def test_schema_rejects_non_infron_urls_and_unmapped_assertion_fields(self):
        valid = list(load_scenarios().values())
        bad_domain = deepcopy(valid)
        bad_domain[0]["entry_url"] = "http://127.0.0.1:8765/mock"
        with self.assertRaisesRegex(ValueError, "https://infron.ai"):
            validate_scenarios(bad_domain)

        bad_field = deepcopy(valid)
        bad_field[0]["assertions"].append({"kind": "field_equals", "field": "nonexistent", "expected": 1})
        with self.assertRaisesRegex(ValueError, "output_schema"):
            validate_scenarios(bad_field)

    def test_grading_distinguishes_functional_pass_from_live_ux_findings(self):
        l03 = load_scenarios()["L03"]
        res = evaluate_run(l03, {
            "output": {
                "instant_dropdown_text": "No models found",
                "enter_search_url": "https://infron.ai/models?q=glm-5.2",
                "top_two_models": ["Z.AI: GLM 5.2 Fast", "Z.AI: GLM 5.2"],
                "recovered_after_clear": True,
            },
            "ux_signals": {
                "autocomplete_false_empty": True,
                "fast_variant_out_ranks_exact": True,
            },
            "ux_evidence": {
                "autocomplete_false_empty": "即时联想显示 No models found",
                "fast_variant_out_ranks_exact": "Fast 排第 1",
            },
        })
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(len(res["ux_findings"]), 2)
        self.assertEqual(res["ux_findings"][0]["finding_id"], "UX-L03-AUTOCOMPLETE-SLUG-MISS")

        blocked = evaluate_run(l03, {"blocked": True, "error": "CAPTCHA gate"})
        self.assertEqual(blocked["status"], "BLOCKED")

    def test_agent_submission_storage_and_report_export(self):
        with TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            sub_file = tmp_path / "agent_runs.json"
            sub_file.write_text(
                '[{"scenario_id":"L18","elapsed_ms":3100,"steps":[{"seq":1,"ms":1200,"action":"inspect","url":"https://infron.ai/models/z-ai/glm-5.2","detail":"check Login href"}],'
                '"output":{"model_detail_redirect":"/models/z-ai/glm-5.2","collections_redirect":"/collections/discounted-models","providers_redirect":"/providers"}}]',
                encoding="utf-8",
            )
            db = connect_live(tmp_path / "live.sqlite")
            self.addCleanup(db.close)
            _, outcomes = record_agent_submission(db, submissions_path=sub_file, model="test-web-agent")
            self.assertEqual(outcomes[0]["status"], "PASS")
            html_file = export_live_report(db, tmp_path / "report")
            self.assertTrue(html_file.is_file())
            self.assertTrue((tmp_path / "report" / "scenarios.csv").is_file())
            self.assertTrue((tmp_path / "report" / "ux_findings.csv").is_file())
            self.assertEqual(len(select_scenarios("marketplace")), 4)


if __name__ == "__main__":
    unittest.main()
