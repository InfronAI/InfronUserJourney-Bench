import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock

from gateway_bench.billing_scope import team_key, SERVICE, TEAM
from gateway_bench.connection_tests import InvalidSettings
from gateway_bench.results import FOLDER
from gateway_bench.team_checks import reconcile, complete


class BillingScope(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.meta=self.root/'team-finish/private/key-info.json'
        self.meta.parent.mkdir(parents=True)
        self.mail=self.root/'private-mail'
        self.mail.mkdir()
        (self.mail/'defaults.json').write_text(json.dumps(dict(roles={'test':'gettrust'})))
        (self.mail/'gettrust.json').write_text(json.dumps(dict(address='sample@example.invalid')))
        self.sample=dict(team=TEAM,role='gettrust',name='JB QA 012345abcdef',admin=True,management='JB MG 012345abcdef',created=int(time.time()*1000),stage='created')
        self.vault=Mock()
        self.vault.read.return_value='fixture'
        self.check=Mock(return_value=(200,dict(account_name='sample@example.invalid', credit_balance='-1')))

    def attempt(self, **extra):
        self.meta.write_text(json.dumps({**self.sample,**extra}))
        return team_key(self.root,self.vault,'fixture',check_account=True,request=self.check)

    def test_negative_display_does_not_replace_team_verification(self):
        self.assertEqual(self.attempt(),'fixture')
        self.vault.read.assert_called_once_with(SERVICE,self.sample['name'])
        self.assertEqual(self.check.call_count,1)

    def test_incorrect_scope_stops_before_network(self):
        for override in (dict(stage='revoked'),dict(created=0),dict(role='primary'),dict(team='Personal'),
                         dict(name='other'),dict(team=TEAM+' copy'),dict(revoked=True),dict(admin=False),
                         dict(management='JB MG 111111111111')):
            with self.assertRaises(InvalidSettings):
                self.attempt(**override)
        self.vault.read.assert_not_called()
        self.vault.read.return_value='other'
        with self.assertRaises(InvalidSettings):
            self.attempt()
        self.check.assert_not_called()

    def test_mismatched_identity(self):
        for obj in (dict(account_name='other@example.invalid'),dict(account_name='sample@example.invalid',team_name='Personal')):
            self.check.return_value=200,obj
            with self.assertRaises(InvalidSettings):
                self.attempt()


class Ledger(unittest.TestCase):
    def setUp(self):
        self.evidence=json.loads((FOLDER/'team_checks.json').read_text())

    def test_every_receipt_is_used_without_cross_case_video(self):
        rows={}
        def accept(key,ids,advice,tests,observations,films,**other):
            self.assertNotIn(key,rows)
            self.assertEqual(len(tests),3)
            self.assertTrue(all(type(x[0])==bool for x in tests))
            ids=set(observations['transactions'])
            self.assertEqual(len(films),1)
            self.assertEqual(ids,{s['sample'] for s in self.evidence['films'][films[0]]['steps']})
            rows[key]=ids
        complete(accept,self.evidence)
        self.assertEqual(set.union(*rows.values()),set(self.evidence['calls']))

    def test_foreign_charge_and_duplicate_rejected(self):
        for field,val in [('ref','invalid'),('price','3'),('matches',2),('input',999)]:
            log=self.evidence['calls']['G11']['log']
            orig=log[field]
            log[field]=val
            with self.assertRaises((ValueError,AssertionError)):
                reconcile(self.evidence)
            log[field]=orig

    def test_activity_must_reconcile(self):
        self.evidence['activity']['tokenTotal']+=1
        with self.assertRaises((ValueError,AssertionError)):
            reconcile(self.evidence)

