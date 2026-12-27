"""A document match must never become a model-call result or an unrelated film."""
from copy import deepcopy
import json
import unittest

from gateway_bench.supplement import FOLDER, index
from gateway_bench.faq_run import FOLDER as FAQ, NAME
from gateway_bench import ROOT


class CoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load=lambda path:json.loads(path.read_text())
        cls.capture=load(FOLDER/'index.json')
        cls.data=dict(faqRun=load(FAQ/(NAME+'.json')),guides=load(ROOT/'guide_audit.json'))
        # Only the video pointers are needed by the catalogue index.
        cls.data['explorations']={}
        for k,v in cls.data['faqRun']['rows'].items():
            if v.get('recording') or k in cls.capture['films']:
                continue
            folder=FOLDER.parent/'explorations'
            item,=folder.rglob(k+'.mp4')
            meta=load(item.with_suffix('.json'))
            cls.data['explorations'][k]=dict(steps=meta['steps'],began=meta['began'],
                movie=item.name,record=k+'.json',duration=meta['video']['duration_ms'])

    def test_question_and_guide_evidence_stay_distinct(self):
        rows=index(self.data,self.capture)
        self.assertEqual(len(rows),319)
        self.assertTrue(all(row['end']>row['ms'] and row['steps'] for row in rows.values()))
        for key,old in self.data['faqRun']['rows'].items():
            self.assertEqual(rows[key]['status'],old['status'])
            self.assertEqual(rows[key]['reviewedAt'],old['reviewedAt'])
            self.assertNotEqual(rows[key]['kind'],'document')
        self.assertEqual(rows['P20']['kind'],'document')
        self.assertEqual(rows['X22']['chapter']['keyword'],'PROVIDER_OPTIONS_FILTERED_ALL')
        self.assertEqual(rows['P20']['movie'],rows['P19']['movie'])
        self.assertGreaterEqual(rows['P20']['ms'],rows['P19']['end'])
        self.assertNotEqual(rows['P20']['movie'],rows['API02']['movie'])

    def test_bad_seek_points_and_crosslinks_fail_closed(self):
        for field in ('word','start','end','page','ref','charge','frame'):
            with self.subTest(field=field):
                run=deepcopy(self.capture)
                movie=run['films']['DOC01']
                chapter=movie['cases'][0]
                if field=='word':chapter['keyword']='other'
                if field=='start':chapter['ms']=movie['durationMs']
                if field=='end':chapter['end']=movie['durationMs']+1
                if field=='page':movie['steps'][0]['page']='/docs/wrong-page'
                if field=='ref':run['receipts']['Q01']['ref']='wrong'
                if field=='charge':run['receipts']['Q01']['billed']='1'
                if field=='frame':run['related']['P20']['step']=0
                with self.assertRaises(ValueError):
                    index(self.data,run)

