"""Check discovery coverage and reject padded or untraceable runs."""
from copy import deepcopy
import json
from unittest import TestCase

from gateway_bench import ROOT
from gateway_bench.exploration import missions, validate_visit


class ExplorationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = [t for name in ('suite.json', 'catalog-extension.json')
                     for t in json.loads((ROOT/name).read_text())['tasks']]
        cls.missions = missions(cls.tasks)
        source = ROOT.parent/'studies/gateway-infron/explorations'
        cls.visits = {p.stem: json.loads(p.read_text()) for p in source.glob('*/*[0-9].json')
                      if p.stem == p.parent.name}

    def test_participant_questions(self):
        self.assertEqual(len({v['question'] for v in self.missions.values()}), 120)
        self.assertEqual(len({v['followup'] for v in self.missions.values()}), 27)
        for t in self.tasks:
            v = self.missions[t['id']]
            self.assertEqual(v['role'], t['role'])
            self.assertEqual(v['limits'], dict(minPages=20, minClicks=20, minSeconds=60, maxSeconds=180))
            self.assertNotIn('criteria', v)

    def test_metrics_come_from_clicks(self):
        self.assertIn('G07', self.visits)
        for k, item in self.visits.items():
            with self.subTest(k=k):
                m = validate_visit(item, self.missions[k])
                self.assertEqual(m['pages'], len({s['page'] for s in item['steps'] if not s.get('tab')}))
                self.assertEqual(m['clicks'], m['pages'] + m['revisits'] + m['tabs'])
                self.assertGreater(m['revisits'], 0)
                self.assertGreater(m['dashboard'], 0)
                self.assertGreater(m['docs'] + m['marketplace'], 0)
        self.assertGreater(sum('query' in s for s in self.visits['G07']['steps']), 1)

    def test_invalid_runs(self):
        for kind in ('wrong_question', 'too_short', 'too_long', 'faster', 'stitched',
                     'refresh', 'query', 'missing_click', 'missing_return', 'switch', 'tab'):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                data = deepcopy(self.visits['G07'])
                steps = data['steps']
                if kind == 'wrong_question':
                    data['missionHash'] = '0'*64
                if kind in ('too_short', 'too_long'):
                    n = 59999 if kind == 'too_short' else 180001
                    data['video']['duration_ms'] = data['segments'][0]['source_ms'] = n
                    data['clock']['end'] = data['clock']['start'] + n
                if kind == 'faster':
                    data['video']['duration_ms'] -= 3500
                if kind == 'stitched':
                    data['segments'] *= 2
                if kind == 'refresh':
                    steps[0]['from'] = steps[0]['page']
                if kind == 'query':
                    steps[0]['page'] += '?extra=1'
                if kind == 'missing_click':
                    steps[0]['clickAt'] = steps[0]['still']
                if kind == 'missing_return':
                    data['steps'] = steps[:16]
                if kind == 'switch':
                    data['clock']['switches'][0] = 1
                if kind == 'tab':
                    first, second = (s for s in steps if s.get('tab'))
                    second['tab'] = first['tab']
                validate_visit(data, self.missions['G07'])
