"""The supplementary exercises keep the original answers and marks intact."""
from copy import deepcopy
from unittest import TestCase

from gateway_bench import ROOT
from gateway_bench.build import read
from gateway_bench.replay import schedule, validate_request
from gateway_bench.sample_followup import review
from gateway_bench.trials import EXPANSION


class SampleFollowup(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = {t['id']: t for t in read(ROOT/'catalog-extension.json')['tasks']}
        cls.packet = read(EXPANSION/'practice.json')
        cls.samples = read(EXPANSION/'observations.json')['samples']

    def test_all_and_only_partial_criteria(self):
        original = deepcopy(self.samples)
        result = review(self.packet, self.samples, self.tasks)
        self.assertEqual(self.samples, original)
        self.assertEqual(result['summary'], {'tasks': 20, 'criteria': 24, 'settings': 25,
                                            'counts': {'demo': 4, 'calc': 7, 'guide': 13}})
        expected = {(tid, n) for tid, sample in original.items()
                    for n, mark in enumerate(sample['marks'], 1) if mark == '~'}
        self.assertEqual({(r['task'], r['number']) for r in result['items']}, expected)
        for item in result['items']:
            self.assertEqual(original[item['task']]['output_sha256'], item['answer_sha256'])
        for demo in result['demos'].values():
            key = '-'.join(str(c['selected']) for c in demo['controls'])
            self.assertIn(key, demo['cases'])
            self.assertTrue(all(case['timeline'] for case in demo['cases'].values()))

    def test_changed_criteria_are_not_silently_reused(self):
        samples = deepcopy(self.samples)
        samples['M08']['marks'] = ['+'] * 3
        with self.assertRaises(ValueError):
            review(self.packet, samples, self.tasks)

    def test_single_waiting_place_and_exact_deadline(self):
        rows = [(0, 9), (3, 4), (4, 6), (10, 12)]
        self.assertEqual(schedule(rows, 1, 5)[1], (None, 5, '等待超时'))
        self.assertEqual(schedule(rows, 1, 6)[1:], [(9, 6, '已执行'), (None, 0, '队列已满'), (10, 0, '已执行')])

    def test_method_type_and_body_independently(self):
        self.assertEqual(validate_request('GET', 'text/plain', b'{}'), '405')
        self.assertEqual(validate_request('POST', 'text/plain', b'{}'), '415')
        self.assertEqual(validate_request('POST', 'application/json', b'[]'), '解码或结构错误')
        self.assertEqual(validate_request('POST', 'application/json', b'{}'), '通过')
