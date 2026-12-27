"""Study-specific regressions. All checks use local, already approved evidence."""
import io
import json
import unittest
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from gateway_bench import ROOT,STUDY
from gateway_bench.build import read
from gateway_bench.cards import packet,page,materials,moderator
from gateway_bench.protocol import (task_card,validate,unique,BRANDS,SECRETS,make_freeze,execution_order,
                                    load_suite,content,digest)
from gateway_bench.evaluate import verify_frames


class Materials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=read(ROOT/'suite.json')
        cls.suite=materials(cls.base)
        cls.data=cls.suite['practice']

    def test_version_separation(self):
        self.assertEqual(self.base['revision'],'1.0.0')
        self.assertEqual(self.suite['revision'],'1.2.0-practice')
        self.assertNotIn('practice',self.base)
        lock=read(STUDY/'freeze.json')
        self.assertEqual(digest((ROOT/'suite.json').read_bytes()),lock['sha256'])
        self.assertEqual(unique(self.suite['tasks'])['X02']['fixture'],'image')
        self.assertEqual({i:t for i,t in validate(self.suite).items() if i!='X02'},
                         {i:{k:v for k,v in t.items() if k!='search'}
                          for i,t in validate(self.base).items() if i!='X02'})
        self.assertEqual(len(self.data['use']),30)
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'practice.json'
            p.write_text(content(self.suite),encoding='utf-8')
            f=make_freeze(p,read(ROOT/'products.json'))
            self.assertNotEqual(f['sha256'],lock['sha256'])
            with self.assertRaises(ValueError):load_suite(p,lock)
            self.assertEqual(load_suite(p,f),self.suite)

    def test_exploration_does_not_prompt_for_fixed_terms(self):
        self.assertEqual(self.suite['trial']['exposure'],'unassisted')
        for t in self.suite['tasks']:
            self.assertNotIn('search',t)
            card=task_card(self.suite,t['id'])
            self.assertEqual(card['exposure'],'unassisted')
            if t['access']=='public':
                self.assertIn('自己选择用词',card['budget'])
                self.assertIn('主持人索取',task_card(self.base,t['id'])['budget'])
                self.assertIn('自己选择用词',page(card))
                self.assertNotIn('题卡的关键词',page(card))
            else:
                self.assertIsNone(card['route'])
        modified=deepcopy(self.suite)
        modified['tasks'][0]['search']=['a','b']
        with self.assertRaises(ValueError):validate(modified)

    def test_participants_are_blind_to_judgments(self):
        with ZipFile(io.BytesIO(packet(self.suite))) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(len(z.namelist()),2*42+1)
            for t in self.suite['tasks']:
                stem='JourneyBench-participants/'+t['id']
                card=json.loads(z.read(stem+'.json'))
                raw=z.read(stem+'.html').decode('utf-8')
                self.assertEqual(raw,page(card))
                self.assertIn(t['id'],raw)
                self.assertIn(t['goal'],raw)
                self.assertNotIn('<script',raw)
                self.assertNotIn('<a ',raw)
                self.assertIsNone(BRANDS.search(content(card)))
                self.assertIsNone(SECRETS.search(content(card)))
                self.assertFalse(set(card['task'])&{'criteria','alternative','bar','search','product'})
                self.assertEqual('materials' in card,t['lane']!='public')
                self.assertTrue(all(c not in raw for c in t['criteria']))
            self.assertIn('selection',task_card(self.suite,'G07'))
            self.assertNotIn('selection',task_card(self.suite,'G35'))

    def test_moderator_guide_is_separate_and_bound_to_exercise(self):
        guide=moderator(self.suite)
        self.assertEqual(len(guide['notes']),30)
        with ZipFile(io.BytesIO(packet(self.suite))) as z:
            self.assertFalse(any('moderator' in n for n in z.namelist()))
            for key,items in guide['notes'].items():
                for extension in ['html','json']:
                    participant=z.read(f'JourneyBench-participants/{key}.{extension}').decode('utf-8')
                    self.assertTrue(all(text not in participant for text in items))
        modified=deepcopy(self.suite)
        modified['practice']['blocks']['weeks']['rows'][0][2]='103'
        with self.assertRaises(ValueError):moderator(modified)

    def test_materials_fail_closed(self):
        for part in ['missing','duplicate','shape','brand','secret','extra']:
            with self.subTest(part=part), self.assertRaises(ValueError):
                s=deepcopy(self.suite)
                d=s['practice']
                if part=='missing':del d['use']['G12']
                if part=='duplicate':d['use']['G12']*=2
                if part=='shape':d['blocks']['stream']['rows'][0].pop()
                if part=='brand':d['blocks']['stream']['name']='用 Infron 请求'
                if part=='secret':d['blocks']['stream']['name']='test@example.com'
                if part=='extra':d['blocks']['unused']=d['blocks']['stream']
                validate(s)

    def test_exercise_answers_are_consistent(self):
        blocks=self.data['blocks']
        rows=lambda k:blocks[k]['rows']
        ledger=rows('ledger')
        month=[r for r in ledger if r[1].startswith('11-')]
        amounts=Counter()
        for _,_,category,_,cash in month:
            amounts[category]+=Decimal(cash)
        self.assertEqual(amounts,{'消耗':100,'活动抵扣':5,'购入额度':120})
        self.assertEqual(len(month),len(ledger)-1)
        self.assertEqual(amounts['购入额度']+amounts['活动抵扣']-amounts['消耗'],25)
        weekly=Counter()
        for week,project,units,price,fee in rows('weeks'):
            weekly[week]+=int(units)*Decimal(price)+Decimal(fee)
        self.assertEqual(list(weekly.values()),[30,47])
        self.assertEqual([r[1:4] for r in rows('peak') if r[1]=='甲' and r[0].endswith('09:00')],[['甲','文本','104']])
        self.assertEqual(sum(Decimal(r[-1]) for r in rows('trace') if r[-1]!='待确认'),Decimal('0.05'))
        for _,_,total,cached,other,out,cost in rows('cache'):
            units=Decimal(total)-Decimal(cached)*Decimal('.75')+Decimal(other)+3*Decimal(out)
            self.assertEqual(units/1000000,Decimal(cost))
        self.assertEqual(sum(r[2]=='结束' for r in rows('stream')),1)
        self.assertNotEqual(type(json.loads(rows('schema')[1][1])['需回访']),type(json.loads(rows('schema')[2][1])['需回访']))


