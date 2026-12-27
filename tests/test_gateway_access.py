"""A non-JSON success code is not a model reply. Test the local records and stop decisions."""
from copy import deepcopy
from unittest import TestCase
from gateway_bench.access_probe import classify, CASES
from gateway_bench.access_responses import checked, observations


class TransportTests(TestCase):
    def test_marker_precedes_status(self):
        for code in [200,400,401,403,408,429,500,503]:
            for field in ('CF-Mitigated','cf-mitigated','Cf-Mitigated'):
                self.assertEqual(classify(code,{field:' Challenge ','Content-Type':'text/html'}),'pause')
        self.assertEqual(classify(403,{'cf-mitigated':'unknown','content-type':'application/json'}),'permission')

    def test_type_and_permission(self):
        for code in [200,403,429,503]:
            for kind in ['text/html','text/plain','text/event-stream','','application/notjson']:
                self.assertEqual(classify(code,{'content-type':kind}),'content')
        for kind in ('application/json; charset=utf-8','Application/Problem+JSON'):
            meta={'Content-Type':kind,'CF-Ray':'simulated'}
            for code,out in [(200,'check-result'),(403,'permission'),(404,'stop'),(429,'backoff'),(503,'backoff')]:
                self.assertEqual(classify(code,meta),out)

    def test_synthetic_only(self):
        book=observations()
        self.assertEqual(book['live'],0)
        self.assertEqual(len(book['runs']),2)
        self.assertEqual(len(CASES),10)
        for run in book['runs']:
            self.assertEqual([sum(row[k]['calls'] for row in run['cases'].values()) for k in
                              ['default','guarded']],[20,10])
            for case,pair in run['cases'].items():
                self.assertIs(pair['guarded']['accepted'],case=='success')
                self.assertEqual(pair['guarded']['calls'],1)
                if case.startswith('interstitial-'):
                    self.assertEqual(pair['guarded']['next'],'pause')

    def test_misleading_record_rejected(self):
        runs=observations()['runs']
        for k,v in [('outcome','ChatCompletion'),('calls',True),('calls',3),('next','backoff'),
                    ('accepted',True),('extra','hidden')]:
            with self.subTest(field=k),self.assertRaises(ValueError):
                invalid=deepcopy(runs)
                invalid[0]['cases']['interstitial-rate']['guarded'][k]=v
                checked(invalid)
        with self.assertRaises(ValueError):checked([runs[0],runs[0]])
