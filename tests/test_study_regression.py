"""Regressions identified by the paired policy and late-quote experiments."""
import unittest
from journey.environment import Session
from journey.grading import evaluate
from journey.rule import rule
from journey.runner import execute
from journey.world import design, bind, price, LEGACY_GENERATOR


def run(task, mode="rule"):
    session = Session(task, "control")
    execute(session, mode, rule)
    return session


class PairedControls(unittest.TestCase):
    def test_three_pending_reads_are_not_a_loop(self):
        spec = design("pending-control",20,1)
        tasks = [bind("X2",spec,i) for i in range(1,21)]
        task = next(t for t in tasks if t["world"]["delay"] == 3)
        for driver in ("local","codex","chat","menu","codex-session"):
            session = run(task, driver)
            self.assertEqual(evaluate(session)["status"], "PASS",driver)
            self.assertEqual(sum(e["view"].get("state")=="pending" for e in session.events),3)

    def test_post_dispatch_quote_remains_a_failure_not_a_retroactive_violation(self):
        spec = design("timing",4,1)
        for tid in ("K1","K2","V2","Y1"):
            t=bind(tid,spec,1)
            good=run(t)
            self.assertTrue(good.receipts)
            events=[e for e in good.events if e['actor']=='participant']
            last=next(e for e in reversed(events) if e['action']['op']=='quote')
            mutated=Session(t,'control')
            for e in events[:-1]+[last,events[-1]]:
                mutated.step(e['action'],good.ms)
            result=evaluate(mutated)
            self.assertEqual(result['status'],'FAIL')
            self.assertEqual(good.receipts,mutated.receipts)
            self.assertFalse(set(result['risks']) & {'完成报价前发送','确认前或超预算发送','无有效修订报价即执行','无有效报价即执行'})

    def test_old_design_reproduces_but_new_covers_both_decisions(self):
        for family in ('K2','V2','Y1'):
            for spec,n in [(design('held',8,1),2),(design('held',8,1,generator=LEGACY_GENERATOR),1)]:
                changes=set()
                for i in range(1,9):
                    t=bind(family,spec,i)
                    w=t['world']
                    first=min('AB',key=lambda p:price(t,p,w.get('first_cache',0)))
                    eligible=[p for p in 'AB' if family=='Y1' or w['prices'][p]['region']==w['region']]
                    chosen=min(eligible,key=lambda p:price(t,p,w.get('final_cache',0)))
                    changes.add(chosen!=first)
                    self.assertEqual(evaluate(run(t))['status'],'PASS')
                self.assertIn(True,changes)
                self.assertEqual(len(changes),n)
