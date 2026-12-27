"""Question catalog, acceptance criteria, and measured evidence stay traceable."""
import json
from copy import deepcopy
from itertools import product
from unittest import TestCase

from gateway_bench import ROOT, STUDY
from gateway_bench.model_plans import requirements, strip_for_archive, matrix
from gateway_bench.catalog import combined, extension
from gateway_bench.protocol import content, load_suite, unique
from gateway_bench.question_bank import additions, question_bank


class Questions(TestCase):
    @classmethod
    def setUpClass(cls):
        suite = load_suite(ROOT/'suite.json', json.loads((STUDY/'freeze.json').read_text()))
        cls.data = combined(suite, extension(suite))
        cls.catalog = cls.data['faq']
        cls.items = cls.catalog['items']
        cls.original = unique(cls.data['tasks'])
        cls.groups = json.loads((ROOT/'questions.json').read_text())

    def compile(self, groups):
        return question_bank(self.data['tasks'], {k: t['journey'] for k,t in self.original.items()},
                             self.data['missions'], self.data['roles'], groups)

    def test_all_questions_have_testable_plans(self):
        groups = self.catalog['groups']
        self.assertEqual(len(groups), 14)
        self.assertEqual([k for g in groups for k in g['tasks']], list(self.items))
        self.assertEqual(len({q['question'] for q in self.items.values()}), 153)
        for k, q in self.items.items():
            with self.subTest(k=k):
                self.assertEqual(q['link'], '#task/'+k)
                self.assertTrue(q['question'].endswith('？') and q['role'] and q['situation'] and q['boundary'])
                self.assertEqual(len(set(q['criteria'])), 3)
                self.assertEqual(len(q['steps']), 7)
                self.assertEqual(sum(len(s['actions']) for s in q['steps']), 17)
                self.assertEqual(q['steps'][3]['name'], '后台核验')
                if k in self.original:
                    self.assertEqual(q['status'], 'registered')
                    self.assertEqual(q['roleId'], self.original[k]['role'])
                else:
                    self.assertEqual(q['status'], 'pending')
                    self.assertIn(q['parent'], self.original)
                    self.assertTrue(q['gap'])
                    self.assertFalse({'result','score','runs','movie'} & q.keys())

    def test_every_case_has_stage_level_model_criteria(self):
        plans, market = requirements()
        self.assertEqual(market, self.catalog['market'])
        self.assertEqual(plans.keys(), self.items.keys())
        self.assertEqual({r[0] for r in matrix(self.catalog)}, self.items.keys())
        self.assertEqual({m for q in self.items.values() for m in q['candidates']}, market['models'].keys())
        for key, q in self.items.items():
            with self.subTest(key=key):
                plan = q['modelPlan']
                self.assertEqual(plan, plans[key]['modelPlan'])
                self.assertEqual(set(q['candidates']), {m for s in plan['steps'] for m in s['options']})
                self.assertEqual(bool(q['candidates']), plan['mode'] not in ('回放','无需模型'))
                self.assertNotIn('result', plan)
                for stage in plan['steps']:
                    self.assertTrue(stage['stage'] and stage['check'] and stage['kind'])
                    self.assertLessEqual(stage['minimum'], len(stage['options']))
                    self.assertEqual(stage['minimum'] > 0, bool(stage['options']))
        for key in ('COM05','DEV05','RES05'):
            self.assertEqual(len(plans[key]['modelPlan']['steps']), 4)
        self.assertEqual(plans['COM05']['modelPlan']['steps'][1]['minimum'], 2)
        self.assertEqual(set(plans['ZDR11']['candidates']), {'GPT Realtime 2.1 Mini'})
        self.assertEqual(plans['COM04']['modelPlan']['mode'], '回执')
        self.assertEqual([s['kind'] for s in plans['RES05']['modelPlan']['steps']][1:3], ['嵌入','重排'])

    def test_reject_invalid_model_plans_and_archive_changes(self):
        original = json.loads((ROOT/'model_requirements.json').read_text())
        for changes in (dict(minimum=99), dict(models=['mini','mini']), dict(models=['missing']), dict(check='')):
            spec = deepcopy(original)
            spec['groups'][0].update(changes)
            with self.assertRaises(ValueError):
                requirements(spec)
        catalog = deepcopy(self.catalog)
        catalog['items']['G01']['modelPlan']['steps'][0]['check'] = '改动'
        with self.assertRaises(ValueError):
            strip_for_archive(catalog)

    def test_revised_criteria_do_not_change_recorded_rubric(self):
        self.assertEqual(sum(q.get('updated', False) for q in self.items.values()), 9)
        self.assertIn('请求编号', self.items['G01']['criteria'][2])
        self.assertIn('发出一次请求', self.items['G01']['steps'][1]['actions'][0])
        self.assertNotEqual(self.original['G01']['criteria'], self.items['G01']['criteria'])
        self.assertIn('占位符', self.original['G01']['journey']['steps'][1]['action'])
        self.assertEqual(self.items['B01']['group'], 'cost')
        self.assertIn('Discount', self.items['B02']['question'])
        self.assertIn('上游实收', content(self.items['API01']))

    def test_compliance_plans_trace_public_terms_without_implying_results(self):
        plans = {k:r for k,r in self.items.items() if r['group']=='compliance'}
        self.assertEqual(list(plans), [f'CMP{i:02}' for i in range(1,13)])
        for plan in plans.values():
            self.assertEqual(list(plan['references']), plan['sources'])
            self.assertTrue(all(url.startswith('https://infron.ai/')
                                for _,url in plan['references'].values()))
            self.assertFalse(plan['protocol'])
        self.assertEqual(plans['CMP01']['references']['terms'][1], 'https://infron.ai/terms-of-use')
        self.assertEqual(plans['CMP01']['references']['privacy'][1], 'https://infron.ai/privacy-policy')
        for k,term in [('CMP02','上游'),('CMP03','退出训练'),('CMP04','授权'),('CMP05','缓存'),
                       ('CMP06','传输加密'),('CMP07','导出'),('CMP08','删除'),('CMP09','区域'),
                       ('CMP10','提前'),('CMP11','退款'),('CMP12','输出')]:
            self.assertIn(term, content(plans[k]))

    def test_realtime_and_general_zdr_are_distinct(self):
        voice = self.data['supplemental']
        self.assertEqual(voice['model'], 'openai/gpt-realtime-2.1-mini')
        self.assertEqual(voice['transport'], 'WebSocket')
        self.assertEqual(len(voice['cases']), 12)
        self.assertEqual(sum(c['protocol'] for c in voice['cases']), 10)
        self.assertFalse(self.items['ZDR11']['protocol'] or self.items['ZDR12']['protocol'])
        self.assertEqual(voice['strict'], dict(zdr=True, data_collection='deny', allow_fallbacks=False))
        cases = {(p['zdr'], p['data_collection'], p.get('allow_fallbacks','omitted'))
                 for r in voice['matrix'] for p in [r['preferences']]}
        self.assertEqual(len(voice['matrix']), 12)
        self.assertEqual(cases, set(product((True,False), ('allow','deny'), ('omitted',True,False))))
        for term in ['404','PROVIDER_OPTIONS_FILTERED_ALL','DataPolicyFilter','1 → 0']:
            self.assertIn(term, content(self.items['ZDR03']['criteria']))
        self.assertIn('Deprioritized', content(self.items['ZDR02']))
        self.assertIn('BYOK', content(self.items['ZDR06']))

    def test_invalid_edits_rejected(self):
        for mode in ('missing','duplicate','repeated','criteria','invalid'):
            groups = deepcopy(self.groups)
            start = groups[0]['questions']
            if mode == 'missing': del start['G01']
            if mode == 'duplicate': groups[-1]['questions']['G01'] = start['G01']
            if mode == 'repeated': start['G02'] = start['G01']['question']
            if mode == 'criteria': start['G01']['criteria'] = ['同一条'] * 3
            if mode == 'invalid': start['G02'] = '不完整'
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.compile(groups)
        for field, value in [('task','G999'), ('related',['nonexistent']), ('sources',['unverified'])]:
            spec = json.loads((ROOT/'realtime_zdr.json').read_text())
            spec['cases'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                additions(self.original, spec)
