"""Fairness invariants for a fresh benchmark. No browser, network or account."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from gateway_bench import ROOT,STUDY
from gateway_bench.protocol import (load_suite,validate,task_card,classify,summarize,pairing,
                                    rotate,make_freeze,validate_products,content,digest)
from gateway_bench.evaluate import verify,load_json,file_under
from gateway_bench.build import render,visible_url,safe


def record(suite,lock,site,tid='G04'):
    t=next(t for t in suite['tasks'] if t['id']==tid)
    return dict(task=tid,product=site,product_version=None,agent='test',agent_version=None,model='family',
                model_version=None,scope='public',language='zh-CN',mode='repeat',round=1,
                browser='Browser',session='one',run_id=site+tid,header=False,budget=8,actions=2,queries=0,
                reads=1,backs=0,record=site+'/r.json',movie=site+'/r.mp4',step_count=4,
                sha256=digest((site+tid).encode()),refs=[2,3,4],stop='complete',observation='现场依据',
                state='done',began=lock['frozen_at'],suite=lock['sha256'],
                **{k:t[k] for k in ('role','phase','access','device','entry','fixture')})


class Frozen(unittest.TestCase):
    def setUp(self):
        self.lock=load_json(STUDY/'freeze.json')
        self.s=load_suite(ROOT/'suite.json',self.lock)
        self.sites=self.lock['products']
        self.products=load_json(ROOT/'products.json')

    def test_no_product_preference(self):
        self.assertEqual(len(self.s['roles']),12)
        tracks={s['id']:s['track'] for s in self.s['scenes']}
        self.assertEqual(Counter(tracks[t['scene']] for t in self.s['tasks']),
            dict(build=12,operate=9,lead=9,finance=6,extra=6))
        self.assertEqual(Counter(t['lane'] for t in self.s['tasks']),
                         dict(public=12,workspace=22,live=2,extension=6))
        for text in ['请查OpenRouter价格','先点 Fast','找 GLM5.2','选 Gemini','换 Requesty',
                     '去 https://example.org/','个人邮箱 a@example.org','切换到Infron团队']:
            with self.subTest(text=text),self.assertRaises(ValueError):
                s=deepcopy(self.s)
                s['tasks'][0]['goal']=text
                validate(s)

    def test_scope_is_frozen(self):
        for k,v in [('role','unknown'),('id','G02'),('criteria',['a','a','c']),('lane','extension'),
                    ('search',['one']),('product','site'),('path','/private')]:
            with self.subTest(field=k),self.assertRaises(ValueError):
                s=deepcopy(self.s);s['tasks'][0][k]=v;validate(s)
        with self.assertRaises(ValueError):load_suite(ROOT/'suite.json',{**self.lock,'sha256':'x'})
        with self.assertRaises(ValueError):
            load_suite(ROOT/'suite.json',{**self.lock,'orders':dict.fromkeys(self.lock['orders'],self.sites)})

    def test_complete_scenario_rotation(self):
        lock=make_freeze(ROOT/'suite.json',self.products)
        self.assertEqual(len(lock['schedule']),42)
        self.assertEqual(lock['orders'],self.lock['orders'])
        for scene in self.s['scenes']:
            self.assertEqual(len({tuple(lock['schedule'][key]) for key in scene['tasks']}),1)
        for pos in range(3):
            self.assertEqual(Counter(group[pos] for k,group in lock['schedule'].items() if k.startswith('G')),
                             dict.fromkeys(self.sites,12))
        broken=deepcopy(lock)
        broken['schedule']['G02'].reverse()
        with self.assertRaises(ValueError):load_suite(ROOT/'suite.json',broken)
        b=record(self.s,lock,self.sites[0],'G02')
        group={'G02':{b['product']:b}}
        with self.assertRaises(ValueError):verify(self.s,lock,group)
        b.update(starts=[dict(kind='released',source='capture',at=b['began'])])
        self.assertEqual(verify(self.s,lock,group),1)
        b['entry']='home'
        with self.assertRaises(ValueError):verify(self.s,lock,group)

    def test_one_product_multi_agent_and_model_registration(self):
        for axis in ['agent','model']:
            with self.subTest(axis=axis):
                site=self.sites[1]
                products={site:self.products[site]}
                base=dict(product=site,product_version='site-v1',agent='runner',agent_version='1',
                          model='family',model_version='1')
                arms={'left':base,'right':{**base,axis+'_version':'2'}}
                lock=make_freeze(ROOT/'suite.json',products,axis,arms)
                load_suite(ROOT/'suite.json',lock)
                self.assertEqual(lock['schedule']['G01'],['left','right'])
                self.assertEqual(lock['schedule']['G04'],['right','left'])
                data={}
                for n,name in enumerate(lock['orders']['G04']):
                    ts=(datetime.fromisoformat(lock['frozen_at'])+timedelta(seconds=n+1)).isoformat()
                    data[name]={**record(self.s,lock,site),**arms[name],'sha256':digest(name.encode()),'run_id':name,
                             'session':name,'began':ts,'starts':[dict(kind='released',at=ts,source='capture')]}
                g={'G04':data}
                self.assertEqual(verify(self.s,lock,g,axis),2)
                self.assertEqual(summarize(self.s,g,list(arms),axis,True)['eligible'],1)
                with self.assertRaises(ValueError):verify(self.s,lock,g,'product')
                with self.assertRaises(ValueError):make_freeze(ROOT/'suite.json',self.products,axis,arms)
                with self.assertRaises(ValueError):make_freeze(ROOT/'suite.json',products,axis)
                for changes in [{'product_version':'other'},{axis+'_version':'1'},{axis+'_version':None}]:
                    candidate={'left':base,'right':{**arms['right'],**changes}}
                    with self.assertRaises(ValueError):make_freeze(ROOT/'suite.json',products,axis,candidate)
                data['left']['product_version']='changed'
                with self.assertRaises(ValueError):verify(self.s,lock,g,axis)
                data['left']['product_version']='site-v1'
                data['left']['began']=data['left']['starts'][0]['at']=lock['frozen_at']
                with self.assertRaises(ValueError):verify(self.s,lock,g,axis)

    def test_counterbalance(self):
        self.assertEqual(make_freeze(ROOT/'suite.json',self.products)['orders'],self.lock['orders'])
        for n in range(2,9):
            sites=list(range(n))
            for i in range(n):
                chosen=[g[i] for g in rotate(sites,list(range(12))).values()]
                self.assertLessEqual(max(chosen.count(s) for s in sites)-min(chosen.count(s) for s in sites),1)
        self.assertEqual([Counter(row[i] for row in self.lock['orders'].values()) for i in range(3)],
                         [dict.fromkeys(self.sites,4)]*3)

    def test_entry_and_data_room(self):
        for k,v in [('home','https://example.org'),('docs','https://infron.ai/private?session=42'),
                    ('name','a@b.com'),('origins',['http://infron.ai']),('selector','a')]:
            with self.subTest(k=k),self.assertRaises(ValueError):
                p=deepcopy(self.products);p['infron'][k]=v;validate_products(p)
        for url in ['https://infron.ai/settings','https://infron.ai/dashboard/logs','https://example.org',
                    'http://infron.ai/', 'https://infron.ai/?key=unset']:
            with self.assertRaises(ValueError):visible_url(url,self.products['infron'])
        visible_url('https://infron.ai/docs/billing-apis',self.products['infron'])
        for text in ['private@example.com','sk-'+'x'*18,'token=abc','session_id=secret','api_key="a"']:
            with self.assertRaises(ValueError):safe(text)

    def test_participants_receive_no_rubric(self):
        for t in self.s['tasks']:
            card=task_card(self.s,t['id'])
            self.assertEqual(card['task']['goal'],t['goal'])
            self.assertEqual(card['role']['id'],t['role'])
            self.assertFalse(set(card['task'])&{'criteria','alternative','bar','search','href','hint'})
            self.assertIsNone(next((s for s in self.sites if s in content(card).lower()),None))
            self.assertEqual(task_card(self.s,t['id'],False)['task'],t)
        html=render({'unsafe':'</script><b>testing','title':'<bad>'})
        self.assertNotIn('</script><b>testing',html)
        self.assertNotIn('<bad>',html)

    def test_defensible_resolution(self):
        self.assertEqual(classify([1,2,2],2,'complete'),'done')
        self.assertEqual(classify([1,-2,2],2,'documented'),'partial')
        self.assertEqual(classify([-1,-2,-2],2,'exhausted'),'miss')
        self.assertEqual(classify([1,None,None],1,'external','待授权'),'blocked')
        self.assertEqual(classify([None,None,None],0,'external','待授权'),'blocked')
        self.assertEqual(classify([-1,None,None],1,'unsupported','明确不支持'),'unsupported')
        self.assertEqual(classify([1,None,2],2,'conflict','两份说明冲突'),'review')
        for refs,stop in [([0,1,1],'complete'),([1,1,3],'complete'),([1,-2,1],'complete'),
                         ([True,1,1],'complete'),([1,1,1],'budget'),([2,None,1],'exhausted'),
                         ([None,None,1],'unsupported'),([1,2],'complete')]:
            with self.assertRaises(ValueError):classify(refs,2,stop)

    def test_eligibility_matches_within_scope_only(self):
        a,b,c=[record(self.s,self.lock,s) for s in self.sites]
        self.assertFalse(pairing([a,b,c]))
        self.assertTrue(pairing([a,b,c],strict=True))
        for k,v in [('session','two'),('agent','new'),('model_version','snapshot'),('access','call'),
                    ('model','other'),('scope','private'),('role','other'),('entry','home'),('header',True),
                    ('budget',7),('device','mobile'),('fixture','new'),('exclude','权限不一'),('round',2),
                    ('state','review'),('state','blocked'),('state','unsupported'),('run_id',a['run_id'])]:
            with self.subTest(k=k):self.assertTrue(pairing([a,{**b,k:v},c]))
        self.assertTrue(pairing([a,b,None]))
        self.assertTrue(pairing([a,b],extra=True))
        for r in (a,b,c):r.update(agent_version='one',model_version='snapshot')
        self.assertFalse(pairing([a,b,c],strict=True))

    def test_simultaneous_exclusions_remain_traceable(self):
        data={s:record(self.s,self.lock,s,'G31') for s in self.sites}
        data[self.sites[1]]['header']=True
        data[self.sites[2]].update(refs=[2,3,None],state='review',stop='conflict',reason='依据矛盾')
        verify(self.s,self.lock,{'G31':data})
        def row(sites,strict=False):
            result=summarize(self.s,{'G31':data},sites,strict=strict)
            return next(r for r in result['rows'] if r['id']=='G31')
        result=row(self.sites)
        self.assertEqual(result['reasons'],['存在待复核的依据','入口的账户导航状态不同'])
        self.assertEqual(result['reasons'][0],result['reason'])
        self.assertFalse(result['include'])
        self.assertEqual(len(row(self.sites,True)['reasons']),4)
        self.assertEqual(row(self.sites[:2])['reasons'],['入口的账户导航状态不同'])
        self.assertEqual(row(self.sites[::2])['reasons'],['存在待复核的依据'])
        data[self.sites[1]]['header']=False
        self.assertEqual(row(self.sites[:2])['reasons'],[])
        self.assertTrue(row(self.sites[:2])['include'])

    def test_change_one_factor(self):
        a=record(self.s,self.lock,self.sites[0])
        a.update(product_version='1',agent_version='2',model_version='3')
        for key in ('agent','model'):
            b={**a,key:'another','run_id':'other'}
            self.assertFalse(pairing([a,b],axis=key,strict=True))
            self.assertTrue(pairing([a,{**b,'product':'different'}],axis=key))
            self.assertTrue(pairing([a,b],axis='product'))
            self.assertTrue(pairing([a,{**b,'product_version':None}],axis=key))
        self.assertTrue(pairing([a,{**a,'run_id':'other'}],axis='model'))

    def test_matching_role_does_not_guarantee_matching_entitlements(self):
        a,b=[record(self.s,self.lock,s,'G26') for s in self.sites[:2]]
        self.assertEqual(pairing([a,b]),'未核实实际权限范围')
        inputs={'access_scope':'dev-sandbox','baseline':'two-roles','inputs':'fixture-1','limits':'plan-1'}
        a['conditions']=inputs
        b['conditions']=dict(inputs)
        self.assertFalse(pairing([a,b]))
        for field in inputs:
            b['conditions']={**inputs,field:'different'}
            self.assertTrue(pairing([a,b]))

    def test_denominator_and_missing_site(self):
        g={'G04':{s:record(self.s,self.lock,s) for s in self.sites[:2]}}
        self.assertEqual(verify(self.s,self.lock,g),2)
        other=self.sites[-1]
        m=summarize(self.s,g,self.sites)
        self.assertEqual(m['core'],36);self.assertEqual(m['eligible'],0)
        self.assertIsNone(m['paired_effort'])
        self.assertEqual(m['counts'][other]['all']['pending'],36)
        self.assertEqual(summarize(self.s,g,self.sites[:2])['eligible'],1)
        g['G04'][other]={**record(self.s,self.lock,other),'refs':[1,-2,-3],'stop':'documented','state':'partial'}
        self.assertEqual(verify(self.s,self.lock,g),3)
        m=summarize(self.s,g,self.sites)
        self.assertEqual(m['eligible'],1)
        self.assertEqual(m['paired_effort'][other],dict(actions=2,queries=0,backs=0,reads=1))
        self.assertEqual(m['counts'][other]['paired']['partial'],1)
        self.assertEqual(m['counts'][other]['all']['pending'],35)
        self.assertEqual(m['counts'][other]['all']['miss'],0)
        with self.assertRaises(ValueError):summarize(self.s,g,[other,other])

    def test_return_and_standardized_handoff_are_distinct(self):
        a,b=self.sites[:2]
        group={s:record(self.s,self.lock,s,'G26') for s in (a,b)}
        data={'G26':group}
        def row():
            verify(self.s,self.lock,data)
            return next(r for r in summarize(self.s,data,[a,b])['rows'] if r['id']=='G26')
        for r in group.values():
            r.update(conditions={'access_scope':'dev-sandbox','baseline':'two-roles','inputs':'sample','limits':'same'},
                     began=(datetime.fromisoformat(r['began'])+timedelta(hours=1)).isoformat())
        self.assertIn('前序',row()['reason'])
        group[a]['conditions']['handoff']='roles-1'
        self.assertEqual(row()['reason'],'缺少同等交接材料')
        group[b]['conditions']['handoff']='roles-1'
        self.assertTrue(row()['include'])
        data['G25']={s:record(self.s,self.lock,s,'G25') for s in (a,b)}
        group[b]['prior_run_id']=data['G25'][b]['run_id']
        with self.assertRaises(ValueError):row()
        del group[b]['conditions']['handoff']
        self.assertEqual(row()['reason'],'前序实测和预置交接混用')
        del group[a]['conditions']['handoff']
        group[a]['prior_run_id']=data['G25'][a]['run_id']
        self.assertTrue(row()['include'])
        group[a]['prior_run_id']=data['G25'][b]['run_id']
        self.assertFalse(row()['include'])
        group[a]['prior_run_id']=data['G25'][a]['run_id']
        data['G25'][a]['began']=group[a]['began']
        self.assertIn('顺序',row()['reason'])
        self.assertEqual(summarize(self.s,data,[a,b])['counts'][a]['all']['done'],2)

    def test_unassisted_locks_out_scripted_attempts(self):
        from gateway_bench.cards import materials
        study=materials(self.s)
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'practice.json'
            p.write_text(content(study),encoding='utf8')
            lock=make_freeze(p,self.products)
            r=record(study,lock,self.sites[0],'G13')
            r['starts']=[dict(kind='released',source='capture',at=r['began'])]
            g={'G13':{r['product']:r}}
            with self.assertRaises(ValueError):verify(study,lock,g)
            r['mode']='unassisted'
            self.assertEqual(verify(study,lock,g),1)

    def test_corruption_is_rejected(self):
        site=self.sites[0]
        a=record(self.s,self.lock,site)
        for field,value in [('refs',[2,-3,4]),('state','partial'),('actions',10),('backs',-1),('queries',3),
                            ('also',[[2],[],[]]),('also',[[6],[],[]]),('role','other'),('step_count',1),
                            ('began','2020-01-01T00:00:00+00:00'),('suite','other'),('product','other')]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                verify(self.s,self.lock,{'G04':{site:{**a,field:value}}})
        with self.assertRaises(ValueError):
            verify(self.s,self.lock,{'G04':{s:{**record(self.s,self.lock,s),'sha256':a['sha256']} for s in self.sites}})
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'s.json';p.write_text('{"a":1,"a":2}')
            with self.assertRaises(ValueError):load_json(p)
            with self.assertRaises(ValueError):file_under(Path(tmp),str(ROOT/'suite.json'))
