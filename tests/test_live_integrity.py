"""Controlled checks, no network and no accounts. Media tests use synthetic color bars."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from live_scenarios.evidence import witnessed, timestamps_valid
from live_scenarios.grading import evaluate_run, matches_url
from live_scenarios.report import export_live_report
from live_scenarios.runner import _persist, record_agent_submission, run_ego_batch
from live_scenarios.schema import load_scenarios, validate_scenarios
from live_scenarios.storage import connect_live, create_batch, load_batches
from journey.recording import ffmpeg

HERE = Path(__file__).resolve().parent
SC = load_scenarios()
OK = dict(scenario_id="L18",output=dict(model_detail_redirect="/models/z-ai/glm-5.2",
    collections_redirect="/collections/discounted-models", providers_redirect="/providers"))
FAIL = dict(scenario_id='L01',output={})
BLOCKED = dict(scenario_id='L02',blocked=True,error="challenge")
NODE = shutil.which("node")


class LiveIntegrity(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.db=connect_live(':memory:')
        self.addCleanup(self.db.close)

    def submit(self,items):
        f=self.folder/'answer.json'
        f.write_text(json.dumps(items))
        return record_agent_submission(self.db, submissions_path=f,model='unverified')

    def render(self):
        path=export_live_report(self.db,self.folder/'report')
        return json.loads(subprocess.check_output([NODE, HERE/'render_live.mjs',path]))

    def test_declaration_cannot_self_certify(self):
        _,rows=self.submit([{**OK,'evidence':{'verified':True},'capture':{'closed':True},
                            'identity_verified':True,'verified_pass':True}])
        self.assertEqual(rows[0]['status'],'PASS')
        self.assertFalse(rows[0]['verified_pass'])
        stored=load_batches(self.db)[0]
        self.assertEqual(stored['summary']['verified_passed'],0)
        self.assertEqual(stored['runs'][0]['started_utc'],'')
        self.assertEqual(stored['metadata']['context'],'unverified')
        self.assertFalse(stored['runs'][0]['evidence']['identity_verified'])

    def test_each_required_field_has_assertions(self):
        catalog=list(deepcopy(SC).values())
        catalog[-1]['assertions'].pop()
        with self.assertRaisesRegex(ValueError,'无断言'):
            validate_scenarios(catalog)
        for s in SC.values():
            for a in s['assertions']:
                from live_scenarios.grading import check_assertion
                self.assertFalse(check_assertion(a,{a['field']:None})[0],a)

    def test_strict_url_and_evidence(self):
        for url in ['https://notinfron.ai/models','/models','https://infron.ai/?target=/models',
                    'https://infron.ai.invalid/models','https://infron.ai@other.org/models']:
            self.assertFalse(matches_url(url,'/models'))
        self.assertFalse(matches_url('https://infron.ai/models?q=glm-5.2-no','q=glm-5.2'))
        for s in SC.values():
            signals={f['trigger_field']:'false' for f in s['ux_probes']}
            for val, expected in [('false','invalid'),(True,'unsubstantiated'),(False,'clear')]:
                ev=evaluate_run(s,{'ux_signals':dict.fromkeys(signals,val)})
                self.assertFalse(ev['ux_findings'])
                self.assertTrue(all(state==expected for state in ev['ux_states'].values()))
        self.assertFalse(timestamps_valid({'steps':[]}))
        self.assertFalse(timestamps_valid(dict(started_utc='2026-12-19T00:00:00Z',
            ended_utc='2026-12-19T00:00:01Z',elapsed_ms=1000,steps=[
                dict(seq=i+1,action='open',url='https://infron.ai',ms=m) for i,m in enumerate([500,50])])))

    @unittest.skipUnless(NODE,'Node.js required')
    def test_report_batch_boundaries(self):
        self.assertIn('答案通过率 —',self.render()['hero'])
        old,_=self.submit([FAIL])
        rendered=self.render()
        self.assertIn('0 / 1 (0%)',rendered['hero'])
        self.assertNotIn('100%',rendered['hero'])
        self.assertNotIn('24/24',rendered['process'])
        self.submit([BLOCKED])
        self.assertIn('答案通过率 —',self.render()['hero'])
        self.submit([OK,FAIL,BLOCKED])
        rendered=self.render()
        self.assertIn('1 / 2 (50%)',rendered['hero'])
        self.assertIn('阻塞 1',rendered['hero'])
        self.assertIn('0 / 1 (0%)',rendered[old])
        self.assertNotIn('NaN',str(rendered))

    @unittest.skipUnless(NODE,'Node.js required')
    def test_paired_probe_failures_and_price_inversion(self):
        rows=json.loads(subprocess.check_output([NODE,HERE/'probe_pairs.mjs',HERE.parent]))
        self.assertEqual(len(rows),22)
        for a,b in zip(rows[::2],rows[1::2]):
            sid=a['sid']
            before,after=a['payload'],b['payload']
            self.assertEqual(evaluate_run(SC[sid],before)['status'],'PASS',a)
            ev=evaluate_run(SC[sid],after)
            if sid=='L02':
                self.assertIs(after['output']['category_filter_applied'],b['facts']['actual_image_only'])
                self.assertEqual(bool(ev['ux_findings']),not b['facts']['actual_image_only'])
            elif sid=='L10':
                reference=witnessed(after['pricing_snapshot'])
                self.assertEqual(evaluate_run(SC[sid],before,observation=reference)['passed_assertions'],2)
                self.assertEqual(evaluate_run(SC[sid],after,observation=reference)['passed_assertions'],4)
                self.assertIn('0.31',after['output']['flex_rank1_provider'])
                self.assertIn('Alibaba',after['output']['flex_rank1_provider'])
                tampered=deepcopy(after)
                tampered['output']['flex_rank2_provider']=tampered['output']['flex_rank2_provider'].replace('3.22','5.42')
                self.assertEqual(evaluate_run(SC[sid],tampered,observation=reference)['status'],'FAIL')
            elif sid=='L20':
                self.assertEqual(after['output']['drawer_overflow_px'],180)
                self.assertEqual(len(ev['ux_findings']),1)
            else:
                self.assertEqual(ev['status'],'FAIL',b)
                if sid=='L14':
                    before['output']['modified_budget_usd']=before['output']['default_budget_usd']+'0'
                    self.assertIn('预算修改前后必须不同',evaluate_run(SC[sid],before)['failures'])

    @patch('live_scenarios.runner.check_tools')
    @patch('live_scenarios.runner._browser')
    def test_partial_batch_preserved(self,browser,_):
        def call(js,timeout):
            if 'createTaskSpace' in js:
                d=Path(json.loads(js.split('],')[-1].split(');')[0]))
                (d/'L18.json').write_text(json.dumps(OK))
                return subprocess.CompletedProcess([],0)
            raise subprocess.TimeoutExpired('fixture',timeout)
        browser.side_effect=call
        run_ego_batch(self.db,spec='L18,L01,L02')
        self.assertEqual([r['status'] for r in load_batches(self.db)[0]['runs']],['PASS','BLOCKED','BLOCKED'])
        self.assertEqual(browser.call_count,2)

    @unittest.skipUnless(NODE and shutil.which('ffmpeg') and shutil.which('ffprobe'),'needs media tools')
    def test_capture_binding_and_challenge(self):
        folder=self.folder
        ffmpeg('-f','lavfi','-i','testsrc2=size=320x180:rate=4','-frames:v','4',str(folder/'%d.jpg'))
        cmd=[NODE,HERE/'live_media_fixture.mjs',folder]
        subprocess.run(cmd,check=True)
        r=json.loads((folder/'L18.json').read_text())
        b=create_batch(self.db,actor='automation',driver='fixture',model='test')
        result=_persist(self.db,b,SC['L18'],r,folder,internal=True)
        self.assertTrue(result['verified_pass'],result)
        self.assertEqual(load_batches(self.db)[0]['summary']['video_count'],1)
        html=export_live_report(self.db,folder/'test-only')
        self.assertEqual(len(list((html.parent/'videos').glob('*.mp4'))),1)
        self.assertIn('runVideo',html.read_text())
        self.db.execute("UPDATE live_runs SET output_json='{}'")
        self.assertFalse(load_batches(self.db)[0]['runs'][0]['verified_pass'])
        _,rows=self.submit([{**r,'video_path':'L18/capture.mp4','screenshot_path':'L18.jpg'}])
        self.assertFalse(rows[0]['verified_pass'])
        self.assertEqual(load_batches(self.db)[0]['summary']['video_count'],1)
        subprocess.run(cmd+['stop'],check=True)
        stop=json.loads((folder/'L18.json').read_text())
        self.assertTrue(stop['blocked'])
        self.assertIsNone(stop['capture'])
        self.assertFalse(stop['steps'])

