"""Static contract tests and local fixture checks. No online client, credentials or cost."""
from ast import parse
import copy
from http.client import HTTPConnection
import json
import tomllib
import unittest
from urllib.parse import urlsplit

from gateway_bench.build import safe
from gateway_bench.connections import CLIENTS,SITES,MODEL,matrix,observations,validate
from gateway_bench.connection_probe import DUMMY,endpoint
from gateway_bench import route_recovery


class Connections(unittest.TestCase):
    def test_path_prefix_and_config_match(self):
        recipes=safe(matrix())
        self.assertEqual(set(recipes),{'codex','claude','opencode','python'})
        for k,client in CLIENTS.items():
            for site,info in SITES.items():
                with self.subTest(client=k,site=site):
                    r=recipes[k][site]
                    self.assertEqual(r['target'],r['base']+client['suffix'])
                    self.assertEqual(urlsplit(r['target']).scheme,'https')
                    self.assertTrue(r['source'].startswith('https://'))
                    self.assertNotIn('/v1/v1/',r['target'])
                    self.assertNotIn(DUMMY,r['sample'])
                    self.assertIn(MODEL,r['sample'])
                    self.assertIn(r['base'],r['sample'])
                    if k=='claude':
                        self.assertEqual(r['target'],info['origin']+'/v1/messages')
                        self.assertEqual(dict(line.split('=',1) for line in r['sample'].splitlines()),
                            {'ANTHROPIC_BASE_URL':info['origin'],'ANTHROPIC_MODEL':MODEL})
                    elif k=='codex':
                        self.assertEqual(r['target'],info['origin']+'/v1/responses')
                        conf=tomllib.loads(r['sample'])
                        p=conf['model_providers'][conf['model_provider']]
                        self.assertEqual((p['env_key'],p['wire_api']),('BENCH_API_KEY','responses'))
                        self.assertEqual(p['base_url'],r['base'])
                    elif k=='opencode':
                        cfg=json.loads(r['sample'])
                        self.assertEqual(cfg['provider']['bench']['options'],
                            {'baseURL':r['base'],'apiKey':'{env:BENCH_API_KEY}'})
                        self.assertIn(MODEL,cfg['provider']['bench']['models'])
                        self.assertEqual(r['target'],info['origin']+'/v1/chat/completions')
                    else:
                        parse(r['sample'])
                        self.assertEqual(r['target'],info['origin']+'/v1/chat/completions')

    def test_receipts_and_integrity(self):
        logs=safe(observations())['log']
        self.assertEqual(len(logs['results']),12)
        for changes in ({'model':False},{'bearer':False},{'readback':False},{'requests':0},{'exit':1},
                        {'endpoint':'/v1/v1/responses'},{'recipe':'0'*64},{'unsafe':'raw'}):
            with self.subTest(changes=changes):
                altered=copy.deepcopy(logs)
                altered['results'][0].update(changes)
                with self.assertRaises(ValueError):
                    validate(altered)
        with self.assertRaises(ValueError):
            validate(dict(logs,scope='production'))
        with self.assertRaises(ValueError):
            validate(dict(logs,results=logs['results'][1:]+logs['results'][-1:]))

    def test_bad_prefix_against_simplified_and_detailed_errors(self):
        doc=route_recovery.observations()
        for k,case in [*doc['clients'].items(),('claude',doc['control']['trial'])]:
            corrected=case['corrected']
            self.assertIn('/v1/v1/',case['bad'])
            self.assertEqual(case['bad'].replace('/v1/v1/','/v1/'),corrected['endpoint'])
            self.assertEqual(corrected['exit'],0)
            self.assertTrue(corrected['readback'])
            self.assertFalse(case['terse']['visible']['reason'])
            self.assertFalse(case['terse']['visible']['good_path'])
            if k!='claude':self.assertFalse(case['terse']['visible']['unknown_warning'])
        _,good,bad=route_recovery.copy_of_settings('claude')
        self.assertFalse(route_recovery.visible(bad,bad,good)['good_path'])
        self.assertTrue(route_recovery.visible(good,bad,good)['good_path'])
        tampered=copy.deepcopy(doc)
        tampered['clients']['claude']['corrected']['recipe']='000'
        with self.assertRaises(ValueError):
            route_recovery.validate(tampered)

    def test_simulator_detects_wrong_prefix(self):
        with endpoint('/api/v1/chat/completions','chat') as (origin,observed):
            local=urlsplit(origin)
            self.assertEqual(local.hostname,'127.0.0.1')
            for route,code in [('/v1/chat/completions',404),('/api/v1/v1/chat/completions',404),
                               ('/api/v1/chat/completions',200)]:
                conn=HTTPConnection(local.hostname,local.port,timeout=2)
                try:
                    conn.request('POST',route,json.dumps({'model':MODEL}),{'authorization':'Bearer '+DUMMY})
                    reply=conn.getresponse()
                    self.assertEqual(reply.status,code)
                    reply.read()
                finally:conn.close()
        self.assertEqual(len(observed),3)


if __name__=='__main__':
    unittest.main()
