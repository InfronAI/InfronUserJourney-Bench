"""HTTP smoke checks for the current, single-release gateway report."""
from __future__ import annotations

from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
from urllib.parse import quote

ROOT=Path(__file__).resolve().parents[1]
REPORT=ROOT/'work/live_infron/report'


def get(path,method='GET',expected=200):
    con=HTTPConnection('127.0.0.1',8788,timeout=10)
    con.request(method,quote(path,safe='/'))
    res=con.getresponse()
    data=res.read()
    assert res.status==expected,(path,res.status,expected)
    con.close()
    return data,res.getheader('Content-Type','').split(';')[0]


def main():
    assert (REPORT/'index.html').is_file()
    assert not any((REPORT/p).exists() for p in ('pilot','reports','v09.html','batches.html'))
    files=[]
    for p in REPORT.rglob('*'):
        if not p.is_file(): continue
        rel=p.relative_to(REPORT)
        assert not p.is_symlink(),rel
        files.append(rel)
        data,mime=get('/'+rel.as_posix())
        assert data==p.read_bytes(),rel
        if p.suffix=='.html':
            if 'cards' not in rel.parts:
                assert all(token in data for token in (b'rel="icon"',b'rel="apple-touch-icon"',b'rel="manifest"')),rel
                assert '历史报告'.encode() not in data and b'v09.html' not in data,rel
        if p.parent.name=='screens' and p.suffix=='.jpg':
            assert sha256(data).hexdigest()==p.stem,(rel,'sha')
    manifest=json.loads((REPORT/'manifest.json').read_text())
    for icon in manifest['icons']:
        data,mime=get('/'+icon['src'])
        assert mime==icon['type'],icon
    assert len(files)>400
    print({'files':len(files),'current_only':True,'icons':len(manifest['icons'])})


if __name__=='__main__': main()
