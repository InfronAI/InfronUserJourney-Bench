"""Single-question execution and publication without live calls or account changes."""
from decimal import Decimal
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest

from gateway_bench.local_settings import InvalidSettings
from gateway_bench.retest_calls import dependencies
from gateway_bench.retest_service import Retests, save, reserve, settle, read
from gateway_bench.faq_run import FOLDER, NAME
from gateway_bench.retest_worker import compare_charge, isolate
from serve_report import HOST, ReportHandler


class SingleRunTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Path(self.temp.name)
        self.bank = self.fixture('R01','G01')
        self.calls = []

    @staticmethod
    def fixture(*keys):
        return {'rows':{k:{} for k in keys},'questions':{
            k:dict(id=k,criteria=['模型','用量','计费']) for k in keys}}

    def probe(self, key, bank, store, progress):
        self.calls.append(key)
        progress('film')
        token = str(len(self.calls))*32
        folder = store/'media'/key/token
        folder.mkdir(parents=True)
        (folder/(key+'.mp4')).write_bytes(b'abcdef')
        from gateway_bench.protocol import digest
        from gateway_bench.acceptance import evaluate
        stem=f'local-runs/{key}/{token}/{key}'
        steps=[dict(seq=i+1,ms=i*3000,still=i*3000+100,label=f'步骤 {i}') for i in range(20)]
        assertions=evaluate(bank['questions'][key]['criteria'],[(True,'模型 A','返回体'),
                              (True,'20 token','回执'),(True,'0 美元','账单')])
        path=folder/(key+'.json')
        save(path,dict(steps=steps,assertions=assertions,receipts=[]))
        return dict(id=key,token=token,assertions=assertions,status='没问题',scope='计费核对',
                    next='保存凭据摘要',reviewedAt='2026-12-25T02:30:00Z',observations={'count':1},
                    receipts=[],recording=dict(movie=stem+'.mp4',record=stem+'.json',pages=20,clicks=20,
                    steps=steps,durationMs=60000,sha256=digest(b'abcdef'),recordSha256=digest(path.read_bytes())))

    def wait(self, target):
        until = time.monotonic()+3
        while time.monotonic()<until:
            snapshot = target.handle({'op':'state'})
            if snapshot['job']['state']!='running':
                return snapshot
            time.sleep(.01)
        self.fail('job did not end')

    def test_duplicate_click_partial_failure_and_restart(self):
        release = threading.Event()
        def slow(*args):
            release.wait(2)
            return self.probe(*args)
        service = Retests(self.store,slow,self.bank)
        for bad in ({'op':'start'}, {'op':'start','id':'R02'}, {'op':'start','id':'../G01'},
                    {'op':'start','id':'R01','command':'invalid'}, {'op':'start','id':[]}):
            with self.assertRaises(InvalidSettings):
                service.handle(bad)
        request = {'op':'start','id':'R01'}
        self.assertEqual(service.handle(request)['job']['state'],'running')
        self.assertEqual(service.handle({'op':'start','id':'G01'})['job']['id'],'R01')
        release.set()
        first = self.wait(service)
        self.assertEqual(self.calls,['R01'])
        self.assertEqual(set(first['latest']),{'R01'})
        self.assertNotIn('latest',service.handle({'op':'state','revision':first['revision']}))
        def fail(key,bank,store,progress):
            progress('calls')
            raise RuntimeError('not for public output')
        service = Retests(self.store,fail,self.bank)
        service.handle(request)
        failed = self.wait(service)
        self.assertEqual(failed['job']['state'],'failed')
        self.assertNotIn('not for public output',json.dumps(failed))
        self.assertEqual(first['latest'],failed['latest'])
        service = Retests(self.store,self.probe,self.bank)
        service.handle({'op':'start','id':'G01'})
        second = self.wait(service)
        self.assertEqual(first['latest']['R01'],second['latest']['R01'])
        service.handle(request)
        third = self.wait(service)
        self.assertNotEqual(first['latest']['R01'],third['latest']['R01'])
        self.assertEqual(second['latest']['G01'],third['latest']['G01'])

    def test_local_policy_replay_stays_out_of_gateway_records(self):
        from gateway_bench.policy_tests import KEYS, replay_plans
        data = self.fixture(*KEYS)
        for q in data['questions'].values():
            q['question']='本地测试 '+q['id']
            q['boundary']='只在本地回放。'
        results = replay_plans(data['questions'])
        self.assertEqual(len(results),13)
        self.assertTrue(all(len(v['assertions'])==3 for v in results.values()))
        self.assertEqual(results['R10']['control'],{'probes':1,'after':[False,True]})
        service=Retests(self.store,self.probe,data)
        receipt=service.handle({'op':'replay','id':'R01'})['policy']
        self.assertEqual(receipt['observed']['at_seconds'],[0,2,6])
        self.assertEqual(receipt,service.handle({'op':'state','id':'R01'})['policy'])
        self.assertEqual(service.current['latest'],{})
        self.assertFalse(self.calls)
        with self.assertRaises(InvalidSettings):
            service.handle({'op':'replay','id':'API02'})

    def test_unsupported_run_never_reserves_budget(self):
        from gateway_bench.retest_service import perform
        with self.assertRaisesRegex(InvalidSettings, '未启动调用'):
            perform('G01', self.bank, self.store, self.fail)
        self.assertEqual(list(self.store.iterdir()), [])

    def test_incomplete_attempts_never_supersede_a_valid_record(self):
        start = {'op':'start','id':'R01'}
        service = Retests(self.store,self.probe,self.bank)
        service.handle(start)
        saved = self.wait(service)['latest']
        self.assertIn('R01', saved)
        for defect in ('missing','status','digest','proof','criteria','timeline'):
            def incomplete(*args):
                row = self.probe(*args)
                if defect=='missing':
                    row['assertions'].pop()
                elif defect=='status':
                    row['status']='有问题'
                elif defect=='digest':
                    row['recording']['sha256']='0'*64
                elif defect=='proof':
                    row['assertions'][1]['proof']=''
                elif defect=='criteria':
                    row['assertions'][1]['expected']='过期要求'
                else:
                    row['recording']['steps'][1]['label']='错误步骤'
                return row
            with self.subTest(defect=defect):
                service = Retests(self.store,incomplete,self.bank)
                service.handle(start)
                failed = self.wait(service)
                self.assertEqual(failed['job']['state'],'failed')
                self.assertEqual(failed['latest'],saved)
                self.assertEqual(Retests(self.store,self.probe,self.bank).current['latest'],saved)

    def test_same_origin_and_video_ranges(self):
        with ThreadingHTTPServer((HOST,0),ReportHandler) as server:
            server.retest = Retests(self.store,self.probe,self.bank)
            t = threading.Thread(target=server.serve_forever,daemon=True)
            t.start()
            try:
                host = f'{HOST}:{server.server_port}'
                headers = {'Content-Type':'application/json','X-JourneyBench':'retest','Origin':'http://'+host}
                def http(verb,path,headers,body=None):
                    c = HTTPConnection(host,timeout=4)
                    c.request(verb,path,body=body,headers=headers)
                    response = c.getresponse()
                    status,payload = response.status,response.read()
                    c.close()
                    return status,payload
                data = json.dumps({'op':'start','id':'R01'})
                for bad in ({'Origin':'null'},{'X-JourneyBench':'settings'},{'Sec-Fetch-Site':'cross-site'}):
                    self.assertEqual(http('POST','/_local/retest',headers|bad,data)[0],403)
                self.assertFalse(self.calls)
                self.assertEqual(http('POST','/_local/retest',headers,data)[0],200)
                result = self.wait(server.retest)
                path = '/gw/local-runs/R01/'+result['latest']['R01']['token']+'/'
                self.assertEqual(http('GET',path+'R01.mp4',{'Range':'bytes=2-4'}),(206,b'cde'))
                for name in ('G01.mp4','mail.py','steps.json','../latest.json'):
                    self.assertEqual(http('GET',path+name,{})[0],404)
            finally:
                server.shutdown()
                t.join()

    def test_budget_reserves_unknown_costs_and_includes_prerequisites(self):
        used = reserve(self.store,Decimal('1'),Decimal('.50'))
        with self.assertRaises(InvalidSettings):
            reserve(self.store,Decimal('1'),Decimal('.60'))
        (self.store/'events').mkdir()
        save(self.store/'events/Q01.json',{'reserved':'.10','billMatched':False})
        settle(self.store,self.store,used,Decimal('.50'))
        self.assertEqual(Decimal(read(self.store/'budget.json')['used']),Decimal('.10'))
        self.assertEqual(dependencies(['E01Q']),['E01','E01Q'])
        self.assertEqual(dependencies(['H42']),['H31','H41','H42'])
        self.assertEqual(dependencies(['Q01']),['Q01'])
        self.assertEqual(dependencies([]),[])
        bank = read(FOLDER/(NAME+'.json'))
        for row in bank['rows'].values():
            self.assertTrue(set(row['calls'])<=set(dependencies(row['calls']))<=bank['events'].keys())

    def test_discount_matches_actual_route_and_precision(self):
        event = dict(id='U01',providerSeen='azure',prompt_tokens=21,completion_tokens=1,meteredUsd='0.000008')
        detail = dict(prompt_tokens=21,completion_tokens=1,terms={'discount_rate':.8},
                      original_price_usd=.00001,real_cost_usd=.000008)
        listing = ('Azure Tier: Standard Pricing Input $0.32 / 1M tokens Output $1.28 / 1M tokens '
                   'Input: 20% off Output: 20% off Data privacy')
        rates = {k:dict(amount=v,unit='M/Tokens') for k,v in [('input','0.32'),('output','1.28')]}
        providers = [dict(provider_slug='azure',service_tier='standard',effective_pricing=dict(rates=rates))]
        self.assertTrue(compare_charge(event,detail,listing,providers)[1])
        self.assertFalse(compare_charge(event,detail,listing.replace('20%','30%'),providers)[1])
        self.assertFalse(compare_charge(event,detail|dict(real_cost_usd=.000009),listing,providers)[1])

    def test_only_explicit_preset_consent_can_start_temporary_changes(self):
        service = Retests(self.store,self.probe,self.fixture('API02'))
        for value in (None,False,1,'yes'):
            with self.assertRaises(InvalidSettings):
                service.handle({'op':'start','id':'API02','temporaryPreset':value})
        self.assertEqual(self.calls,[])
        service.handle({'op':'start','id':'API02','temporaryPreset':True})
        self.assertEqual(self.wait(service)['job']['state'],'done')
        self.assertEqual(self.calls,['API02'])

    def test_preset_recheck_with_matched_logs_and_missing_evidence(self):
        from gateway_bench.preset_calls import CASES, MODEL, judge, payload, result
        events=self.store/'events'
        events.mkdir()
        (self.store/'checks').mkdir()
        plan=dict(token='f'*32)
        slug='custom-jb-preset-'+plan['token'][:10]
        sample=read(FOLDER/(NAME+'.json'))['rows']['API02']['presetReview']
        data=dict(resourcesCleared=True,conflict=True,locked=True,readback={'model':True},logs={},
                  azure=sample['changes']['azure']['at'],openai=sample['changes']['openai']['at'])
        for i in CASES:
            e=sample['requests'][i]
            call=payload(i,slug)
            self.assertEqual(call,{**e['input'],**({'preset':slug} if 'preset' in e['input'] else {})})
            log=e['dashboard']
            data['logs'][e['id']]=dict(price=log['price'],provider=e.get('provider'),policy=True,
                                       rejected=bool(log.get('all404')))
            detail=dict(real_cost_usd=e['charged'],prompt_tokens=e['prompt_tokens'],completion_tokens=e['completion_tokens'])
            obj=dict(provider=e.get('provider'),model=MODEL,choices=[dict(message={'content':e.get('answer')})],
                     service_tier=e.get('tier'),error=log.get('reason',''))
            provider,output,checks=judge(i,e['http'],obj,detail)
            self.assertEqual(all(checks.values()),i!=9)
            save(events/(e['id']+'.json'),dict(id=e['id'],input=json.dumps(call),at=e['at'],meteredUsd=e['charged'],
                 checks=checks,ref=e['ref'],providerSeen=provider,output=output,billMatched=True,http=e['http']))
        self.assertFalse(all(judge(5,404,{'error':'unknown preset'},dict(real_cost_usd=0,
                             prompt_tokens=0,completion_tokens=0))[2].values()))
        file=self.store/'checks/preset.json'
        save(file,data)
        rec={'steps':[{}]}
        row=result(self.store,plan,rec)
        self.assertEqual(row['status'],'有问题')
        self.assertEqual([e['id'] for e in row['receipts'] if not e['pass']],['PS9'])
        from datetime import datetime, timedelta
        for n,target in ((7,'openai'),(9,'azure')):
            example=read(events/f'PS{n}.json')
            start=datetime.fromisoformat(example['at'])
            for i in range(1,6):
                code=f'PT{n}-{i:02d}'
                stamp=(start+timedelta(milliseconds=500*i)).isoformat(timespec='milliseconds')
                save(events/(code+'.json'),dict(example,id=code,at=stamp,providerSeen=target,ref=code,
                     checks=dict(example['checks'],选路=True),**{'pass':True}))
        timed=result(self.store,dict(plan,timing=True),rec)
        self.assertEqual(len(timed['receipts']),20)
        self.assertEqual(timed['timing'][0]['stableMs'],3584)
        self.assertEqual(timed['timing'][1]['lastOldMs'],2964)
        self.assertEqual(timed['timing'][1]['stableMs'],3464)
        save(file,dict(data,resourcesCleared=False))
        with self.assertRaises(AssertionError):
            result(self.store,plan,rec)
        data['logs']['PS9']['price']='0'
        save(file,data)
        with self.assertRaises(AssertionError):
            result(self.store,plan,rec)

    def test_timing_window_does_not_treat_a_transient_hit_as_stable(self):
        from gateway_bench.preset_timing import window, check_budget
        def rows(seq):
            return [dict(id=f'PT{i}',providerSeen='azure' if c=='A' else 'openai',
                         ref=str(i),http=200,billMatched=True,
                         at=f'2026-12-24T13:12:{i:02d}.130+00:00',
                         checks={'输出':True,'模型':True,'服务等级':True})
                    for i,c in enumerate(seq)]
        def measure(samples):
            return window(samples,'azure','2026-12-24T13:12:00.110+00:00')
        result=measure(rows('OOAOAAAAA'))
        self.assertTrue(result['reverted'])
        self.assertEqual((result['firstMs'],result['lastOldMs'],result['stableMs']),(2020,3020,4020))
        self.assertIsNone(measure(rows('OOOOO'))['firstMs'])
        self.assertIsNone(measure(rows('OAAAA'))['stableMs'])
        self.assertIsNone(measure(rows('AAAAA'))['lastOldMs'])
        self.assertEqual(measure(rows('AAAAA'))['stableMs'],20)
        err=rows('AAAAA')
        err[-1]['http']=429
        with self.assertRaises(ValueError):
            measure(err)
        with self.assertRaises(ValueError):
            measure(rows('AAA')+rows('AA'))
        (self.store/'events').mkdir()
        for i in range(10):
            save(self.store/f'events/PT{i}.json',{'reserved':'0.0005'})
        with self.assertRaises(ValueError):
            check_budget(self.store,Decimal('.0005'))

    def test_timing_sampler_stops_after_five_consecutive_matches(self):
        from unittest.mock import patch
        from gateway_bench.preset_timing import sample
        (self.store/'events').mkdir()
        routes = ['azure','openai','azure']+['openai']*9
        def dispatch(code):
            i=0 if code=='PS7' else int(code.split('-')[1])
            item=dict(id=code,providerSeen=routes[i],meteredUsd='0.000009',billMatched=True)
            save(self.store/'events'/(code+'.json'),item)
            return item
        with patch('gateway_bench.preset_timing.PERIOD',.01):
            samples=sample(self.store,7,dispatch,Decimal('.0005'))
        self.assertGreaterEqual(len(samples),8)
        self.assertLessEqual(len(samples),11)
        self.assertEqual([e['providerSeen'] for e in samples[-5:]],['openai']*5)

    def test_local_fault_and_recovery_checks(self):
        for key in ('R01','R07','F01','F03','F08','F14','F15','G15'):
            self.assertTrue(isolate(key)[1],key)

