"""Offline protocol, evidence integrity and cross-product isolation."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from ux_bench import VERSION
from ux_bench.build import render
from ux_bench.dataset import validate_spec, evaluate, specification
from ux_bench.protocol import prepare, score, evaluate_batch, fingerprint
from ux_bench.paired import pair_row, shared_suite, check_decision
from ux_bench.media import validate


def fixture():
    task={'id':'D1','role':'D','phase':'first','goal':'定位型号','title':'型号检索',
          'path':'/models','via':'目录','device':'desktop','criteria':['定位目标','核对支持能力'],'essential':[1]}
    return dict(format=VERSION,product='Example',origin='https://example.org',revision='trial',
                protocol='只读',roles=[dict(id='D',name='开发者',actor='小陈',skill='会编程',context='首次接入',boundary='不执行')],
                scenarios=[dict(id='lookup',name='检索',story='首次接入查型号',tasks=['D1'])],
                phases={'first':'初次访问'},tasks=[task])


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.spec=fixture()
        self.run1=prepare(self.spec,'D1')
        blob=b'local evidence'
        (self.root/'step.txt').write_bytes(blob)
        self.run1.update(id='run-1',operator='ai',agent='Agent',model='M',version_source='local label',
            started='2026-12-19T09:15:22+08:00',duration_ms=1250,environment='test browser',
            steps=[dict(seq=i,ms=i*100,action='search',expect='model',observed='model',evidence='a') for i in [1,2]],
            attachments=[dict(id='a',file='step.txt',sha256=sha256(blob).hexdigest())],
            judgments=[dict(criterion=i,met=True,step=i) for i in [1,2]])

    def test_no_pooling_unknown_with_success(self):
        self.assertEqual(evaluate([True,None]),'partial')
        self.assertEqual(evaluate([True,False],[2]),'failed')
        self.assertEqual(evaluate([True,True],detour=True),'detour')
        self.assertEqual(evaluate([False,True],blocked=True),'blocked')
        self.assertEqual(evaluate([None,None]),'blocked')
        for bad in [[],[0],[1],['unknown']]:
            with self.assertRaises(ValueError):evaluate(bad)

    def test_question_hash_excludes_product_and_evidence(self):
        copy_b=copy.deepcopy(self.spec)
        copy_b.update(product='Other',origin='https://other.example.org')
        copy_b['tasks'][0].update(path='/catalog',via='入口',outcome='failed',movie={'secret':True})
        self.assertEqual(shared_suite(self.spec),shared_suite(copy_b))
        self.assertNotEqual(fingerprint(specification(self.spec)),fingerprint(specification(copy_b)))
        self.assertNotIn('movie',specification(copy_b)['tasks'][0])

    def test_spec_bindings(self):
        for key,val in [('role','N'),('device','phone'),('prior','D1'),('prior','missing'),('path','//remote'),
                        ('path','/a?secret=b'),('criteria',['x','x']),('essential',[True]),('essential',[3])]:
            bad=copy.deepcopy(self.spec)
            bad['tasks'][0][key]=val
            with self.subTest(key=key,val=val),self.assertRaises(ValueError):validate_spec(bad)
        self.spec['scenarios'][0]['tasks'].append('D1')
        with self.assertRaises(ValueError):validate_spec(self.spec)

    def test_cross_role_prior_and_duplicate(self):
        self.spec['tasks'].append(dict(self.spec['tasks'][0],id='D2',role='X',prior='D1'))
        self.spec['roles'].append(dict(self.spec['roles'][0],id='X'))
        self.spec['scenarios'][0]['tasks'].append('D2')
        with self.assertRaises(ValueError):validate_spec(self.spec)
        self.spec['tasks'][1].update(role='D')
        validate_spec(self.spec)
        self.spec['roles'].append(self.spec['roles'][0].copy())
        with self.assertRaises(ValueError):validate_spec(self.spec)

    def test_integrity_and_unknown_execution_metadata(self):
        self.assertEqual(score(self.spec,self.run1,self.root)['outcome'],'done')
        for key,val in [('role','X'),('scenario','Y'),('product','Other'),('spec_sha256','ab'),('agent',''),
                        ('model',''),('operator','other'),('duration_ms',199),('started','2026-12-19')]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                score(self.spec,dict(self.run1,**{key:val}),self.root)
        (self.root/'step.txt').write_text('changed')
        with self.assertRaises(ValueError):score(self.spec,self.run1,self.root)

    def test_attachments_stay_in_root(self):
        (self.root/'alias.txt').symlink_to('step.txt')
        for bad in ('../step.txt',str(self.root/'step.txt'),'alias.txt'):
            self.run1['attachments'][0]['file']=bad
            with self.assertRaises(ValueError):score(self.spec,self.run1,self.root)

    def test_batch_separates_agent_and_model_versions(self):
        inputs=[]
        for i,kv in enumerate([{},dict(model='M2'),dict(agent='Other'),dict(operator='human'),dict(model_version='2026.12')]):
            p=self.root/f'{i}.json'
            row=dict(self.run1,id=f'run-{i}',**kv)
            p.write_text(json.dumps(row))
            inputs.append(p)
        grouped=evaluate_batch(self.spec,inputs)
        self.assertEqual(len(grouped['cohorts']),5)
        with self.assertRaises(ValueError):evaluate_batch(self.spec,inputs+[inputs[0]])

    def test_refs_and_blocked(self):
        t=self.spec['tasks'][0]
        t['outcome']='partial'
        with self.assertRaises(ValueError):check_decision(t,dict(results=[1,-3],review='bad'),2)
        with self.assertRaises(ValueError):check_decision(t,dict(results=[1,None],review='missing'),2)
        blocked=prepare(self.spec,'D1')
        blocked.update(id='b',operator='human',duration_ms=0,started=self.run1['started'],
                       environment='Example',blocked_reason='缺少邀请')
        self.assertEqual(score(self.spec,blocked,self.root)['outcome'],'blocked')
        self.run1['judgments'][0].update(met=None)
        with self.assertRaises(ValueError):score(self.spec,self.run1,self.root)

    def test_compares_only_equivalent_movies(self):
        movie={'capture':{'width':1440,'height':900},'site':'infron','steps':[{},{}]}
        a=dict(self.spec['tasks'][0],movie=movie,outcome='done')
        b=copy.deepcopy(a)
        b['movie']['site']='openrouter'
        review={'results':[1,2],'review':'观察','common':[['核对',1,2]]}
        self.assertTrue(pair_row(a,b,review,review)['paired'])
        self.assertFalse(pair_row(a,b,review,dict(review,confound='不同目录'))['paired'])
        b['movie']['capture']['width']=360
        self.assertFalse(pair_row(a,b,review,review)['paired'])
        b['phase']='incident'
        with self.assertRaises(ValueError):pair_row(a,b,review,review)

    def test_embed_is_inert(self):
        malicious='</script><script>alert(1)</script>'
        page=render({'text':malicious})
        self.assertNotIn(malicious,page)
        embedded=page.split('id="bench-data">')[1].split('</script>')[0]
        self.assertEqual(json.loads(embedded)['text'],malicious)

    @unittest.skipUnless(shutil.which('node'), 'requires Node.js')
    def test_login_and_recording_boundaries(self):
        subprocess.run(['node',str(Path(__file__).with_name('ux_privacy.mjs'))],check=True)

    def test_gap_and_sequence_rejected_before_decode(self):
        base=dict(id='D1',kind='chromium-tab-screencast',recorded='1970-01-01T00:00:01+00:00',
                  capture=dict(start=1000,end=4000,clock=[0,3000],frames=2,kinds=['stream','stream'],streamed=2))
        with self.assertRaisesRegex(ValueError,'stream'):validate(base,self.root)
        base['capture'].update(clock=[0,1500,3000],frames=3,kinds=['stream','stream','tail'])
        base.update(steps=[{'kind':'open','seq':2}])
        with self.assertRaisesRegex(ValueError,'timing'):validate(base,self.root)


if __name__=='__main__':
    unittest.main()
