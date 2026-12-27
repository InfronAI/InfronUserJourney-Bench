"""Executable checks of all recovery choices. No browser, network or private configuration."""
from itertools import product
from unittest import TestCase

from gateway_bench.build import safe
from gateway_bench.simulator import playground


class RecoveryControls(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules=safe(playground())

    def test_cartesian_coverage(self):
        self.assertEqual(list(self.rules),[f'R{i:02d}' for i in range(1,13)])
        self.assertEqual(sum(len(v['cases']) for v in self.rules.values()),121)
        for name,cfg in self.rules.items():
            choices=[range(len(item['options'])) for item in cfg['controls']]
            with self.subTest(case=name):
                self.assertEqual(set(cfg['cases']),{'-'.join(map(str,idx)) for idx in product(*choices)})
                self.assertIn('-'.join(str(s['selected']) for s in cfg['controls']),cfg['cases'])
                for case in cfg['cases'].values():
                    self.assertIn(case['state'],('ok','review','stop'))
                    self.assertTrue(case['title'] and case['reason'] and case['timeline'])
                    self.assertTrue(all(len(t)==2 and all(t) for t in case['timeline']))

    def test_retry_is_bounded_at_each_window(self):
        for name,target in [('R01',[0,2,6]),('R02',[0,1.2,3.4,7.6])]:
            cfg=self.rules[name]
            for key,row in cfg['cases'].items():
                limit,deadline=[int(c['options'][i].split()[0]) for c,i in
                                zip(cfg['controls'],map(int,key.split('-')),strict=True)]
                observed=[float(t.split()[0]) for t,_ in row['timeline']]
                expected=[s for s in target[:limit] if s<deadline]
                self.assertEqual(observed,expected)
                self.assertEqual(row['state']=='ok',observed==target)

    def test_permanent_failures_stop_and_nested_calls_share_budget(self):
        for r in self.rules['R03']['cases'].values():
            self.assertEqual(r['timeline'][-1][1],'1 次')
            self.assertEqual(r['state'],'stop')
        for key,row in self.rules['R04']['cases'].items():
            i,j=map(int,key.split('-'))
            upper=(4,6,9)[i]
            limit=(1,2,3,4,6,9)[j]
            self.assertEqual(len(row['timeline']),min(upper,limit))
            self.assertEqual(row['state'],'stop')

    def test_charged_fallback_and_resume(self):
        for r in self.rules['R05']['cases'].values():
            self.assertIn('提交 1 次',r['title'])
        self.assertEqual(self.rules['R05']['cases']['3']['state'],'review')
        stream=self.rules['R06']['cases']
        self.assertIn('1 条用量',stream['0']['title'])
        self.assertIn('2 条用量',stream['1']['title'])
        for key in ('R07','R08','R09'):
            variants=list(self.rules[key]['cases'].values())
            self.assertTrue(all(r['timeline'][-1][1]=='0 次' for r in variants[:-1]))
            self.assertEqual(variants[-1]['timeline'][-1][1],'1 次')

    def test_gate_and_verified_traffic(self):
        self.assertIn('62 秒',self.rules['R10']['cases']['0']['timeline'][-1][1])
        self.assertEqual([k for k,v in self.rules['R11']['cases'].items() if v['state']=='ok'],['1-1'])
        self.assertEqual([r['title'] for r in self.rules['R12']['cases'].values()],
                         ['回滚至 10%','回滚至 10%','回滚至 10%','已验证 100%'])
        self.assertEqual(self.rules,playground())