class Audit(unittest.TestCase):
    def test_screening_retains_every_evidence_timestamp(self):
        totals=Counter()
        for folder in [STUDY]:
            for key,sites in read(folder/'freeze.json')['orders'].items():
                for site in sites:
                    rec=read(folder/site/'records'/(key+'.json'))
                    q=rec['frameQA']
                    cap=rec['capture']
                    skip=set(q['skipped'])
                    shape=set(q.get('viewportMismatch',[]))
                    zoom=set(q.get('magnifiedUpdates',[]))
                    self.assertTrue(zoom.isdisjoint(shape))
                    self.assertTrue((zoom|shape)<=skip)
                    self.assertTrue(all(cap['kinds'][idx]=='stream' for idx in skip))
                    kept={t for i,t in enumerate(cap['clock']) if i not in skip}
                    times=sorted(kept)
                    self.assertEqual((min(times),max(times)),(0,cap['end']-cap['start']))
                    self.assertEqual(len(times),q['presentedUpdates'])
                    self.assertLessEqual(max(y-x for x,y in zip(times,times[1:])),2500)
                    for frame in read(folder/site/'screens'/(key+'.json')):
                        self.assertIn(frame['frame_ms'],kept)
                        totals['steps']+=1
                    totals['videos']+=1
                    totals['viewport']+=bool(shape)
                    totals['zoom']+=len(zoom)
                    totals['affected']+=bool(shape|zoom)
        self.assertEqual(totals,dict(videos=36,steps=218,viewport=4,zoom=4,affected=8))

    def test_offline_verification_includes_the_still(self):
        with TemporaryDirectory() as tmp:
            base=Path(tmp)
            jpg=b'unit-test-stand-in'
            sha=digest(jpg)
            still=base/(sha+'.jpg')
            still.write_bytes(jpg)
            (base/'log.json').write_bytes(b'{}')
            frame=dict(id='G04-01',frame_ms=10,sha256=sha,action='读',path='guide',note='可见',kind='read')
            event=dict(ms=0,seq=1,visible=9,until=11,path='guide',label='读',result='可见',kind='read')
            rec={'capture':{'clock':[0,10,15]},'steps':[event]}
            index=base/'frames.json'
            index.write_text(content([frame]))
            run=dict(task='G04',record='log.json',frames='frames.json',step_count=1,
                     record_sha256=digest(b'{}'),frames_sha256=digest(index.read_bytes()))
            verify_frames(base,run,rec)
            event['visible']=11
            with self.assertRaises(ValueError):verify_frames(base,run,rec)
            event['visible']=9
            rec['frameQA']={'skipped':[1]}
            with self.assertRaises(ValueError):verify_frames(base,run,rec)
            del rec['frameQA']
            still.write_bytes(jpg+b'1')
            with self.assertRaises(ValueError):verify_frames(base,run,rec)
            still.write_bytes(jpg)
            index.write_bytes(b'[]')
            with self.assertRaises(ValueError):verify_frames(base,run,rec)

    def test_order_deviations_exposed(self):
        f=read(STUDY/'freeze.json')
        starts=read(STUDY/'starts.json')
        reviews=read(STUDY/'reviews.json')
        deviations=[]
        for k,plan in f['orders'].items():
            group={site:{'starts':starts[k][site],'began':starts[k][site][-1]['at'],
                'retake':reviews[k][site].get('retake')} for site in plan}
            order=execution_order(f,k,group)
            if order!=plan:deviations.append(k)
            v=deepcopy(group)
            v[plan[0]]['starts'][-1]['kind']='gap'
            with self.assertRaises(ValueError):execution_order(f,k,v)
            v=deepcopy(group)
            v[plan[0]]['began']=f['frozen_at']
            with self.assertRaises(ValueError):execution_order(f,k,v)
        self.assertEqual(deviations,[])
        self.assertEqual(len(starts),12)

