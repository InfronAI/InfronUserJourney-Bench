"""A visit is independent of a legacy run. Only accept its own time window and evidence."""
from copy import deepcopy
import json
from pathlib import Path
from unittest import TestCase

from gateway_bench import ROOT
from gateway_bench.exploration import publish_visits
from gateway_bench.regression import NAME, validate


class RegressionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        base = ROOT.parent/'studies/gateway-infron'
        from gateway_bench.build import assemble,scene_catalog
        original,_=assemble()
        cls.catalog = json.dumps(scene_catalog(original),ensure_ascii=False,indent=2)+'\n'
        cls.frozen = {v['ref'] for v in json.loads((base/'results/Infron-Live.json').read_text())['rows']}
        cls.current = json.loads((base/'regression'/(NAME+'.json')).read_text())
        data = {'suite':json.loads(cls.catalog), 'extension':{'tasks':[]}, 'runs':{}}
        publish_visits(data,{})
        cls.visits = data['explorations']

    def test_independent_recordings(self):
        validate(self.current,self.visits,self.catalog,self.frozen)
        self.assertEqual(len(self.current['rows']),120)
        self.assertEqual(self.current['count'],len(self.visits))
        self.assertTrue(all(v['actor']['id']==self.current['batch'] for v in self.visits.values()))
        for call in self.current['receipts'].values():
            self.assertTrue(call['dashboard']['details'])

    def test_bad_evidence_is_rejected(self):
        for change in ('old_ref','reused','out_of_period','wrong_log','link','partial','paid','wrong_task','outcome'):
            data = deepcopy(self.current)
            call = data['receipts']['Q01']
            if change=='old_ref':
                call['ref']=call['dashboard']['ref']=next(iter(self.frozen))
            if change=='reused':
                call['ref']=call['dashboard']['ref']=data['receipts']['S06']['ref']
            if change=='out_of_period':
                call['at']='2000-01-01T00:00:00+00:00'
            if change=='wrong_log':
                call['dashboard']['image']='regression/logs/S03.jpg'
            if change=='link':
                data['rows']['G01']['link']='#records'
            if change=='partial':
                data['rows']['G01']['recorded']=False
            if change=='paid':
                data['cost']['actual']='10.000001'
            if change=='wrong_task':
                data['rows']['G01']['requests'].append('S02')
            if change=='outcome':
                data['receipts']['R02']['pass']=True
            with self.subTest(change=change),self.assertRaises(ValueError):
                validate(data,self.visits,self.catalog,self.frozen)

    def test_team_scope(self):
        team = self.current['teamEvidence']
        self.assertEqual({team[k]['actor'] for k in self.current['rows']['G26']['teamChecks']},
                         {'Member', 'Owner', 'Billing manager'})
        self.assertTrue(team['limit-restored']['facts']['unlimited'])
        self.assertTrue(team['limit-restored']['facts']['team10'])
        self.assertFalse(team['payment-preview']['facts']['submitted'])
        self.assertEqual(team['payment-preview']['facts']['displayedTotal'], 9.80)

    def test_bad_team_evidence(self):
        for issue in ('path', 'clock', 'actor', 'duplicate', 'unlinked'):
            data = deepcopy(self.current)
            frame = data['teamEvidence']['payment-preview']
            if issue == 'path':
                frame['image'] = '../private.jpg'
            if issue == 'clock':
                frame['at'] = '2000-01-01T00:00:00+00:00'
            if issue == 'actor':
                frame['actor'] = 'Vendor'
            if issue == 'duplicate':
                frame['tasks'].append('G31')
            if issue == 'unlinked':
                data['rows']['G31']['teamChecks'].remove('payment-preview')
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                validate(data, self.visits, self.catalog, self.frozen)
