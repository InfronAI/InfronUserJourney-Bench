"""Supplemental findings must never influence baseline scores or leak private state."""
from copy import deepcopy
from unittest import TestCase

from gateway_bench import ROOT,STUDY
from gateway_bench.build import read
from gateway_bench.cards import materials
from gateway_bench.catalog import extension
from gateway_bench.model_drills import (align,fragmented,history,migrate_history,merge_tools,playback,
    ranking,rerank,reproduce,sample_log,transcript,versioning,window)
from gateway_bench.protocol import content,load_suite
from gateway_bench.trials import (EXPANSION,collect,local_observations,recording,validate_samples,
                                  validate_searches)


class AdditionalEvidence(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s=load_suite(ROOT/'suite.json',read(STUDY/'freeze.json'))
        cls.m=materials(cls.s)
        cls.x=extension(cls.s)
        cls.products=read(ROOT/'products.json')
        cls.lock=read(EXPANSION/'freeze.json')
        cls.packet=read(EXPANSION/'practice.json')
        cls.log=read(EXPANSION/'observations.json')
        cls.actor=read(EXPANSION/'execution.json')
        cls.trials,cls.assets=collect(cls.m,cls.x,cls.products)

    def test_local_checks_are_separate(self):
        keys={t['id'] for t in self.s['tasks']}
        for field in ('public','samples'):
            self.assertTrue(keys.isdisjoint(self.trials[field]))
        self.assertEqual(len(self.trials['samples']),30)
        self.assertEqual(set(self.trials['samples']),set(self.lock['coverage']['replay']))
        self.assertTrue(set(self.trials['public']).isdisjoint(self.trials['samples']))
        self.assertEqual(len(self.trials['searches']),3)
        self.assertNotIn('scores',self.trials)
        for row in self.trials['samples'].values():
            self.assertFalse({'site','product','state','score'}&row.keys())
        self.assertTrue(all(name.startswith('extension/') or name in
                            ('lab-observations.json','extension-evidence.json') for name in self.assets))
        self.assertTrue(all(not any(p in name for p in ('work/','@','token','login','private','..'))
                            for name in self.assets))

    def test_editor_boundary_and_local_calls(self):
        from gateway_bench.coverage import primary
        from gateway_bench.editor_checks import check_sessions
        items=self.trials['editors']
        self.assertEqual(set(items),{'A07','A11'})
        self.assertEqual(primary('A07',self.trials),'limited')
        self.assertEqual(primary('A11',self.trials),'client')
        self.assertEqual((items['A07']['calls'],items['A07']['marks']),(0,'???'))
        self.assertEqual([len(r['frames']) for r in [items['A07'],items['A11']]],[1,5])
        sessions=items['A11']['sessions']
        self.assertEqual([len(r['options']) for r in sessions],[2,1,2])
        self.assertEqual([r['match'] for r in sessions],[1,0,1])
        self.assertEqual(sum(len(r['calls']) for r in sessions),5)
        self.assertTrue(all(r['defaultConfirmed'] for r in sessions))
        for key,val in [('allow',True),('match',1),('calls',sessions[0]['calls']),
                        ('options',sessions[0]['options']),('defaultConfirmed',False),
                        ('time',sessions[0]['time']),('captured',False),('raw','')]:
            edited=deepcopy(sessions)
            edited[1][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):check_sessions(edited)

    def test_editor_evidence_cannot_widen_scope(self):
        import json
        from pathlib import Path
        from shutil import copytree
        from tempfile import TemporaryDirectory
        from gateway_bench.editor_checks import reviewed
        with TemporaryDirectory() as folder:
            base=Path(folder)
            copytree(EXPANSION/'editors',base/'editors')
            log=base/'editors'/'observations.json'
            original=read(log)
            for field,val in [('calls',1),('status','done'),('score',1),('marks','+++'),
                              ('summary','unexpected@example.org'),('access','granted'),('frames',[])]:
                edited=deepcopy(original)
                edited['cases']['A07'][field]=val
                log.write_text(json.dumps(edited))
                with self.subTest(field=field),self.assertRaises(ValueError):reviewed(base,self.lock,{})
            log.write_text(json.dumps(original))
            frame=base/'editors'/'A11-3.png'
            frame.write_bytes(frame.read_bytes()[:-1])
            with self.assertRaises(ValueError):reviewed(base,self.lock,{})

    def test_verified_workspace_receipts(self):
        from gateway_bench.onsite import validate, released_events
        from gateway_bench.coverage import primary
        records=read(EXPANSION/'onsite.json')
        tasks={t['id']:t for t in self.x['tasks']}
        rows=validate(records,self.lock,tasks,released_events())
        self.assertEqual(rows,self.trials['onsite'])
        self.assertTrue({'T01','T03'}<=rows.keys())
        for tid,row in rows.items():
            self.assertEqual(primary(tid,self.trials),'onsite')
            self.assertEqual(len(row['checks']),3)
            self.assertEqual(row['site'],'requesty')
            self.assertNotIn('score',row)
            self.assertIn('合成',row['summary']+row['limits']+''.join(row['checks']))
            self.assertNotIn(row['workspace'],content(self.packet['cards'][tid]))
            self.assertNotIn(row['receipts'][0]['sha256'],content(self.packet))

    def test_changed_scope_or_damaged_receipts_are_rejected(self):
        from gateway_bench.onsite import validate
        tasks={t['id']:t for t in self.x['tasks']}
        book=read(EXPANSION/'onsite.json')
        for key,value in [('site','infron'),('workspace','other'),('marks','123'),('checks',[]),
                          ('receipts',[]),('related',['T03']),('score',10),('summary','person@example.org')]:
            invalid=deepcopy(book)
            invalid['cases']['T03'][key]=value
            with self.subTest(field=key), self.assertRaises(ValueError):validate(invalid,self.lock,tasks)
        for key,value in [('sha256','x'),('at','2024-01-01T00:00:00Z'),('name','../work')]:
            invalid=deepcopy(book)
            invalid['cases']['T01']['receipts'][0][key]=value
            with self.subTest(field=key), self.assertRaises(ValueError):validate(invalid,self.lock,tasks)
        with self.assertRaises(ValueError):validate(book,self.lock,tasks,{})

    def test_single_request_examples(self):
        from gateway_bench.request_examples import examples, project
        from gateway_bench.onsite import released_events
        rows=examples()['rows']
        self.assertEqual(set(rows),{s+'-'+t for s in ('openrouter','requesty') for t in ('G03','G11')})
        for tid,status in [('G03',429),('G11',400)]:
            item=rows['openrouter-'+tid]
            self.assertEqual(item['status'],status)
            self.assertIsNone(item['usage'])
            self.assertEqual(item['match'],'digest')
        stream=rows['requesty-G11']
        self.assertEqual([stream[k] for k in ('events','fragments','log_first_ms','first_fragment_ms')],
                         [11,1,778,6081])
        self.assertEqual(rows['requesty-G03']['match'],'time-model-key-usage')
        self.assertEqual(sum(rows[k]['usage']['total'] for k in rows if k.startswith('requesty')),425)
        ev=released_events()
        if ev is not None:
            self.assertEqual(project(ev)['rows'],rows)
            for file,key in [('requesty-A-logs','sameClock'),('openrouter-upstream-pair','matched')]:
                changed=deepcopy(ev)
                changed['workspaces/'+file+'.json']['fields']['rows'][0][key]=False
                with self.assertRaises(ValueError):project(changed)
            self.assertNotIn('receipt_sha256',content(rows))

    def test_scope_and_replay_identity(self):
        for key,value in (('model','wrong'),('product','infron'),('when','2001-05-01T00:00:00Z'),
                          ('input_sha256','n/a'),('note',''),('marks','++'),('output_sha256','0'*64),
                          ('material','1'*64),('answer',{})):
            samples=deepcopy(self.trials['samples'])
            samples['F09'][key]=value
            with self.subTest(field=key),self.assertRaises(ValueError):
                validate_samples(samples,self.actor,self.packet)

    def test_search_rank_and_links(self):
        for key in ('wrong-term','off-page','host','other','landing'):
            checks=deepcopy(self.trials['searches'])
            task=checks['infron']
            if key=='wrong-term':task['checks']['code']['term']='n/a'
            if key=='off-page':task['phrase']=100
            if key=='host':task['checks']['code']['rows'][0]['target']='//invalid.example'
            if key=='other':task['checks']['phrase']['site']='openrouter'
            if key=='landing':task['checks']['phrase']['landing']['rank']=3
            with self.subTest(k=key),self.assertRaises(ValueError):
                validate_searches(checks,self.products)
        self.assertEqual(self.trials['searches']['infron']['phrase'],1)
        self.assertEqual(self.trials['searches']['requesty']['code'],2)
        self.assertIsNone(self.trials['searches']['openrouter']['phrase'])

    def test_supporting_video(self):
        group=self.trials['public']['T08']
        self.assertEqual(set(group),set(self.products))
        for site,v in group.items():
            self.assertEqual(v['queries'],0)
            self.assertTrue(v['supplement'])
            self.assertEqual(v['actions'],4 if site=='openrouter' else 3)
            self.assertTrue(v['movie'] in self.assets and v['record'] in self.assets)
            self.assertEqual(v['refs'][0],0)
        task=next(t for t in self.x['tasks'] if t['id']=='T08')
        for k,v in [('recordHash','0'*64),('refs',[1,2,1000]),('maxLuma',3.1),
                    ('also',[[2],[],[]]),('also',[[],[6],[]]),('also',[[],[],[2,2]]),
                    ('take',True),('take',0),('retake','不匹配的重录说明')]:
            meta={**self.log['public']['T08']['infron'],k:v}
            with self.subTest(k=k),self.assertRaises(ValueError):
                recording(EXPANSION,'T08','infron',meta,self.lock,task,self.products['infron'],{})

    def test_program_evidence(self):
        data=local_observations(self.m,self.x)
        self.assertEqual(len(data['cases']),25)
        self.assertEqual(sum(v['requests'] for v in data['cases'].values()),43)
        self.assertEqual(data['cases']['M01']['requests'],7)
        self.assertEqual(data['cases']['M01']['evidence']['references'],[0,0,1,1])
        self.assertEqual(data['cases']['A14']['requests'],4)
        self.assertTrue(data['cases']['A14']['evidence']['multipart'])
        self.assertEqual(sum(sum(v['checks']) for v in data['cases'].values()),75)
        self.assertTrue(set(data['cases']).isdisjoint(self.trials['samples']))
        def evidence(tid):return data['cases'][tid]['evidence']
        self.assertEqual([x['requests'][0]['model'] for x in evidence('A03')['runs']],['beta-v2','alpha-v1'])
        self.assertTrue(evidence('A10')['restored'])
        self.assertFalse(evidence('A10')['remote'])
        self.assertEqual(evidence('A13')['reads'],1)
        self.assertEqual(evidence('A14')['ends'],['stop','end_turn'])
        self.assertEqual(evidence('A15')['lookups'],1)
        self.assertEqual(evidence('A16')['executed'],['lookup'])
        self.assertEqual(evidence('M01')['ends'][-1],'incomplete')
        self.assertEqual(evidence('M07')['widths'],[1536,3072])
        self.assertEqual(evidence('M11')['pages'][1]['images'],1)
        self.assertEqual(evidence('M03')['accepted'],1)


    def test_cli_exit_does_not_guarantee_completion(self):
        pair=self.trials['local']['cases']['A08']['evidence']
        for name,reason in [('omittedField','aborted'),('corrected','completed')]:
            row=pair[name]
            self.assertEqual(row['execution']['exit'],0)
            self.assertEqual(row['execution']['reason'],reason)
            self.assertEqual(row['execution']['missingVerifiedField'],name=='omittedField')
            self.assertTrue(row['restored'] and row['expectedChange'] and row['unchangedBeforeApproval'])
            self.assertEqual(row['diff'],['guide.md'])
            self.assertEqual([v['model'] for v in row['timeline']],['plan-fixture','edit-fixture','edit-fixture'])
            self.assertTrue(row['timeline'][2]['verifiedBeforeFinish'])
            self.assertIn('verified',row['timeline'][2]['finishFields'])

    def test_continue_paths_and_config(self):
        rows=self.trials['local']['cases']
        cfg=rows['A12']['evidence']
        self.assertEqual(cfg['error'],'models[0].provider')
        self.assertEqual(cfg['reloaded'],[cfg['rollback']])
        self.assertTrue(cfg['unchanged'])
        result=rows['A09']['evidence']
        self.assertEqual(result['typeErrors'],[])
        self.assertIn(2322,result['negativeTypeErrors'])
        self.assertEqual([v['status'] for v in result['requests']],[404,200,200])
        self.assertEqual([v['path'] for v in result['requests']],
                         ['/code/fim/completions','/code/v1/fim/completions','/chat/v1/chat/completions'])

    def test_local_retrieval_and_retry_isolation(self):
        from gateway_bench.dify_probe import reference
        rows=self.trials['local']['cases']
        rag=rows['A17']['evidence']
        self.assertEqual([r['retrieved'] for r in rag['runs']],['D2','D2'])
        self.assertEqual([v['tokens'] for v in rag['requests']],[5,5,5,5,16,5,16])
        self.assertEqual(reference({'D1':1,'D2':2},[[0,1],[1,0]],[1,0]),'D2')
        with self.assertRaises(ValueError):reference({'D1':1},[[0,1]],[1])
        with self.assertRaises(ValueError):reference({'D1':1},[],[1])
        flow=rows['A18']['evidence']
        self.assertFalse(flow['active'])
        self.assertEqual(flow['errors'],[{'id':'J2','node':'Check','field':'category','item':1}])
        self.assertEqual(flow['writes'],['J1','J2'])
        self.assertEqual([r['id'] for r in flow['attempts']],['J1','J2','J2','J2'])
        self.assertEqual(flow['remaining'],0)


class LocalProtocols(TestCase):
    def test_repeatable_exercises(self):
        data=read(ROOT/'lab-observations.json')['cases']
        for run in [history,fragmented,window,versioning,ranking,transcript,playback,sample_log,reproduce]:
            result=run()
            saved=data[result['id']]
            with self.subTest(task=result['id']):
                self.assertEqual(content(result['evidence']),content(saved['evidence']))
                self.assertEqual(result['checks'],[True,True,True])

    def test_bad_tool_indices(self):
        ok=[('P','quote','{"sku":7}',True)]
        for parts,results in [([('P','quote','{"sku":true}',True)],[('P',1,'USD')]),
                (ok,[('P',1,'件')]),(ok,[]),(ok,[('Q',1,'USD')]),
                (ok+ok,[]),([('P','quote','{"sku":',False)],[])]:
            with self.assertRaises(ValueError):
                merge_tools(parts,results)

    def test_boundaries(self):
        with self.assertRaises(ValueError):migrate_history([{'type':'function_call','completed':False}])
        with self.assertRaises(ValueError):align([(0,1,[(1,2,'too late')])])
        for index in [0,-1,None,2,1.5,True]:
            with self.assertRaises(ValueError):
                rerank([{'id':'A'},{'id':'B'}],[(0,.9),(index,.3)])
        self.assertEqual(sample_log()['evidence']['every10']['failures'],[])
        self.assertEqual(sample_log()['evidence']['failuresPlusEvery10']['failures'],[7,23,91])
        self.assertEqual(window()['evidence']['after'],7104)

