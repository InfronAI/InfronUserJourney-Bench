"""Black-box decisions, task scope, industry questions and independent team credentials."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import Mock

from gateway_bench.blackbox import check_receipt,read
from gateway_bench.billing_scope import TEAM,SERVICE,MANAGEMENT,team_key
from gateway_bench.connection_tests import InvalidSettings
from gateway_bench.industry import plans
from gateway_bench.scope import RETIRED
from gateway_bench.team_pair import usage,ANALYTICS


class ReviewTests(TestCase):
    def test_external_checks(self):
        obj=read('checks.json')
        rows,plans=obj['decisions'],obj['plans']
        self.assertEqual({k for k,v in rows.items() if v['steps']},
                         set('G22 G23 G24 X04 ZDR06 ZDR07 ZDR08 ZDR09 ZDR10'.split()))
        self.assertEqual({k for k,v in rows.items() if not v['steps']},
                         set('G34 G35 API01 F15 F17 G09 M06 G21 F01 F02 F03 F04 F07 F11 F12 G13 F09 G15 T07'.split()))
        self.assertEqual(len(plans),28)
        self.assertTrue(RETIRED.isdisjoint(plans.keys() | rows.keys()))
        self.assertTrue(set(rows).isdisjoint(plans))
        for row in rows.values():
            self.assertEqual(row['status'],'验收失败' if row['steps'] else '未通过')
            self.assertTrue(row['observed'] and row['missing'] and row['followup'])

    def test_questions_are_plans(self):
        industries,items=plans()
        self.assertEqual(list(industries),['comics','coding','research'])
        for name in industries:
            group=[row for row in items.values() if row['industry']==name]
            self.assertEqual(len(group),5)
            for row in group:
                self.assertEqual(len(row['steps']),7)
                self.assertEqual(sum(len(s['actions']) for s in row['steps']),17)
                self.assertEqual(row['status'],'pending')
                self.assertTrue(row['models'] and len(row['candidates'])>=2)
                self.assertTrue(all(url.startswith('https://infron.ai/models/') for url in row['candidates'].values()))
                self.assertNotIn(row['parent'],RETIRED)
                self.assertFalse({'recording','result','score'}&row.keys())

    def test_one_paid_call_is_counted_once(self):
        row=read('key-check.json')
        check_receipt(row)
        for key,value in [('rows',2),('tokens',19),('usd','0.03')]:
            altered=deepcopy(row)
            altered['analytics'][key]=value
            with self.assertRaises(ValueError):check_receipt(altered)


class TeamPairTests(TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work=Path(folder.name)
        root=self.work/'team-finish/private'
        root.mkdir(parents=True)
        (self.work/'private-mail').mkdir()
        (self.work/'private-mail/defaults.json').write_text(json.dumps({'roles':{'test':'gettrust'}}))
        self.pair=dict(team=TEAM,role='gettrust',name='JB QA 012345abcdef',admin=True,management='JB MG 012345abcdef',
                       stage='created',created=int(time.time()*1000)-4000)
        (root/'key-info.json').write_text(json.dumps(self.pair))
        self.vault=Mock()
        self.vault.exists.return_value=True
        self.vault.read.side_effect=lambda service,name:{(SERVICE,self.pair['name']):'model-only',
            (MANAGEMENT,self.pair['management']):'query-only'}[service,name]
        self.request=Mock()

    def test_query_only_uses_current_session(self):
        self.assertEqual(team_key(self.work,self.vault,with_session=True),('model-only','jb-012345abcdef'))
        row=dict(session_id='jb-012345abcdef',usage_cost=0.000002,total_tokens=18)
        self.request.return_value=200,dict(data=dict(data=[row],metadata=dict(row_count=1,truncated=False)))
        observed=usage(self.work,self.vault,self.request)
        self.assertEqual(observed['usd'],'0.000002')
        args=self.request.call_args.args
        self.assertEqual(args[:2],(ANALYTICS,'query-only'))
        self.assertEqual(args[-1]['filters'],[dict(field='session_id',operator='eq',value=row['session_id'])])
        self.assertNotIn('model-only',str(args))
        row['session_id']='another'
        with self.assertRaises(InvalidSettings):usage(self.work,self.vault,self.request)

    def test_unpaired_key_fails_before_request(self):
        self.vault.exists.return_value=False
        with self.assertRaises(InvalidSettings):
            team_key(self.work,self.vault,check_account=True,request=self.request)
        self.vault.exists.return_value=True
        self.vault.read.side_effect=None
        self.vault.read.return_value='same'
        with self.assertRaises(InvalidSettings):usage(self.work,self.vault,self.request)
        self.request.assert_not_called()
