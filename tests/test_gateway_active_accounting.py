"""A report refresh or server restart must never restore the whole budget."""
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime, timezone
from decimal import Decimal
from gateway_bench.current_round import check_receipts
from unittest.mock import patch
import json
import unittest

from gateway_bench.local_settings import InvalidSettings
from gateway_bench.retest_service import round_cost


class PublicationLedger(unittest.TestCase):
    def setUp(self):
        self.begin = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.entry = dict(id='q', ref='sample-1', route='test', model='m', at=self.begin.isoformat(),
                          http=429, billMatched=True, meteredUsd='0')

    def test_shared_zero_cost_error(self):
        rows = {key: dict(receipts=[self.entry.copy()]) for key in ['G13', 'COM03']}
        check_receipts([self.entry], rows, self.begin)
        self.assertEqual(self.entry['tasks'], ['COM03', 'G13'])

    def test_reject_duplicate_and_old_ledger_entries(self):
        for change in [dict(id='q2'), dict(ref='second'), dict(ref='', id='q2'),
                       dict(id='q2', ref='second', at='2025-12-31T23:59:59Z')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_receipts([self.entry, dict(self.entry, **change)], {}, self.begin)

    def test_reject_missing_or_inconsistent_sample(self):
        for field in ['id', 'ref', 'http', 'route', 'model', 'at', 'billMatched', 'meteredUsd']:
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_receipts([self.entry], {'test': dict(receipts=[{**self.entry, field:'mismatch'}])}, self.begin)
        with self.assertRaises(ValueError):
            check_receipts([self.entry], {'test': dict(receipts=[self.entry] * 2)}, self.begin)


class BatchUsage(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / 'events').mkdir()
        (self.base / 'checks').mkdir()
        self.write('plan', dict(id='active'))
        mock = patch('gateway_bench.current_round.folder', return_value=self.base)
        mock.start()
        self.addCleanup(mock.stop)

    def write(self, key, value):
        (self.base / (key + '.json')).write_text(json.dumps(value))

    def test_refuses_wrong_round(self):
        with self.assertRaises(InvalidSettings):
            round_cost('inactive')

    def test_live_reservations_and_billing(self):
        self.assertEqual(round_cost('active'), 0)
        self.write('events/first', dict(billMatched=True, meteredUsd='0.000007', reserved='0.4'))
        self.write('events/open', dict(billMatched=False, reserved='0.12'))
        self.write('checks/realtime', dict(eventCost='0.000313'))
        self.assertEqual(round_cost('active'), Decimal('0.220007'))
        self.write('events/open', dict(billMatched=True, meteredUsd='0'))
        self.write('checks/realtime', dict(billMatched=True, meteredUsd='0.000313'))
        self.assertEqual(round_cost('active'), Decimal('0.000320'))

    def test_no_negative_charge_credit(self):
        for amount in ('-1', 'NaN', 'Infinity'):
            self.write('events/bad', dict(billMatched=True, meteredUsd=amount))
            with self.assertRaises(InvalidSettings):
                round_cost('active')

