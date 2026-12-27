"""Check the public document review without any network or model calls."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from gateway_bench.doc_checks import scan_page,compare_export
from gateway_bench.doc_review import metrics,review_rows
from gateway_bench.supplement import FOLDER
from gateway_bench import ROOT


class DocumentChecks(unittest.TestCase):
    def test_syntax_issue_locations_do_not_execute_python_or_curl(self):
        page=dict(id=0,title='Test',path='test')
        md='''# Test
[missing](broken://pages/example)
```python
raise RuntimeError("do not execute")
```
```python
if (
```
```bash
curl https://example.invalid/v1/chat/completions -d '{"models":"test/sample"}'
```
```json
{"messages":[...]}
```
'''
        page['sourceSha256']=hashlib.sha256(md.encode()).hexdigest()
        parsed,_=scan_page(page,md,{'test'},set())
        self.assertEqual([t['check'] for t in parsed['code']],['syntax','syntax-error','curl','fragment'])
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'0.md'
            self.assertEqual(compare_export({'pages':[page]},tmp)['missing'],[0])
            path.write_text(md)
            measured=compare_export({'pages':[page]},tmp)
            self.assertEqual(measured['syntaxErrors'],[[0,7]])
            self.assertEqual(measured['broken'],[[0,2]])
            self.assertEqual(measured['chatField'],[[0,9]])
            self.assertFalse(measured['changed'])
            path.write_text(md.replace('"models"','"model"'))
            after=compare_export({'pages':[page]},tmp)
            self.assertFalse(after['chatField'])
            self.assertEqual(after['changed'],[0])

    def setUp(self):
        self.run_data=json.loads((FOLDER/'review.json').read_text())
        self.run_data['links']=json.loads((FOLDER/'index.json').read_text())['links']
        self.data=dict(guides=json.loads((ROOT/'guide_audit.json').read_text()))

    def test_review_is_linked_to_source_and_current_movies(self):
        rows=review_rows(self.data,self.run_data)
        self.assertEqual(set(rows),{'C01','C02','C03'})
        a=self.run_data['audit']
        m=metrics(a)
        self.assertEqual((m['pages'],m['images'],m['uniqueImages'],m['brand']),(127,110,109,11))
        self.assertEqual((m['specs'],m['endpoints'],m['pythonErrors']),(34,16,2))
        self.assertEqual(len(a['controls']),11)
        self.assertEqual(a['redirect']['route'],'/dashboard/budgets')
        self.assertEqual(m['results'],dict(error=18,stale=5,match=5,review=1))
        self.assertTrue(a['sameSchemaCounts'])
        for c in a['cases']:
            self.assertEqual(c['question'],rows[c['id']]['question'])
        self.assertEqual(a['schema']['chatNeeds'],['model','messages'])
        self.assertFalse(a['schema']['chatPlural'])

    def test_changed_sources_bad_seek_and_misreported_totals_are_rejected(self):
        for which in ['seek','evidence','route','counts','privacy']:
            with self.subTest(field=which):
                run=deepcopy(self.run_data)
                audit=run['audit']
                if which=='seek':audit['findings'][0]['step']=50
                if which=='evidence':audit['pages'][1]['receivedAt']='2026-01-01'
                if which=='route':run['films']['C01']['steps'][0]['page']='/docs/other'
                if which=='counts':audit['stats']['images']=0
                if which=='privacy':run['films']['C02']['steps'][1]['obs']['masked']=False
                with self.assertRaises(ValueError):
                    review_rows(self.data,run)

