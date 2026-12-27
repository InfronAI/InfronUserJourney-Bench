import json
import unittest
from copy import deepcopy

from gateway_bench.request_preview import TEST_TOOLS, UNKNOWN, compare, same, validate_preview


def diagnostic(body):
    return {"debug_info": {"request": {"http": {
        "headers": {"Authorization": "sensitive-header"}, "body": body
    }}}}


class PreviewTest(unittest.TestCase):
    def test_preview_is_not_echo_and_missing_is_not_dropped(self):
        for obj in ({}, {"request": {"stop": ["#"]}}, {"debug_info": {"request": {}}},
                    diagnostic("not json"), diagnostic({"headers": {"test": True}})):
            with self.subTest(obj=obj):
                result = compare({"stream": False, "stop": ["#"]}, obj)
                self.assertIsNone(result["path"])
                for k in ["matched", "missing", "changed", "added"]:
                    self.assertEqual([], result[k])

    def test_preserve_types_and_order_and_redact(self):
        sent = dict(temperature=0, stream=False, top_p=1, stop=["#", "END"], tools=TEST_TOOLS,
                    debug_request=True, messages=[{"content":"private-text"}])
        received = {**sent, "temperature":False, "stop":["END", "#"], "max_tokens":48}
        del received["stream"]
        received["tools"] = deepcopy(TEST_TOOLS)
        received["tools"][0]["function"]["name"] = "private-function"
        for body in (received, json.dumps(received)):
            result = compare(sent, diagnostic(body))
            self.assertEqual(result["path"], "debug_info.request.http.body")
            self.assertEqual(result["changed"], ["temperature","stop","tools"])
            self.assertEqual(result["matched"], ["top_p"])
            self.assertEqual(result["added"], ["max_tokens"])
            self.assertEqual(result["missing"], ["stream"])
            self.assertEqual(result["observed"]["tools"], UNKNOWN)
            self.assertNotRegex(json.dumps(result), "sensitive-header|private-|messages|headers|Authorization")

    def test_zero_null_and_false_are_distinct(self):
        self.assertTrue(same(0, 0.0))
        self.assertFalse(same({"a":[0]}, {"a":[False]}))
        self.assertFalse(same({"stop":None}, {}))
        sent = dict(temperature=0, stop=None, stream=False, tools=TEST_TOOLS)
        result = compare(sent, diagnostic(sent))
        self.assertEqual(result["matched"], ["temperature","stop","stream","tools"])
        self.assertIsNone(result["observed"]["stop"])
        self.assertIs(result["observed"]["stream"], False)

    def test_publication_tied_to_receipt(self):
        sent = {"debug_request": True, "temperature": 0, "stream":False}
        sample = dict(id="P", ref="ref", output="693", **compare(sent,diagnostic({"temperature":0})))
        preview = dict(samples=[sample], parsed=1, received=1, amount="0.000012")
        ledger = {"P": dict(ref="ref", meteredUsd="0.000012", configuration=sent, output="693")}
        validate_preview(preview, ledger)
        for mutation in [dict(ref="wrong"),dict(output="other"),dict(observed={"headers":{}}),
                         dict(sent=dict(sent,temperature=False))]:
            with self.subTest(change=mutation),self.assertRaises(ValueError):
                validate_preview(dict(preview,samples=[dict(sample,**mutation)]),ledger)
        with self.assertRaises(ValueError):
            validate_preview(dict(preview,amount="0"),ledger)
        with self.assertRaises(ValueError):
            validate_preview(dict(preview,samples=[sample,sample]),ledger)

