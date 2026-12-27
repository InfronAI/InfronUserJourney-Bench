"""Ensure the FAQ run remains traceable to this batch and its receipts."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from datetime import datetime
import json
from unittest import TestCase

from gateway_bench import ROOT
from gateway_bench.faq_run import FOLDER, NAME, qualified_node, validate


class QuestionRunTests(TestCase):
    @classmethod
    def setUpClass(cls):
        # The immutable evidence is signed against the original definitions.
        # The current export can contain a fresh model inventory and verdicts.
        from gateway_bench.build import assemble
        definitions=assemble(definitions_only=True)[0]['faq']
        cls.bank=json.dumps(definitions,ensure_ascii=False,indent=2)+'\n'
        cls.current=json.loads((FOLDER/(NAME+'.json')).read_text())

    def setUp(self):
        self.run=deepcopy(self.current)

    def test_questions_and_evidence_have_consistent_verdicts(self):
        validate(self.run,self.bank)
        self.assertEqual(len(self.run['rows']),136)
        self.assertTrue(all(row['checks'] for row in self.run['rows'].values()))
        self.assertEqual(Counter(e['status'] for e in self.run['events'].values()),
                         {'符合判据':77,'输出截断':3,'业务未达标':9,'HTTP 错误':3})
        self.assertEqual(len(self.run['ledger']),34)
        self.assertEqual(len(self.run['prices']),5)
        self.assertEqual({k for k,v in self.run['rows'].items() if v['status']=='发现问题'},
                         {'ZDR11','M02','M09','M13','API02'})

    def test_preset_routes_are_checked_against_the_saved_configuration(self):
        row=self.run['rows']['API02']
        p=row['presetReview']
        calls=p['requests']
        self.assertEqual([e['id'] for e in calls if e['outcome']=='选路不符'],['PS9'])
        self.assertEqual(calls[9]['input'],calls[10]['input'])
        self.assertEqual((calls[9]['provider'],calls[10]['provider']),('openai','azure'))
        self.assertEqual(Decimal(p['charged']),Decimal('0.000071'))
        self.assertEqual(len({c['ref'] for c in calls}),12)
        for path,value in [
            (('requests',9,'provider'),'azure'),
            (('requests',10,'input','preset'),'unexpected'),
            (('requests',9,'dashboard','ref'),calls[10]['ref']),
            (('requests',4,'outcome'),'选路不符'),
            (('requests',5,'charged'),'0.0001'),
            (('requests',10,'afterSaveSeconds'),0),
            (('changes','clean','presetRemoved'),False),
            (('charged',),'0')]:
            with self.subTest(path=path):
                run=deepcopy(self.run)
                target=run['rows']['API02']['presetReview']
                for key in path[:-1]:
                    target=target[key]
                target[path[-1]]=value
                with self.assertRaises(ValueError):
                    validate(run,self.bank)

    def test_preset_intervals_match_independent_samples(self):
        t=self.run['rows']['API02']['presetReview']['timing']
        calls=t['receipts']
        self.assertEqual(len(calls),sum(1+len(g['ids']) for g in t['groups']))
        self.assertEqual(len({c['ref'] for c in calls}),len(calls))
        self.assertEqual(sum(Decimal(e['meteredUsd']) for e in calls),Decimal(t['observedDelta']))
        self.assertTrue(any(g['reverted'] and g['stableMs']>g['firstMs'] for g in t['groups']))
        self.assertTrue(any(not g['reverted'] for g in t['groups']))
        for path,value in [
                (('groups',0,'stableMs'),t['groups'][0]['firstMs']),
                (('groups',0,'target'),t['groups'][0]['previous']),
                (('groups',1,'zero'),t['groups'][0]['zero']),
                (('receipts',1,'ref'),calls[0]['ref']),
                (('receipts',1,'meteredUsd'),'0.1'),
                (('receipts',0,'pass'),False),
                (('observedDelta',),'0')]:
            with self.subTest(path=path):
                run=deepcopy(self.run)
                target=run['rows']['API02']['presetReview']['timing']
                for key in path[:-1]:
                    target=target[key]
                target[path[-1]]=value
                with self.assertRaises(ValueError):
                    validate(run,self.bank)

    def test_scope_and_expiry_boundaries(self):
        node=next(n for n in self.run['rows']['ZDR11']['nodeReview']['nodes'] if n['isZdr'])
        proof={k:node[k] for k in ('provider','endpoint','model','region','tier','protocols')}
        proof.update(verified=True,sameProject=True,coversZdr=True,
                     start='2026-12-23T00:00:00+00:00',expires='2026-12-24T00:00:00+00:00')
        at=datetime.fromisoformat(proof['start'])
        self.assertTrue(qualified_node(node,proof,at))
        self.assertFalse(qualified_node(node,None,at))
        self.assertFalse(qualified_node(node,proof,datetime.fromisoformat(proof['expires'])))
        for field,value in [('region','EU'),('verified',False),('endpoint','other'),
                            ('sameProject',False),('coversZdr',False),('protocols',['WebSocket']),
                            ('expires',''),('expires',None),('start',proof['expires'])]:
            with self.subTest(field=field):
                self.assertFalse(qualified_node(node,dict(proof,**{field:value}),at))
        for flag in [None,False]:
            self.assertFalse(qualified_node(dict(node,isZdr=flag),proof,at))

    def test_previous_receipts_are_excluded(self):
        old=json.loads((FOLDER.parent/'regression/Infron-Regression-120.json').read_text())
        earlier=json.loads((FOLDER.parent/'results/Infron-Live.json').read_text())
        prior={e['ref'] for e in old['receipts'].values()} | {e['ref'] for e in earlier['rows']}
        self.assertTrue(prior.isdisjoint(e['ref'] for e in self.run['events'].values()))
        self.assertEqual(Decimal(self.run['recheck']['previousBudget']['previous']),
                         Decimal(old['cost']['previous'])+Decimal(old['cost']['actual']))

    def test_recheck_covers_previous_failures_without_reusing_receipts(self):
        prev=self.run['recheck']['previousCalls']
        events=self.run['events']
        self.assertEqual(len(prev),85)
        self.assertEqual(set(events)-set(prev),{'S12','S13','S14','S15','H62','H63','H64'})
        self.assertEqual({k for k,v in prev.items() if v['status']!='符合判据'},
                         {k for k in prev if not events[k]['pass']})
        self.assertTrue(events['H63']['mergedPrefix'] and events['H63']['joinedMatch'])
        self.assertFalse(events['H63']['pass'])
        self.assertTrue(events['H64']['pass'])
        self.assertEqual(len(events['H64']['mergedTimes']),3)
        self.assertEqual([len(events['S'+str(k)]['rankIndices']) for k in range(12,16)],[4,1,4,3])
        self.assertEqual(sum(v['status']!='已核验' for v in self.run['rows'].values()),133)
        self.assertEqual(self.run['budget']['previous'],self.run['recheck']['previousBudget']['cumulative'])
        self.assertEqual(len([c for c in self.run['rows']['F06']['checks'] if c['source']=='fields']),2)
        self.assertEqual({k for k,v in self.run['rows'].items() if 'recording' in v},
                         {'M02','M09','M13','F01','F06','R01','ZDR11','G27','API02'})

    def test_console_evidence_cannot_reuse_a_receipt_or_claim_strict_audio(self):
        report=self.run['dashboardRetry']
        self.assertEqual(set(report['logs']),set(self.run['events']))
        self.assertEqual({k for k,v in report['logs'].items() if v['retries']=='5'}, {'S05','S06','S11'})
        self.assertFalse(report['memberCheck']['oldSessionChecked'])
        self.assertFalse(report['paymentSubmitted'])
        for path,value in [
            (('logs','S05','ref'),report['logs']['S06']['ref']),
            (('logs','X10','fallback'),'no'),
            (('logs','X12','price'),'0.50'),
            (('memberCheck','inMenu'),True),
            (('voice','responseId'),True),
            (('voice','zdr'),'yes'),
            (('voice','created'),report['started']),
            (('paymentSubmitted',),True),
        ]:
            with self.subTest(path=path):
                run=deepcopy(self.run)
                field=run['dashboardRetry']
                for key in path[:-1]:
                    field=field[key]
                field[path[-1]]=value
                with self.assertRaises(ValueError):
                    validate(run,self.bank)
        row=self.run['rows']['G31']
        next(c for c in row['checks'] if 'video' in c)['video']['seq']=1000
        with self.assertRaises(ValueError):
            validate(self.run,self.bank)

    def test_recheck_integrity(self):
        for field,value in [('ref',self.run['events']['H63']['ref']),('route','another-route')]:
            with self.subTest(field=field):
                run=deepcopy(self.run)
                run['recheck']['previousCalls']['Q01'][field]=value
                with self.assertRaises(ValueError):
                    validate(run,self.bank)
        self.run['recheck']['login']['retryAfter']+=1
        with self.assertRaises(ValueError):
            validate(self.run,self.bank)

    def test_recording_is_bound_to_real_nodes_and_times(self):
        row=self.run['rows']['ZDR11']
        film=row['recording']
        self.assertEqual(film['steps'][row['nodeReview']['nodes'][0]['seq']-1]['kind'],'policy')
        self.assertGreaterEqual(len(film['steps']),39)
        self.assertEqual(len(row['nodeReview']['nodes']),5)
        self.assertEqual(row['nodeReview']['qualified'],0)
        self.assertEqual(sum(n['isZdr'] is True for n in row['nodeReview']['nodes']),3)
        for field,value in [('pages',2),('durationMs',59000),('movie','other.mp4')]:
            with self.subTest(field=field):
                run=deepcopy(self.run)
                run['rows']['ZDR11']['recording'][field]=value
                with self.assertRaises(ValueError):
                    validate(run,self.bank)
        row['nodeReview']['nodes'][0]['eligible']=True
        with self.assertRaises(ValueError):
            validate(self.run,self.bank)

    def test_log_matches_the_recorded_request_and_both_snapshots(self):
        for field in ('at','provider','text','voice'):
            with self.subTest(field=field):
                run=deepcopy(self.run)
                log=run['rows']['ZDR11']['nodeReview']['requestLog']
                if field=='at':
                    log['catalog']['samples'][0]['at']=log['catalog']['samples'][1]['at']
                elif field=='provider':
                    log['catalog']['samples'][0]['provider']['is_zdr']=True
                else:
                    log[field]['input']='unrelated'
                with self.assertRaises(ValueError):
                    validate(run,self.bank)

    def test_missing_or_changed_question(self):
        with self.assertRaises(ValueError):
            validate(self.run,self.bank+' ')
        del self.run['rows']['ZDR03']
        with self.assertRaises(ValueError):
            validate(self.run,self.bank)

    def test_additions_cannot_change_frozen_questions_or_inherit_their_evidence(self):
        catalog=json.loads(self.bank)
        self.assertEqual(catalog['items'].keys()-self.run['rows'].keys(),
                         {f'CMP{i:02}' for i in range(1,13)} |
                         {f'{p}{i:02}' for p in ('COM','DEV','RES') for i in range(1,6)})
        for key in ('G22','CMP03','COM01','DEV02','RES04'):
            changed=deepcopy(catalog)
            changed['items'][key]['criteria'][0]='变更后的条件'
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(self.run,json.dumps(changed,ensure_ascii=False,indent=2)+'\n')

    def test_incomplete_test_is_not_certified(self):
        self.run['rows']['ZDR03']['status']='已核验'
        with self.assertRaises(ValueError):
            validate(self.run,self.bank)

    def test_duplicate_receipt(self):
        self.run['events']['S02']['ref']=self.run['events']['S01']['ref']
        with self.assertRaises(ValueError):
            validate(self.run,self.bank)

    def test_successful_http_does_not_hide_business_failure(self):
        self.run['events']['R02'].update({'pass':True,'status':'符合判据'})
        with self.assertRaises(ValueError):
            validate(self.run,self.bank)

    def test_missing_parent(self):
        self.run['events']['T01B']['parent']='X99'
        with self.assertRaises(ValueError):
            validate(self.run,self.bank)

    def test_actual_price_and_budget_cannot_drift(self):
        for section,key,field,value in [('ledger','U01','completion_tokens',8),
                                        ('prices','U01','provider','openai'),
                                        ('prices','Q01','unroundedDelta','0'),
                                        ('prices','U02','multiplier','0.8'),
                                        ('prices','Q01','inputPrice','0.03')]:
            with self.subTest(field=field):
                run=deepcopy(self.run)
                run[section][key][field]=value
                with self.assertRaises(ValueError):
                    validate(run,self.bank)
        self.run['budget']['change']='0.005642'
        with self.assertRaises(ValueError):
            validate(self.run,self.bank)

    def test_text_matrix_does_not_establish_voice_compliance(self):
        self.assertEqual(len(self.run['policy']),12)
        self.assertEqual(self.run['realtime']['mode'],'baseline')
        self.run['policy'][0]['textReceipt']=self.run['policy'][1]['textReceipt']
        with self.assertRaises(ValueError):
            validate(self.run,self.bank)
        copy=deepcopy(self.current)
        copy['realtime']['mode']='strict'
        with self.assertRaises(ValueError):
            validate(copy,self.bank)
