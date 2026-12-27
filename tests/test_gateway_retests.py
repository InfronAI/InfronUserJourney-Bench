import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from gateway_bench import ROOT
from gateway_bench.protocol import digest
from gateway_bench.retests import INDEX, project, read_checked, snapshot, sources, validate


class Retests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.suite=json.loads((ROOT/'suite.json').read_text())
        cls.state=json.loads(INDEX.read_text())

    def test_snapshot_independent_from_exercise(self):
        before=copy.deepcopy(self.suite)
        info=snapshot(self.suite)
        self.assertEqual(info,self.state)
        self.assertEqual(self.suite,before)
        for r,n,films in zip(info['rounds'],[126,84],[42,28]):
            rows=[v for group in r['rows'].values() for v in group.values()]
            self.assertEqual(len(rows),n)
            self.assertEqual(sum(v['film'] for v in rows),films)
            self.assertTrue(all(v['time'] or v['status']=='waiting' for v in rows))

    def test_incomplete_or_sensitive_records_rejected(self):
        for changes in ({'raw':'private content'}, {'time':'2026-12-15T12:08:00'},
                        {'time':'2027-12-31T12:00:00Z'}, {'status':'unseen'},
                        {'limits':' '}, {'note':'unknown@example.test'},
                        {'status':'waiting','time':None,'film':True}):
            with self.subTest(changes=changes):
                data=copy.deepcopy(self.state)
                data['rounds'][1]['rows']['G01']['openrouter'].update(changes)
                with self.assertRaises(ValueError):
                    validate(data,self.suite)

    def test_round_identity_and_coverage(self):
        for key,value in [('actor',['other']),('labels',{}),('rounds',[])]:
            with self.assertRaises(ValueError):
                validate(dict(self.state,**{key:value}),self.suite)
        data=copy.deepcopy(self.state)
        data['rounds'][0]['rows']['G01'].pop('requesty')
        with self.assertRaises(ValueError):
            validate(data,self.suite)

    def test_two_roles_and_times_cannot_be_swapped(self):
        from gateway_bench.member_history import validate as checked
        entries=self.state['membership']
        self.assertEqual(len(checked(entries)),34)
        self.assertEqual(entries[21]['stage'],'管理员复查')
        self.assertEqual(entries[-1]['stage'],'恢复测试组织')
        self.assertEqual([r['stage'] for r in entries[18:21]],['确认主动退出','刷新前仍有旧条目','刷新后复查'])
        self.assertEqual(len([r for r in entries if r['round']==2 and r['site']=='openrouter']),1)
        self.assertTrue(all('@' not in str(row) for row in entries))
        for key,v in [('site','infron'),('workspace','other'),('receipt','filtered'),('sha256','0'),
                      ('at',entries[1]['at']),('note','注册失败'),('identity','person@example.org')]:
            changed=copy.deepcopy(entries)
            changed[0][key]=v
            with self.subTest(key=key),self.assertRaises(ValueError):checked(changed)

    @unittest.skipUnless(all((p/'manifest.sha256').exists() for p in sources()),'requires both original exports')
    def test_invitation_failure_is_not_a_registration(self):
        from gateway_bench.member_history import projection
        first,second=sources()
        field={j['name']:j for j in json.loads((first/'audit/scopes.json').read_text())}
        table=json.loads((second/'receipts.json').read_text())['events']
        self.assertEqual(projection(field,table),self.state['membership'])
        for tag,col,v in [('requesty-pair-alias-declined','emailsSent',1),
                          ('requesty-pair-cleanup','memberCount',2),('infron-pair-member-roster','memberRole',False)]:
            altered=copy.deepcopy(field)
            altered['workspaces/'+tag+'.json']['fields'][col]=v
            with self.subTest(event=tag),self.assertRaises(ValueError):projection(altered,table)
        for col,v in [('count',2),('admin',True),('resend',True),('matched',False)]:
            changed=copy.deepcopy(table)
            changed['workspaces/requesty-member-sent.json']['fields'][col]=v
            with self.subTest(key=col),self.assertRaises(ValueError):projection(field,changed)

        for tag,key,value in [('identity','matched',False),('access','billing',True),
                              ('logs','rows',[]),('roster','memberRow',{}),('left','explicit',False),
                              ('before-refresh','attemptedEntry',True),('exit','absentA',False)]:
            changed=copy.deepcopy(table)
            changed['workspaces/requesty-member-'+tag+'.json']['fields'][key]=value
            with self.subTest(event=tag),self.assertRaises(ValueError):projection(field,changed)

        for tag,key,value in [('pair-cleanup','pendingCount',1),('pair-B-roster','ownerOnly',False),
                               ('pair-audit','rows',[]),('pair-audit-window','week',False),
                               ('pair-audit-filter','blankSearch',False),('pair-audit-restored','noFilter',False),
                               ('pair-admin-users','count',2),('pair-logs-after','rows',[])]:
            changed=copy.deepcopy(table)
            changed['workspaces/requesty-'+tag+'.json']['fields'][key]=value
            with self.subTest(event=tag),self.assertRaises(ValueError):projection(field,changed)

    def test_read_requires_unique_matching_digest(self):
        with TemporaryDirectory() as d:
            p=Path(d)
            body=b'{}'
            (p/'results.json').write_bytes(body)
            line=digest(body)+'  results.json\n'
            for text in ('',line+line,line.replace('results','other'),line):
                (p/'manifest.sha256').write_text(text)
                if text==line:
                    self.assertEqual(read_checked(p),({},digest(body)))
                else:
                    with self.assertRaises(ValueError):
                        read_checked(p)
            (p/'results.json').write_bytes(b'{"stale":true}')
            with self.assertRaises(ValueError):
                read_checked(p)

    @unittest.skipUnless(all((p/'manifest.sha256').exists() for p in sources()),'requires both original exports')
    def test_report_matches_and_does_not_admit_cross_round_swaps(self):
        folders=sources()
        self.assertEqual(project(self.suite,folders),self.state)
        with self.assertRaises(ValueError):
            project(self.suite,folders[::-1])
        with TemporaryDirectory() as d:
            p=Path(d)
            obj,_=read_checked(folders[1])
            row=obj['tasks'][0]['sites']['openrouter']
            for key,value in [('previous','changed'),('site','infron'),('id','G02-openrouter')]:
                old=row[key]
                row[key]=value
                raw=json.dumps(obj).encode()
                (p/'results.json').write_bytes(raw)
                (p/'manifest.sha256').write_text(digest(raw)+'  results.json\n')
                with self.assertRaises(ValueError):
                    project(self.suite,(folders[0],p))
                row[key]=old


if __name__=='__main__':
    unittest.main()
