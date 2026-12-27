"""Regression checks for QA design, original measured evidence and participant separation."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
import json
from unittest import TestCase

from gateway_bench import ROOT,STUDY
from gateway_bench.journeys import AREAS,METHODS,link_observations,participant_brief,plans
from gateway_bench.protocol import content,load


class Journeys(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=json.loads(load(ROOT/'suite.json'))
        cls.extra=json.loads(load(ROOT/'catalog-extension.json'))
        cls.source=json.loads(load(ROOT/'journeys.json'))
        cls.designs=plans(cls.base,cls.extra)
        folder=STUDY.parent/'gateway-infron/results'
        cls.live=json.loads(load(folder/'Infron-Live.json'))
        cls.study=json.loads(load(folder/'Infron-120.json'))

    def test_task_specific_work_and_controls(self):
        self.assertEqual(len(self.designs),120)
        self.assertEqual(len({p['story'] for p in self.designs.values()}),27)
        self.assertEqual({p['area'] for p in self.designs.values()},set(AREAS.values()))
        self.assertEqual({p['technique'] for p in self.designs.values()},set(METHODS.values()))
        for k,p in self.designs.items():
            self.assertEqual(len(p['steps']),7)
            self.assertEqual(sum(len(step['actions']) for step in p['steps']),17)
            self.assertIn(p['console'],p['steps'][3]['actions'][0])
            self.assertTrue(p['join'] and p['feature'])
            self.assertEqual(p['steps'][3]['name'],'后台核验')
            self.assertRegex(p['steps'][5]['action'],r'[0-9]')
            if k.startswith('R'):
                self.assertEqual(p['mode'],'本地演练')
            brief=content(participant_brief(p))
            for s in p['steps'][1:6]:
                self.assertNotIn(s['action'],brief)
        for i in range(1,5):
            self.assertEqual(len({p['steps'][i]['action'] for p in self.designs.values()}),120)

    def test_drift_and_sensitive_notes_rejected(self):
        for field,value in [('area','unrecognized'),('variant',''),('target','很好'),
                            ('normal','person@example.com'),('check',self.source['cases']['G02']['check'])]:
            data=deepcopy(self.source)
            data['cases']['G01'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):
                plans(self.base,self.extra,data)

    def test_counts_and_actual_limits(self):
        evidence=link_observations(self.live,self.study,{'G32':{'infron':{'measurements':True}}},self.designs)
        self.assertNotIn('G32',evidence['controls'])
        self.assertIn('Q01',evidence['byTask']['G01']['ids'])
        calls=evidence['receipts']
        self.assertEqual(set(calls),{i for t in evidence['byTask'].values() for i in t['ids']})
        c=Counter(r['status'] for r in calls.values())
        self.assertEqual(c,self.live['totals']['status'])
        self.assertEqual(calls['R02']['http'],200)
        self.assertEqual(calls['R02']['status'],'判据未满足')
        self.assertEqual(calls['R02']['textLength'],0)
        self.assertEqual(calls['R02']['reasoning_tokens'],512)
        self.assertEqual(calls['W03']['answer'],'2027-01-06 已确认')
        for tid,row in evidence['byTask'].items():
            group=[calls[x] for x in row['ids']]
            self.assertEqual(row['passed'],sum(r['status']=='通过' for r in group))
            self.assertEqual(Decimal(row['costUsd']),sum(Decimal(r['costUsd']) for r in group))
            self.assertEqual(row['matched'],len(group))

    def test_reject_duplicate_calls_wrong_bills_and_fake_passes(self):
        for kind in ('duplicate','fee','verdict','scope'):
            data=deepcopy(self.live)
            if kind=='duplicate':
                data['rows'].append(data['rows'][0])
            if kind=='fee':
                data['rows'][0]['billing']['meteredUsd']='100'
            if kind=='verdict':
                data['rows'][0]['pass']=False
            if kind=='scope':
                data['relatedTasks'][0]['calls'].pop()
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                link_observations(data,self.study,{},self.designs)

