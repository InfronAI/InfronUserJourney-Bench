"""Verify the report policy without reading old exports or any user configuration."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from gateway_bench.experiment_media import select_recordings


class ExperimentMedia(TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.assets={}
        self.record=self.example(1)

    def example(self,day,site='one'):
        prefix=f'{site}/records/{day}'
        row={'task':'G01','product':site,'movie':prefix+'.mp4','record':prefix+'.json',
             'frames':prefix+'-frames.json','steps':[{'frame':'still'}],
             'began':f'2026-12-{day:02}T04:00:00Z','friction':[{'fix':'缩短流程'}]}
        for name in [row['movie'],row['record'],row['frames'],prefix+'.jpg',site+'/screens/still.jpg']:
            path=self.root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(name.encode())
            self.assets[name]=path
        return row

    def choose(self,*records):
        sources=[{'G01':{r['product']:r}} for r in records]
        return select_recordings(sources,self.assets)

    def test_both_movie_and_substantive_subject_fix_required(self):
        for record in [dict(self.record,friction=[]),dict(self.record,friction=[{'fix':' '}],fix=''),
                       dict(self.record,movie='missing.mp4'),dict(self.record,movie=None)]:
            self.assertEqual(self.choose(record),({},{}))
        self.assets[self.record['movie']].write_bytes(b'')
        self.assertEqual(self.choose(self.record),({},{}))

    def test_latest_eligible_per_task_and_site(self):
        newer=self.example(2)
        no_fix=dict(self.example(3),friction=[])
        other=dict(self.example(4,'two'),friction=[],fix='显示入口')
        for order in [(newer,other,self.record,no_fix),(no_fix,self.record,other,newer)]:
            runs,assets=self.choose(*order)
            self.assertEqual(runs['G01'],{'one':newer,'two':other})
            self.assertEqual({name for name in assets if name.endswith('.mp4')},{newer['movie'],other['movie']})
            self.assertFalse(any('/records/1' in name or '/records/3' in name for name in assets))

    def test_missing_evidence_or_mixed_identity_blocks_publication(self):
        with self.assertRaises(ValueError):
            self.choose(dict(self.record,task='G02'))
        self.assets.pop(self.record['frames'])
        with self.assertRaises(ValueError):
            self.choose(self.record)
