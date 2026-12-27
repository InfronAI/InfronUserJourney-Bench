"""Catalog coverage, separation from scoring and fault-injection regression tests."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from io import BytesIO
import json
from unittest import TestCase
from zipfile import ZipFile

from gateway_bench import ROOT,STUDY
from gateway_bench.build import safe
from gateway_bench.scope import RETIRED
from gateway_bench.cards import materials
from gateway_bench.catalog import CATALOG_PACK,combined,extension,observations,participant_files,validate
from gateway_bench.protocol import digest,load_suite
from gateway_bench.recovery import Batch,Breaker,drills,fallback,nested,restart_stream,resume_job,retry,rollout,rotate


class CatalogTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lock=json.loads((STUDY/'freeze.json').read_text())
        cls.suite=load_suite(ROOT/'suite.json',cls.lock)
        cls.x=extension(cls.suite)

    def test_frozen_study_is_unchanged(self):
        original=deepcopy(self.suite)
        all_tasks=safe(combined(self.suite,self.x))
        self.assertEqual(self.suite,original)
        self.assertEqual(all_tasks['frozen_sha256'],self.lock['sha256'])
        self.assertEqual(all_tasks['counts'],{'frozen':41,'pending':69})
        self.assertEqual(len(all_tasks['scenes']),27)
        self.assertEqual(len({t['id'] for t in all_tasks['tasks']}),110)
        self.assertTrue(all(t['status']=='pending' for t in all_tasks['tasks'][41:]))
        self.assertTrue(set(self.lock['orders']).isdisjoint(t['id'] for t in self.x['tasks']))

    def test_extension_is_rejected_on_drift(self):
        for mutation in ('actions','criteria','repeat','missing','drift','status','sensitive','route','step','label','role','evidence'):
            x=deepcopy(self.x)
            t=x['tasks'][0]
            if mutation in ('actions','criteria'):t[mutation].pop()
            if mutation=='repeat':t['goal']=self.suite['tasks'][0]['goal']
            if mutation=='missing':x['tasks'].pop()
            if mutation=='drift':t['id']='G01'
            if mutation=='status':x['status']='passed'
            if mutation=='sensitive':t['input']='demo@example.org'
            if mutation=='route':x['diagnostics']['routes'][0]['recover']=['T01']
            if mutation=='step':x['diagnostics']['routes'][0]['steps'].pop()
            if mutation=='label':x['diagnostics']['rubric'][2].pop()
            if mutation=='role':t['role']='unmapped'
            if mutation=='evidence':t['evidence']=' '
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                validate(self.suite,x)

    def test_routes_connect_findings_to_diagnosis_and_recovery(self):
        flows={v['id']:v for v in self.x['diagnostics']['routes']}
        self.assertEqual(len(flows),24)
        self.assertEqual(flows['challenge']['recover'],['R03','R04','R05'])
        self.assertIn('cf-mitigated',flows['challenge']['aliases'])
        self.assertIn('F08',flows['412']['check'])
        self.assertIn('T05',flows['member']['trace'])
        self.assertIn('T10',flows['first-token']['trace'])
        self.assertEqual(flows['429']['check'],['F09','F10'])
        self.assertIn('T07',flows['empty']['trace'])
        self.assertIn('R06',flows['stream']['recover'])
        self.assertIn('R05',flows['billing']['recover'])
        self.assertIn('T05',flows['debug']['trace'])
        self.assertEqual(len(self.x['diagnostics']['rubric']),5)

    def test_turnstile_codes_do_not_change_api_routes_or_add_site_results(self):
        info=self.x['diagnostics']['turnstile']
        self.assertEqual(len(info['groups']),8)
        for mutation in ('duplicate','missing','unrelated','source','missing-action'):
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                x=deepcopy(self.x)
                d=x['diagnostics']['turnstile']
                codes=d['groups'][0]['codes']
                if mutation=='duplicate':codes.append(codes[0])
                if mutation=='missing':d['groups'].pop()
                if mutation=='unrelated':codes.append('401')
                if mutation=='source':d['links'][0][1]='https://example.org'
                if mutation=='missing-action':d['groups'][-1]['next']=''
                validate(self.suite,x)

    def test_retest_research_preserves_the_measured_status_and_blind_cards(self):
        from gateway_bench.retests import snapshot
        rows=snapshot(self.suite)['rounds'][1]['rows']
        notes=self.x['notes']['followupGuides']
        self.assertEqual(len(notes),9)
        files=participant_files(materials(self.suite),self.x)
        with ZipFile(BytesIO(files[CATALOG_PACK])) as z:
            for item in notes:
                tid=item['task']
                self.assertEqual(rows[tid][item['site']]['status'],'partial')
                self.assertNotIn('status',item)
                for suffix in ('json','html'):
                    data=z.read('JourneyBench-participants/'+tid+'.'+suffix)
                    self.assertNotIn(item['fact'].encode(),data)
                    for _,link in item['links']:self.assertNotIn(link.encode(),data)
        for corruption in ('missing','swapped','score','unknown','blank'):
            with self.subTest(corruption=corruption),self.assertRaises(ValueError):
                x=deepcopy(self.x)
                examples=x['notes']['followupGuides']
                if corruption=='missing':examples.pop()
                if corruption=='swapped':examples[0]['links'][0][1]='https://docs.requesty.ai/quickstart'
                if corruption=='score':examples[0]['status']='done'
                if corruption=='unknown':examples[0]['task']='G99'
                if corruption=='blank':examples[0]['limit']=''
                validate(self.suite,x)

    def test_failure_notes_use_real_cases_without_assigning_scores(self):
        from gateway_bench.request_examples import examples
        notes=self.x['diagnostics']['failureNotes']
        for code,item in notes.items():
            actual=examples()['rows']['openrouter-'+item['task']]
            self.assertEqual(actual['status'],int(code))
            self.assertIn(str(actual['elapsed_ms']),item['review']['关联证据'])
            self.assertIn(str(actual['log_ms']),item['review']['关联证据'])
            self.assertNotIn('score',item)
        for corruption in ('missing','swapped','score','broken','blank'):
            with self.subTest(corruption=corruption),self.assertRaises(ValueError):
                x=deepcopy(self.x)
                item=x['diagnostics']['failureNotes']['400']
                if corruption=='missing':del item['review']['检索说明']
                if corruption=='swapped':item['task']='G03'
                if corruption=='score':item['score']=10
                if corruption=='broken':item['drills']=['R98']
                if corruption=='blank':item['proposal']='  '
                validate(self.suite,x)

    def test_participant_packet_has_no_answer_key(self):
        files=participant_files(materials(self.suite),self.x)
        with ZipFile(BytesIO(files[CATALOG_PACK])) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(set(z.namelist())),221)
            prefix='JourneyBench-participants/'
            manifest=z.read(prefix+'SHA256SUMS').decode().splitlines()
            self.assertEqual(len(manifest),220)
            for line in manifest:
                checksum,key=line.split('  ',1)
                raw=z.read(prefix+key)
                self.assertEqual(digest(raw),checksum)
                if key.endswith('.json'):
                    card=safe(json.loads(raw))
                    self.assertEqual(card['exposure'],'unassisted')
                    self.assertFalse(set(card['task']) & {'criteria','actions','evidence','search','bar','alternative'})
            for tid in RETIRED:
                self.assertNotIn('cards/'+tid+'.html',files)
                self.assertNotIn(prefix+tid+'.json',z.namelist())
            for t in self.x['tasks']:
                if t['id'] in RETIRED:continue
                doc=files['cards/'+t['id']+'.html']
                self.assertIn('<title>JourneyBench</title>',doc)
                self.assertIn(t['title'],doc)
                self.assertNotIn(t['criteria'][0],doc)
                self.assertNotIn(t['actions'][1],doc)
                self.assertNotIn('script>',doc)
                self.assertEqual(z.read(prefix+t['id']+'.html').decode(),doc)

    def test_real_client_loopback_observations(self):
        data=safe(observations())
        self.assertEqual(data['scope'],'loopback')
        self.assertEqual(set(r['client'] for r in data['results']),{'codex','claude'})
        self.assertEqual({x['fixture_status'] for x in data['errors']},{400,401,403,429})
        for row in data['errors']:
            self.assertEqual(row['requests'],len(row['attempts']))
            self.assertFalse(row['checks']['capped'])
            if row['checks']['recovered']:
                self.assertEqual(row['fixture_status'],429)
                self.assertEqual([a['http'] for a in row['attempts']],[429,429,200])
                first,second,third=[a['at_ms'] for a in row['attempts']]
                self.assertGreaterEqual(second-first,2000)
                self.assertGreaterEqual(third-second,4000)

    def test_examples_are_separate_from_the_participant_answer(self):
        self.assertEqual(len(self.x['examples']),30)
        self.assertEqual(len(self.x['notes']['guides']),36)
        files=participant_files(materials(self.suite),self.x)
        for tid,example in self.x['examples'].items():
            doc=files['cards/'+tid+'.json']
            card=json.loads(doc)
            self.assertEqual([v[0] for v in card['materials'][0]['rows']],example['sample'].splitlines())
            self.assertNotIn(example['inspect'],doc)
            self.assertNotIn(example['resolve'],doc)
        for tid,guide in self.x['notes']['guides'].items():
            if tid in RETIRED:continue
            self.assertNotIn(guide['check'],files['cards/'+tid+'.json'])
        bad=deepcopy(self.x)
        bad['notes']['guides']['A01']['links']=['file:///tmp/test']
        with self.assertRaises(ValueError):
            validate(self.suite,bad)

    def test_media_sources_remain_in_moderator_material_only(self):
        files=participant_files(materials(self.suite),self.x)
        for tid in ('M12','M16'):
            entries=self.x['notes']['guides'][tid]['siteNotes']
            self.assertEqual(set(entries),{'infron','openrouter','requesty'})
            for filename,doc in files.items():
                if filename.endswith(('/'+tid+'.json','/'+tid+'.html')):
                    for m in entries.values():
                        self.assertNotIn(m['check'],doc)
                        for label,url in m['links']:
                            self.assertNotIn(url,doc)

    def test_media_sources_reject_missing_evidence_or_mixed_sites(self):
        for mutation in ('date','site','extra','path','account','fragment','parameter','host','blank','duplicate','text'):
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):
                x=deepcopy(self.x)
                guides=x['notes']['guides']
                notes=guides['M16']['siteNotes']
                links=notes['openrouter']['links']
                link=links[0]
                if mutation=='date':x['notes']['mediaReviewed']='2026-02-30'
                if mutation=='site':del notes['infron']
                if mutation=='extra':guides['M01']['siteNotes']=notes
                if mutation=='path':link[1]='https://openrouter.ai/'
                if mutation=='account':link[1]='https://user@openrouter.ai/docs'
                if mutation=='fragment':link[1]+='#private'
                if mutation=='parameter':link[1]+='?q=other'
                if mutation=='host':link[1]=notes['requesty']['links'][0][1]
                if mutation=='blank':link[0]='   '
                if mutation=='duplicate':links.append(link)
                if mutation=='text':notes['requesty']['limit']=''
                validate(self.suite,x)

    def test_separate_account_scope_docs(self):
        references=self.x['notes']['membershipGuide']
        self.assertEqual(len(references),3)
        for n in range(3):
            x=deepcopy(self.x)
            x['notes']['membershipGuide'][n]['url']='https://example.org/'
            with self.assertRaises(ValueError):validate(self.suite,x)

    def test_drills_link_each_recovery_case_once(self):
        rows=safe(drills())
        self.assertEqual(rows,drills())
        self.assertEqual([r['id'] for r in rows],[t['id'] for t in self.x['tasks'] if t['id'].startswith('R')])
        self.assertEqual(sum(len(r['checks']) for r in rows),36)
        self.assertTrue(all(r['passed'] and all(r['checks']) for r in rows))


class RecoveryPolicyTests(TestCase):
    def test_retry_after_and_budget_stop(self):
        self.assertEqual(retry([(429,2),(429,4),(200,None),(500,None)],limit=4,deadline=9)['at_seconds'],[0,2,6])
        self.assertEqual(retry([(503,None)]*4,limit=4,deadline=5,jitter=.2)['at_seconds'],[0,1.2,3.4])
        for wait in (4,5,-1,float('nan')):
            self.assertEqual(retry([(429,wait),(200,None)],limit=2,deadline=4)['at_seconds'],[0])
        with self.assertRaises(ValueError):
            retry([(500,None)],limit=0,deadline=1)
        self.assertEqual(len(nested(3,2,3)['attempts']),3)
        self.assertEqual(nested(3,2,0)['attempts'],[])

    def test_policy_fails_closed_on_unknown_values(self):
        for val in (True,0.1,0,-1,float('nan')):
            with self.assertRaises(ValueError):retry([(429,1)],limit=val,deadline=3)
        for val in (-1,float('nan'),float('inf'),False):
            with self.assertRaises(ValueError):fallback([('B',{'price':1,'fee':0})],budget=val)
        for key,a,b in [('training',0,False),('region',True,1),('retention_days',False,0)]:
            self.assertFalse(fallback([('B',{key:a})],required={key:b})['calls'])
        for code in (202,204,206):
            self.assertFalse(retry([(code,None),(200,None)],limit=3,deadline=5)['delivered'])
        for k in ((0,1,4),(1,-2,3),(1,1,-3),(1,2,True)):
            with self.assertRaises(ValueError):nested(*k)
        with self.assertRaises(ValueError):Breaker(0)
        with self.assertRaises(ValueError):Breaker(2,-1)
        self.assertEqual(rollout([])['verified_share_pct'],0)
        self.assertEqual(rollout([Batch(0)])['verified_share_pct'],10)
        self.assertEqual(rollout([Batch(0)]*4)['verified_share_pct'],100)

    def test_non_retryable_and_version_change(self):
        for status in (400,401,403,422):
            r=retry([(status,None),(200,None)],limit=8,deadline=30)
            self.assertEqual((r['last_status'],r['delivered']),(status,0))
        self.assertEqual(rotate(['v1']*5,True)['reloads'],0)
        self.assertEqual(rotate(['v2'],False)['reloads'],0)
        self.assertEqual(rotate(['v2','v3'],True)['reloads'],1)

    def test_no_duplicate_delivery(self):
        job=resume_job(['处理中','完成','完成'])
        self.assertEqual([job[f] for f in ('submits','delivered','billed','lookups')],[1,1,1,2])
        self.assertEqual(resume_job(['未知','完成'])['delivered'],0)
        self.assertEqual(resume_job(['处理中']*50)['lookups'],2)
        self.assertEqual(restart_stream(['甲','乙'],['甲','乙','丙'],False)['display'],'甲乙')
        self.assertEqual(restart_stream(['甲','乙'],['甲','乙','丙'],True)['display'],'甲乙丙')

    def test_unknown_or_paid_models_rejected(self):
        candidates=[('未知',{}),('缺手续费',{'price':0}),('负值',{'price':-1,'fee':0}),
                    ('付费',{'price':0,'fee':0.01}),('缺区域',{'price':0,'fee':0})]
        self.assertEqual(fallback(candidates,budget=0,required={'region':1})['calls'],[])
        candidates.append(('可用',{'price':0,'fee':0,'region':1}))
        self.assertEqual(fallback(candidates,budget=0,required={'region':1})['calls'],['可用'])
        self.assertFalse(fallback([('未知',{})],required={'training':False})['calls'])

    def test_one_half_open_admission(self):
        b=Breaker()
        for t in (0,1,2):b.finish(t,False)
        self.assertFalse(b.admit(31.99))
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(b.admit,[32]*50)),1)
        b.finish(32,False)
        self.assertFalse(b.admit(61))
        self.assertTrue(b.admit(62))
        b.finish(62,True)
        self.assertTrue(b.admit(63))

    def test_rollout_stops_at_first_regression(self):
        for bad in (Batch(2),Batch(0,latency_ms=301),Batch(0,unit_cost=.0001)):
            plan=rollout([Batch(1),bad,Batch(0)])
            self.assertEqual(len(plan['history']),2)
            self.assertEqual(plan['alerts'],1)
            self.assertEqual(plan['verified_share_pct'],10)
        with self.assertRaises(ValueError):
            rollout([Batch(2,count=1)])

