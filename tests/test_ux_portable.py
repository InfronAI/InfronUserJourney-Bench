"""The same product-independent task must stay comparable across adapters and actors."""
import copy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.test_ux_bench import fixture
from ux_bench.portable import bind, compare, shared_suite
from ux_bench.protocol import prepare, score, evaluate_batch, fingerprint


class PortableTests(unittest.TestCase):
    def setUp(self):
        directory=TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root=Path(directory.name)
        self.spec=fixture()
        self.suite=shared_suite(self.spec)
        self.other=bind(self.suite,'Site 2','https://two.example',{'D1':{'via':'市场','path':'/market'}})
        self.root.joinpath('screen.txt').write_bytes(b'local observation')

    def write(self,spec,suffix,**updates):
        data=prepare(spec,'D1')
        data.update(operator='ai',id='row-'+suffix,agent='agentA',model='modelA',
                    agent_version='1',model_version='2',version_source='test',
                    session_id='test-session',started='2026-12-19T08:20:11+08:00',duration_ms=2500,
                    environment='testing viewport',steps=[dict(seq=1,ms=1300,action='click',expect='model',observed='visible',evidence='screen')],
                    attachments=[dict(id='screen',file='screen.txt',sha256=sha256(b'local observation').hexdigest())],
                    judgments=[dict(criterion=1,met=True,step=1),dict(criterion=2,met=True,step=1)])
        data.update(updates)
        f=self.root/(suffix+'.json')
        f.write_text(json.dumps(data))
        return f

    def test_entries_can_only_supply_navigation(self):
        before=copy.deepcopy(self.suite)
        self.assertEqual(self.other['tasks'][0]['path'],'/market')
        self.assertEqual(shared_suite(self.other),before)
        self.assertEqual(self.suite,before)
        for row in [{'D2':{'via':'目录','path':'/'}},{'D1':{'path':'/','criteria':['change']}},
                    {'D1':{'via':'目录','path':'/abc?token=secret'}},{'D1':{'via':'','path':'/'}}]:
            with self.subTest(row=row),self.assertRaises(ValueError):
                bind(self.suite,'Product','https://other.example',row)
        with self.assertRaises(ValueError):bind(self.suite,'Other','https://me:secret@site.org')
        self.suite['tasks'][0]['results']=[1,1]
        with self.assertRaises(ValueError):bind(self.suite,'Other','https://site.org')

    def test_one_product_difference(self):
        file=self.write(self.spec,'left')
        r=self.write(self.other,'right',judgments=[dict(criterion=1,met=False,step=1),dict(criterion=2,met=None,step=None)])
        data=compare(self.spec,file,self.other,r,strict=True)
        self.assertEqual(data['eligible'],1)
        self.assertEqual(data['counts']['left_only'],1)
        self.assertEqual(data['left']['complete'],1)
        self.assertEqual(data['right']['status']['failed'],1)

    def test_single_axis_only(self):
        file=self.write(self.spec,'left')
        r=self.write(self.spec,'model',model_version='3')
        self.assertEqual(compare(self.spec,file,self.spec,r,'model')['eligible'],1)
        with self.assertRaises(ValueError):compare(self.spec,file,self.spec,r,'agent')
        r=self.write(self.spec,'operator',agent='agentB')
        self.assertEqual(compare(self.spec,file,self.spec,r,'agent')['eligible'],1)
        with self.assertRaises(ValueError):compare(self.spec,file,self.spec,r)
        changed=self.write(self.other,'both',agent='agentB',model='M3')
        with self.assertRaises(ValueError):compare(self.spec,file,self.other,changed)
        self.other['tasks'][0]['role']='unknown'
        with self.assertRaises(ValueError):compare(self.spec,file,self.other,changed)

    def test_unknown_snapshots_not_exact(self):
        file=self.write(self.spec,'left',model_version=None)
        other=self.write(self.other,'right',model_version=None)
        out=compare(self.spec,file,self.other,other)
        self.assertEqual(out['unverified_fixed_versions'],['model'])
        self.assertEqual(out['eligible'],1)
        with self.assertRaises(ValueError):compare(self.spec,file,self.other,other,strict=True)
        for label in ('','other-session'):
            r=self.write(self.other,'other',model_version=None,session_id=label)
            self.assertEqual(compare(self.spec,file,self.other,r)['eligible'],0)

    def test_preconditions_and_repeats(self):
        file=self.write(self.spec,'left')
        for opts in [{'environment':'smaller viewport'},{'comparison_exclusion':'Different model'},
                     {'blocked_reason':'Requires team'}, {'id':'row-left'}]:
            r=self.write(self.other,'other',**opts)
            data=compare(self.spec,file,self.other,r)
            self.assertEqual(data['eligible'],0)
            self.assertTrue(data['pairs'][0]['reason'])
            self.assertIsNone(data['left']['completion_rate'])
        other=self.write(self.other,'r')
        attempts=[json.loads(other.read_text()),json.loads(self.write(self.other,'repeat').read_text())]
        batch=dict(format='ux-attempts-1',spec_sha256=fingerprint(self.other),attempts=attempts)
        path=self.root/'batch.json'
        path.write_text(json.dumps(batch))
        self.assertEqual(evaluate_batch(self.other,[path])['cohorts'][0]['runs'],2)
        with self.assertRaises(ValueError):compare(self.spec,file,self.other,path)
        path.write_text(json.dumps(dict(batch,spec_sha256='wrong')))
        with self.assertRaises(ValueError):evaluate_batch(self.other,[path])

    def test_no_false_detour_or_bad_citation(self):
        file=self.write(self.spec,'left',detour_reason='Recovery',judgments=[
            dict(criterion=1,met=True,step=1),dict(criterion=2,met=None,step=None)])
        with self.assertRaises(ValueError):score(self.spec,json.loads(file.read_text()),self.root)
        r=self.write(self.spec,'again')
        self.root.joinpath('screen.txt').write_bytes(b'edited')
        with self.assertRaises(ValueError):evaluate_batch(self.spec,[r])

