import copy
import json
import unittest

from gateway_bench import ROOT
from gateway_bench.guide_audit import load_audit, parse_pages, review_changes, validate
from gateway_bench.protocol import digest


class GuideAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks={k for g in json.loads((ROOT/'questions.json').read_text()) for k in g['questions']}
        cls.audit=load_audit(cls.tasks)

    def test_gateway_codes_and_specific_causes(self):
        audit=self.audit
        self.assertEqual(len(audit['logCodes']),26)
        self.assertEqual(audit['logCodes'],audit['docCodes'])
        cases={t['id']:t for t in audit['cases']}
        self.assertEqual(cases['E429']['status'],'partial')
        self.assertIn('余额',cases['E429']['action'])
        self.assertIn('Retry-After',cases['X33']['query'])
        self.assertTrue({'PROVIDER_OPTIONS_FILTERED_ALL','NO_ELIGIBLE_SERVICE_TIER','SERVICE_TIER_SEQUENCE_EXHAUSTED'}
                        <= {c['query'] for c in cases.values()})
        self.assertEqual(len([c for c in cases.values() if c['group']=='presets']),21)
        self.assertEqual(len(audit['docs']),127)

    def test_missing_sections_or_conflicting_sources_are_rejected(self):
        for change in ('logCodes','docCodes','cases','docs','groups'):
            bad=copy.deepcopy(self.audit)
            bad[change].pop(0)
            if change=='cases':
                bad['cases'][0]['task']='unknown'
            with self.subTest(field=change),self.assertRaises(ValueError):
                validate(bad,self.tasks)

    def test_text_match_does_not_override_document_review(self):
        index='[Policy](https://infronai.gitbook.io/docs/features/policy.md)'
        part='header\n# Policy\nA threshold'
        pages=parse_pages(index,[part])
        audit=dict(docs=[dict(path=pages[0][0],sha256=digest(pages[0][1].encode()))],
                   logCodes=[],cases=[dict(id='G',query='threshold',refs=[0],hits=[0],status='partial')])
        self.assertEqual(review_changes(audit,pages)['cases'],[])
        self.assertEqual(review_changes(audit,parse_pages(index,[part+' changed']))['cases'],['G'])
        self.assertEqual(audit['cases'][0]['status'],'partial')
        with self.assertRaises(ValueError):
            parse_pages(index,[part+'\n\n\n# Extra\nUnlisted'])

