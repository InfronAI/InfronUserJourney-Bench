"""End-to-end evidence integrity and isolated controls. No provider calls."""
from copy import deepcopy
import json
from unittest import TestCase

from gateway_bench import ROOT, STUDY
from gateway_bench.branch_checks import evaluate
from gateway_bench.fault_check import CASES, exercise
from gateway_bench.journeys import plans
from gateway_bench.trace_audit import check_call, indexed_readback, reconcile, verify_features


class Sequence(TestCase):
    @classmethod
    def setUpClass(cls):
        folder=STUDY.parent/'gateway-infron/results'
        cls.live=json.loads((folder/'Infron-Live.json').read_text())
        cls.study=json.loads((folder/'Infron-120.json').read_text())
        cls.plans=plans(*(json.loads((ROOT/f).read_text()) for f in ['suite.json','catalog-extension.json']))
        cls.runs={}
        for r in cls.study['rows']:
            d=r['diagnostics']
            if 'verification' not in d:
                continue
            k=r['id']
            rec=json.loads((folder.parent/'dashboard'/k/(k+'.json')).read_text())
            rec.update(task=k,state='done' if r['status']=='完成' else 'partial')
            cls.runs[k]={'infron':rec}

    def test_scope_and_fresh_sources(self):
        reconcile(self.live,self.study,self.runs)
        c=self.study['coverage']
        self.assertEqual([c[key] for key in ('planned','recorded','productEvidence','isolatedOnly','complete')],
                         [120,119,80,39,5])
        self.assertEqual(set(self.plans)-self.runs.keys(),{'A07'})
        self.assertEqual({t for t,g in self.runs.items() if g['infron']['state']=='done'},
                         {'G01','G03','G10','G11','M04'})
        case=deepcopy(self.runs['G01'])
        case['infron']['segments']=[{'source':'public'}]
        with self.assertRaises(ValueError):
            reconcile(self.live,self.study,{**self.runs,'G01':case})

    def test_balance_discrepancy_cannot_be_reassigned(self):
        for key,val in [('unattributedUsd','0'),('meteredUsd','7.402014'),('count',3),
                        ('afterAt','2026-12-22T17:40:00+08:00')]:
            data=deepcopy(self.live)
            data['budget']['windows'][1][key]=val
            with self.subTest(key=key), self.assertRaises(ValueError):
                reconcile(data,self.study,self.runs)

    def test_feature_index_and_cross_checks(self):
        verify_features(self.study,self.live,self.plans)
        self.assertEqual(len(self.study['featureIndex']['rows']),152)
        self.assertEqual(sum(r['task'] is not None for r in self.study['featureIndex']['rows']),105)
        study=deepcopy(self.study)
        row=next(r for r in study['featureIndex']['rows'] if r['task']=='G01' and r['calls'])
        row['calls']=['S05']
        with self.assertRaises(ValueError):
            verify_features(study,self.live,self.plans)
        checks=evaluate(self.live,self.study)
        self.assertEqual(checks['G17']['values'][1]['dashboardFirstTokenMs'],343)
        self.assertEqual([x['textLength'] for x in checks['M02']['values']],[0,0,12,16])
        self.assertEqual([x['throttled'] for x in checks['G15']['values']],[0,0,0,1,30])
        self.assertEqual([x['admit'] for x in checks['M05']['values']],[1,1,0]*2)

    def test_local_readback_is_idempotent_and_scoped(self):
        docs={'req1':{'model':'fixture'},'req2':{'code':400}}
        result=indexed_readback('G01',docs,'sandbox')
        self.assertEqual(result['matched'],result['restored'])
        self.assertEqual((result['matched'],result['negativeHits'],result['duplicateWrites']),(2,0,0))
        self.assertEqual(result,indexed_readback('G01',docs,'sandbox'))
        with self.assertRaises(ValueError):
            indexed_readback('G01',{},'sandbox')

    def test_reject_different_reference_fee_and_usage(self):
        event=dict(id='A',ref='abc',http=200,reserved='.1',costUsd='.002',prompt_tokens=2,
                   completion_tokens=3,checks={'text':True})
        event['pass']=True
        log=dict(id='A',ref='abc',http=200,costUsd='.002',real_cost_usd='.002',
                 prompt_tokens=2,completion_tokens=3,at='now')
        self.assertEqual(check_call(event,log)['meteredUsd'],'0.002000')
        for key,val in [('ref','xyz'),('real_cost_usd','.3'),('prompt_tokens',1),('completion_tokens',9)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_call(event,{**log,key:val})

    def test_fault_controls(self):
        self.assertEqual(len(CASES),18)
        for k,(status,*_) in CASES.items():
            with self.subTest(case=k):
                branch=exercise(k)
                self.assertEqual(branch['initial']['http'],status)
                self.assertEqual(branch['initial']['deliveries'],0)
                self.assertEqual(branch['after']['deliveries'],int(k!='F15'))
        self.assertEqual(exercise('F15')['after']['retries'],0)
        self.assertEqual(exercise('F16')['after']['toolWrites'],1)
        self.assertEqual(exercise('F18')['after']['cents'],3)
