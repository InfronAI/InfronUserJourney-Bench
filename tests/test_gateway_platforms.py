"""Ensure configuration templates and historical measurements keep distinct scopes."""
import json
import unittest
from html.parser import HTMLParser
from urllib.parse import urlsplit

from gateway_bench import ROOT
from gateway_bench.connections import CLIENTS, SITES, observations


class SecurityPolicy(HTMLParser):
    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == 'meta' and fields.get('http-equiv') == 'Content-Security-Policy':
            self.policy = dict((s.split()[0], s.split()[1:]) for s in fields['content'].split(';') if s.strip())


class GatewayPlatforms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidates = json.loads((ROOT / 'candidate-products.json').read_text())['products']
        cls.active = observations()

    def test_candidate_catalog_has_separate_deployment_segments(self):
        self.assertGreaterEqual(len(self.candidates), 6)
        self.assertEqual(len({p['id'] for p in self.candidates}), len(self.candidates))
        self.assertIn('self_hosted_reference', {p['segment'] for p in self.candidates})
        for p in self.candidates:
            self.assertTrue(p['name'] and p['evidence'])
            self.assertTrue(all(url.startswith('https://') for url in [p['home'],p['docs'],*p['evidence']]))
            self.assertNotIn('next', p)

    def test_candidates_have_no_default_template_or_result(self):
        unconfigured = {p['id'] for p in self.candidates}
        self.assertTrue(unconfigured.isdisjoint(SITES))
        for client in CLIENTS:
            self.assertTrue(unconfigured.isdisjoint(self.active['matrix'][client]))
        self.assertTrue(unconfigured.isdisjoint(r['site'] for r in self.active['log']['results']))

    def test_connection_tests_only_through_same_origin_service(self):
        page = SecurityPolicy()
        page.feed((ROOT / 'index.html').read_text())
        targets = {urlsplit(r['target']) for client in self.active['matrix'].values() for r in client.values()}
        self.assertTrue(all(t.scheme == 'https' and not t.username and not t.query for t in targets))
        self.assertEqual(set(page.policy['connect-src']), {"'self'"})
        self.assertEqual(page.policy['default-src'], ["'none'"])
        self.assertEqual(page.policy['form-action'], ["'none'"])

    def test_only_current_catalog_and_method_are_published(self):
        source = (ROOT / 'build.py').read_text()
        for term in ('scenario-roadmap', 'scenario-scorecard'):
            self.assertNotIn(term, source)
            self.assertFalse(list(ROOT.glob(term + '*.json')))
        for name in ('method.js','viewer.js'):
            text = (ROOT / name).read_text()
            for term in ('同题对比','草案','下一批','专题','工具与下载'):
                self.assertNotIn(term, text)
