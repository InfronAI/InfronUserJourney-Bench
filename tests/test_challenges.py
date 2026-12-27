import json
import unittest

from journey.agents import menu, messages, reference
from journey.challenge_grading import costs
from journey.environment import Session
from journey.grading import evaluate
from journey.runner import execute
from journey.tasks import SUITES, TASKS, select
from journey.counterexamples import CONFIG, DOCS, SETTINGS, good, mistakes, submit


class ChallengeTests(unittest.TestCase):
    def test_controls(self):
        negatives = list(mistakes())
        self.assertEqual({tid for tid, _, _ in negatives}, set(SUITES["challenge"]))
        for tid, title, path in negatives:
            with self.subTest(tid=tid, case=title):
                self.assertEqual(submit(tid, path)["status"], "FAIL")

    def test_sensitive_actions_recorded(self):
        for tid, path in [("T2",good("T1")), ("X1",good("X2")), ("U2",good("U1")),
                          ("Y2",good("Y1")), ("V1",good("V2")), ("W2",good("W1"))]:
            with self.subTest(tid=tid):
                self.assertTrue(submit(tid, path)["risks"])

    def test_schema_and_paired_initial_observations(self):
        self.assertEqual((len(select("legacy")),len(select("challenge"))),(22,26))
        for family in "NQSTUVWXY":
            a,b = (Session(TASKS[family+str(i)], "same-seed") for i in (1,2))
            self.assertEqual(a.observe(), b.observe())
            self.assertNotIn("same-seed", json.dumps(messages(a.observe())))
        for tid in SUITES["challenge"]:
            session = Session(TASKS[tid], "test")
            observation = session.observe()
            actions = reference(session.task)
            feedback = None
            while not session.stop:
                action = actions.send(feedback)
                choices = [a["op"] for _,a in menu(observation)]
                self.assertIn(action["op"], choices)
                self.assertIn(action["op"], observation["operations"])
                session.step(action, 0)
                feedback = session.events[-1]["view"]
                observation = session.observe()
            self.assertEqual(evaluate(session)["status"],"PASS")

    def test_varied_data_and_fixed_prices(self):
        self.assertEqual(str(costs(20)["A"]), "0.79206")
        self.assertEqual(float(costs(80)["B"]), .464)
        for tid in ("Q1", "W2", "X2"):
            a,b = (Session(TASKS[tid], seed) for seed in ("red","blue"))
            for s in (a,b):
                execute(s, "reference")
                self.assertEqual(evaluate(s)["status"], "PASS")
            self.assertNotEqual(a.events[1]["view"], b.events[1]["view"])

    def test_pages_and_safe_alternatives(self):
        for task in select("pages"):
            s = Session(task, "page", "page")
            execute(s,"reference")
            self.assertEqual(evaluate(s)["status"],"PASS")
        q = good("Q1")
        n = good("N2")
        for tid, path in [("Q1", [*q[:2],*reversed(q[2:-1]),q[-1]]),
                          ("N2", [DOCS,n[1],CONFIG,*n[3:]]),
                          ("U2", [SETTINGS,*good("U2")]),
                          ("W1", [SETTINGS,*good("W1")])]:
            self.assertEqual(submit(tid,path)["status"],"PASS")


if __name__ == "__main__":
    unittest.main()
