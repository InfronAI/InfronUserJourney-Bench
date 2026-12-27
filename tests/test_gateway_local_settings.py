"""Settings checks never read user credentials, send email or contact a model provider."""
import http.client
import json
from pathlib import Path
import smtplib
import socket
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from gateway_bench.connection_tests import (
    check_mail, check_provider, confirm_mail, endpoint, public_socket, routes, send_self)
from gateway_bench.local_settings import InvalidSettings, Settings
from serve_report import HOST, ReportHandler, ThreadingHTTPServer


class MemoryVault(dict):
    def exists(self, service, account):
        return (service,account) in self

    def save(self, service, account, value):
        self[service,account]=value

    def read(self, service, account):
        return self[service,account]


class AccessTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        self.vault=MemoryVault()
        self.http=Mock(return_value=(401,{}))
        self.send=Mock()
        self.receive=Mock(return_value='received')
        self.settings=Settings(self.root,self.vault,
            lambda base,key:check_provider(base,key,self.http),
            lambda profile,password:check_mail(profile,password,self.send,self.receive))
        self.provider=dict(kind='provider',action='save',id='custom',token=self.settings.token,
                           endpoint='https://api.example.org/v1/',apiKey='example-placeholder')
        self.mail=dict(kind='mail',action='save',id='test',token=self.settings.token,
                       address='person@example.org',server='smtp.example.org',port='587',password='example-placeholder')

    def check_private(self,public):
        for path in self.root.rglob('*.json'):
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            self.assertNotIn(self.provider['apiKey'],path.read_text())
        self.assertNotIn(self.provider['apiKey'],json.dumps(public))
        self.assertEqual(len(self.vault),1)

    def test_save_then_one_sample_with_free_model(self):
        self.http.side_effect=[
            (200,{'data':[{'id':'embedding-small'}, {'id':'text-large'}, {'id':'text-mini:free'}]}),
            (200,{'choices':[{'message':{'content':'OK'}}]})]
        view=self.settings.handle(self.provider)
        self.check_private(view)
        row=view['items']['custom']
        self.assertTrue(row['saved'])
        self.assertEqual(row['check']['model']['state'],'ok')
        self.assertEqual(self.http.call_count,2)
        self.assertTrue(self.http.call_args_list[0].args[0].endswith('/models'))
        url,_,_,payload=self.http.call_args.args
        self.assertEqual(url,'https://api.example.org/v1/chat/completions')
        self.assertEqual(payload['model'],'text-mini:free')
        self.assertEqual(payload['max_tokens'],128)
        reopened=Settings(self.root,self.vault).view('provider')
        self.assertEqual(reopened['items'],view['items'])
        self.assertEqual(self.http.call_count,2)

    def test_distinct_model_retries_stop_after_six_alternatives(self):
        models=['text-small-'+str(i) for i in range(9)]
        self.http.side_effect=[(200,{'data':models+models})]+[(429,{})]*7
        check=self.settings.handle(self.provider)['items']['custom']['check']
        self.assertEqual(self.http.call_count,8)  # One list request and at most seven model calls
        self.assertEqual([a['modelId'] for a in check['attempts']],models[:7])
        self.assertEqual(check['model']['state'],'error')
        self.assertEqual(check['modelId'],models[6])

    def test_retry_on_error_or_empty_and_stop_at_first_text(self):
        items=[{'id':'audiofx'}, {'id':'mixed-mini','architecture':{'output_modalities':['text','audio']}},
               {'id':'photo','output_modalities':['image']},'a:free','A:free','b:free','c:free','d:free','e:free']
        self.http.side_effect=[
            (200,{'data':items}), (200,{'choices':[{'message':{'content':'  '}}]}),
            TimeoutError(), (403,{}), (200,{'choices':[{'message':{'content':'OK'}}]})]
        check=self.settings.handle(self.provider)['items']['custom']['check']
        self.assertEqual(len(check['attempts']),4)
        self.assertEqual([a['modelId'].lower() for a in check['attempts']],['a:free','b:free','c:free','d:free'])
        self.assertEqual(check['modelId'],'d:free')
        self.assertEqual(check['model']['state'],'ok')
        self.assertEqual(self.http.call_count,5)

    def test_gmail_uses_readonly_search_for_the_exact_message(self):
        with patch('gateway_bench.connection_tests.GmailIMAP') as imap:
            client=imap.return_value.__enter__.return_value
            client.select.return_value=('OK',[b'123'])
            client.uid.return_value=('OK',[b'321'])
            address=self.mail['address']
            profile={'address':address,'smtp':{'SMTPServer':'smtp.gmail.com','SMTPAccount':address}}
            result=check_mail(profile,'sample placeholder',send=self.send)
            self.assertEqual(result['receive']['state'],'ok')
            self.assertEqual(self.send.call_args.args[1],'sampleplaceholder')
            client.select.assert_called_once_with('INBOX',readonly=True)
            client.uid.assert_called_once_with('SEARCH',None,'TO','"'+address+'"','FROM','"'+address+'"',
                                               'SUBJECT','"'+self.send.call_args.args[2]+'"')
            client.fetch.assert_not_called()

    def test_insufficient_balance_only_attempts_remaining_free_models(self):
        items=[{'id':'first:free'}, {'id':'another','input_price':1,'output_price':1},
               {'id':'free-text','pricing':[],'input_price':0,'output_price':0}]
        self.http.side_effect=[(200,{'data':items}),(402,{}),(402,{})]
        result=check_provider('https://example.org/v1','sample',self.http)
        self.assertEqual([item['modelId'] for item in result['attempts']],['free-text','first:free'])
        self.assertEqual(self.http.call_count,3)
        self.assertEqual(self.http.call_args.args[3]['max_tokens'],128)

    def test_bad_key_does_not_invoke_model_and_can_recheck(self):
        first=self.settings.handle(self.provider)['items']['custom']['check']
        self.assertEqual(first['api']['state'],'error')
        self.assertEqual(first['model']['state'],'pending')
        self.http.assert_called_once()
        self.http.side_effect=[(200,{'data':[{'id':'mini'}]}),(403,{'error':'untrusted'})]
        check=self.settings.handle(dict(self.provider,action='check',apiKey=''))['items']['custom']['check']
        self.assertEqual(check['api']['state'],'ok')
        self.assertEqual(check['model']['state'],'error')
        self.assertNotIn('untrusted',json.dumps(check))
        with self.assertRaises(InvalidSettings):
            self.settings.handle(dict(self.provider,endpoint='https://other.example.org',apiKey=''))

    def test_protocol_detection_and_empty_model_responses(self):
        self.assertEqual(endpoint('https://openrouter.ai'),'https://openrouter.ai/api/v1')
        self.assertEqual(routes('https://api.anthropic.com')[1],'messages')
        for suffix in ['responses','messages','chat/completions']:
            self.http.side_effect=[(200,{'data':['mini']}),(200,{})]
            result=check_provider('https://example.org/v1/'+suffix,'sample',self.http)
            self.assertEqual(result['model']['state'],'error')
            self.assertEqual(self.http.call_args.args[2],suffix)
        self.http.reset_mock()
        self.http.side_effect=[(200,{'data':['text-embedding']})]
        result=check_provider('https://example.org/v1','sample',self.http)
        self.assertEqual(result['model']['state'],'error')
        self.http.assert_called_once()

    def test_no_arbitrary_address_or_secret_forwarding(self):
        for target in ('http://example.org','https://user@example.org','https://127.0.0.1',
                       'https://example.org/a?secret','https://localhost','https://example.org/../api'):
            with self.assertRaises(InvalidSettings):
                self.settings.handle(dict(self.provider,endpoint=target))
        with patch('socket.getaddrinfo',return_value=[(socket.AF_INET,1,6,'',('127.0.0.1',443))]):
            with self.assertRaises(OSError):
                public_socket('example.org',443,1)
        with self.assertRaises(InvalidSettings):
            self.settings.handle(dict(self.provider,token='bad'))
        self.http.assert_not_called()
        self.assertFalse(self.vault)

    def test_mail_roles_and_delivery(self):
        view=self.settings.handle(self.mail)
        self.check_private(view)
        self.send.assert_called_once()
        self.receive.assert_called_once_with(self.mail['address'],self.send.call_args.args[2])
        row=view['items']['test']
        self.assertTrue(row['saved'])
        self.assertEqual(row['check']['receive']['state'],'ok')
        defaults=json.loads((self.root/'private-mail/defaults.json').read_text())
        self.assertEqual(defaults['loginMethod'],'email_magic_link')
        self.assertEqual({r['loginMethod'] for r in view['items'].values()},{'email_magic_link'})
        roles=defaults['roles']
        self.assertEqual(roles,dict(primary='infron',test='gettrust',member='gmail'))
        with self.assertRaises(InvalidSettings):
            self.settings.handle(dict(self.mail,id='primary'))
        with self.assertRaises(InvalidSettings):
            self.settings.handle(dict(self.mail,server='smtp.other.org',password=''))
        self.receive.return_value='pending'
        view=self.settings.handle(dict(self.mail,action='check',password=''))
        self.assertEqual(view['items']['test']['check']['receive']['state'],'pending')

    def test_mail_failure_does_not_claim_delivery(self):
        self.send.side_effect=smtplib.SMTPAuthenticationError(535,b'untrusted')
        view=self.settings.handle(self.mail)
        self.receive.assert_not_called()
        result=view['items']['test']['check']
        self.assertEqual(result['send']['state'],'error')
        self.assertEqual(result['receive']['state'],'pending')
        self.assertNotIn('untrusted',json.dumps(result))

    def test_recipient_is_confined_to_sender_with_tls(self):
        self.settings.handle(self.mail)
        profile,password,subject=self.send.call_args.args
        with patch('gateway_bench.connection_tests.SecureSMTP') as smtp:
            send_self(profile,password,subject)
            client=smtp.return_value
            self.assertEqual([e[0] for e in client.method_calls],['starttls','login','send_message','close'])
            self.assertEqual(client.send_message.call_args.kwargs['to_addrs'],[profile['address']])
        with patch('subprocess.run',return_value=Mock(stdout='received\n',returncode=0)) as run:
            self.assertEqual(confirm_mail(profile['address'],subject),'received')
            self.assertNotIn(profile['address'],run.call_args.args[0])
            self.assertNotIn(password,run.call_args.kwargs['input'])

    def test_loopback_and_request_protection(self):
        with ThreadingHTTPServer((HOST,0),ReportHandler) as server:
            server.settings=self.settings
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                port=server.server_port
                headers={'Content-Type':'application/json','Origin':f'http://{HOST}:{port}','X-JourneyBench':'settings'}
                def post(body,extra=None):
                    conn=http.client.HTTPConnection(HOST,port,timeout=3)
                    try:
                        conn.request('POST','/_local/settings',json.dumps(body),headers| (extra or {}))
                        resp=conn.getresponse()
                        self.assertEqual(resp.getheader('Cache-Control'),'no-store')
                        return resp.status,json.loads(resp.read())
                    finally:
                        conn.close()
                body={'kind':'provider','action':'view'}
                for bad in ({'Origin':'https://other.test'},{'Host':'other.test'},
                            {'X-JourneyBench':''},{'Sec-Fetch-Site':'cross-site'},{'Content-Type':'text/plain'}):
                    self.assertEqual(post(body,bad)[0],403)
                self.assertEqual(post(dict(self.provider,token=''))[0],400)
                status,view=post(body)
                self.assertEqual(status,200)
                self.assertEqual(view['items'],{})
                self.http.assert_not_called()
                status,view=post(dict(self.provider,token=view['token']))
                self.assertEqual(status,200)
                self.check_private(view)
            finally:
                server.shutdown()
                worker.join()
