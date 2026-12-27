"""Verify published static links, the current bundle, and local media range responses."""
from collections import Counter
from html.parser import HTMLParser
from http.client import HTTPConnection
import json
from pathlib import Path
import re
from urllib.parse import unquote,quote,urlsplit
from zipfile import ZipFile

from serve_report import HOST, REPORT, running

HOME=Path(__file__).resolve().parents[1]
PRIVATE=re.compile(rb'[\w.+-]+@(?:gettrust|infron)\.ai|SMTP(?:Account|Token|From),|work/private-mail|'
                   rb'\bsk-[A-Za-z0-9_-]{16,}|/Users/|/var/folders/',re.I)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls=[]

    def handle_starttag(self,tag,attrs):
        if tag=='a':
            self.urls.append(dict(attrs)['href'])


def home_links():
    page=Links()
    markup=(HOME/'打开测试报告.html').read_text()
    page.feed(markup)
    assert not PRIVATE.search(markup.encode())
    assert {'scenes','records','compare','method','connect'} == {
        urlsplit(href).fragment for href in page.urls if urlsplit(href).fragment}
    assert len(set(page.urls))==len(page.urls)>=7
    assert not re.search(r'同题对比|版本沿革|草案|专题|[vV][12]\b|#issues|#diagnose',markup)
    for href in page.urls:
        url=urlsplit(href)
        assert not url.scheme and not url.netloc and not url.query
        path=HOME/unquote(url.path)
        assert path.resolve().is_relative_to(HOME) and path.is_file()
    return len(page.urls)


def check_text(p):
    if p.suffix in ('.html','.md','.json','.csv','.py'):
        assert not PRIVATE.search(p.read_bytes()),'private material '+p.name
    if p.suffix=='.xlsx':
        with ZipFile(p) as z:
            for name in z.namelist():
                if name.endswith(('.xml','.rels')):
                    assert not PRIVATE.search(z.read(name)),'private material '+name


def verify_http(folder,port):
    assert running(folder,port)
    counts=Counter()
    for path in folder.rglob('*'):
        if not path.is_file():continue
        assert not path.is_symlink()
        check_text(path)
        rel=path.relative_to(folder).as_posix()
        conn=HTTPConnection(HOST,port,timeout=10)
        headers={}
        code=200
        size=path.stat().st_size
        if path.suffix=='.mp4':
            start=max(0,size-1337)
            headers['Range']=f'bytes={start}-'
            code=206
        else:
            start=0
        try:
            conn.request('GET','/'+quote(rel,safe='/'),headers=headers)
            r=conn.getresponse()
            assert r.status==code and int(r.getheader('Content-Length'))==size-start,rel
            if code==206:
                assert r.getheader('Content-Range')==f'bytes {start}-{size-1}/{size}'
            with path.open('rb') as stream:
                stream.seek(start)
                assert r.read()==stream.read(),rel
            counts[code]+=1
        finally:
            conn.close()
    return dict(counts)


def main():
    if not __debug__:raise SystemExit('Run without -O')
    links=home_links()
    counts=verify_http(REPORT,8788)
    rows=json.loads((REPORT/'gw/records.json').read_text())
    verified=json.loads((REPORT/'gw/Infron-results.json').read_text())
    supplement=json.loads((REPORT/'gw/Infron-coverage.json').read_text())
    assert all((REPORT/'gw'/r['movie']).is_file() for r in supplement['rows'].values())
    assert {r['taskId'] for r in rows}==verified['rows'].keys()
    films={r['media']['movie'] for r in rows}|{f['movie'] for f in supplement['films'].values()}
    assert len(films)==counts[206]
    for path in ('/_local/settings','/private-mail/defaults.json','/gw/retest-index.json','/gw/attempts.json'):
        conn=HTTPConnection(HOST,8788,timeout=10)
        try:
            conn.request('GET',path)
            assert conn.getresponse().status==404
        finally:
            conn.close()
    print({'entryLinks':links,'responses':counts,'movies':len(films),'results':len(rows)})


if __name__=='__main__':main()
