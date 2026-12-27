"""Document review is separate from product execution. Never promote a text match to a pass."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re

from . import ROOT
from .protocol import SECRETS, content, digest, load, require, unique

NAME = 'infron-guides.json'
DOC_ROOT = 'https://infron.ai/docs/'
TABS = {'dashboard':'Dashboard', 'features':'产品与 API', 'errors':'网关报错'}
LABELS = {'guide':'有操作说明','partial':'说明不全','missing':'未找到'}
ERROR_LABELS = {'guide':'有处理步骤','partial':'排障不全','missing':'未找到'}


def validate(audit, questions):
    datetime.fromisoformat(audit['checked'])
    require(not SECRETS.search(content(audit)), '核验材料含敏感字段')
    docs = audit['docs']
    groups = unique(audit['groups'])
    tests = unique(audit['cases'])
    require(len(docs)==len({d['path'] for d in docs}) and all(
        re.fullmatch('[a-z0-9]+[a-z0-9./-]*',d['path']) and '..' not in d['path']
        and d['title'] and d.get('http')==200 and d.get('matchedTitle') is True
        and datetime.fromisoformat(d['checkedAt']).tzinfo and re.fullmatch('[0-9a-f]{64}',d['sha256']) for d in docs), '文档索引无效')
    require({g['area'] for g in groups.values()}==TABS.keys() and
            groups.keys()=={t['group'] for t in tests.values()} and
            all(g['path'].startswith('/') and g['setup'] and g['restore'] and g['role'] for g in groups.values()),
            '功能组、操作条件或清理方式不完整')
    pages = set(range(len(docs)))
    require({i for c in tests.values() for i in c['refs']}==pages, '存在未分配到用例的文档')
    for k,c in tests.items():
        require((c['task'] is None or c['task'] in questions) and c['status'] in LABELS and len(c['refs'])==len(set(c['refs'])) and c['question'].endswith('？')
                and c['action'] and c['expect'] and c['note'] and c['query']
                and c['refs'] and set(c['hits']) <= pages and c['hits']==sorted(set(c['hits'])),
                '用例或证据字段不完整 '+k)
    require(len({c['question'] for c in tests.values()})==len(tests), '功能问题重复')
    codes = [k[1:] for k in tests if re.fullmatch(r'E\d{3}',k)]
    require(codes==audit['logCodes']==audit['docCodes'] and
            all(tests['E'+code]['query']==code for code in codes), '错误筛选、文档和用例未对齐')
    return audit


def load_audit(questions):
    return validate(json.loads(load(ROOT/'guide_audit.json')),questions)


def parse_pages(index, parts):
    """Match GitBook's ordered Markdown export, ignoring headings inside example code."""
    links = re.findall(r'\[([^\]]+)\]\(https://infronai\.gitbook\.io/docs/([^)]+?)\.md\)',index)
    pages = []
    for part in parts:
        pos = len(pages)
        require(pos<len(links), '文档分卷超出索引')
        offset = part.index('# '+links[pos][0]+'\n')
        pages.extend(re.split(r'\n\n\n(?=# )',part[offset:]))
    require(len(pages)==len(links)>0, '文档索引和分卷数量不一致')
    for (title,path),text in zip(links,pages,strict=True):
        require(text.splitlines()[0].strip()=='# '+title, '分卷标题不匹配 '+path)
    return [(path,text) for (_,path),text in zip(links,pages,strict=True)]


def review_changes(audit, pages):
    """Re-run the literal searches. Report drift for human review, never rewrite decisions."""
    old = {d['path']:d['sha256'] for d in audit['docs']}
    new = {path:digest(text.encode()) for path,text in pages}
    changed = sorted(p for p in old.keys()|new.keys() if old.get(p)!=new.get(p))
    texts = {p:s.replace('\\_', '_').casefold() for p,s in pages}
    codes = re.findall(r'^\* \*\*(\d{3}):',dict(pages).get('llm-apis/api-guides/errors-code',''),re.M)
    affected = []
    for c in audit['cases']:
        paths = {audit['docs'][i]['path'] for i in c['refs']}
        hits = {p for p,s in texts.items() if c['query'].casefold() in s}
        if paths.intersection(changed) or hits!={audit['docs'][i]['path'] for i in c['hits']}:
            affected.append(c['id'])
    return dict(pages=len(new),changed=changed,cases=affected,
                changedCodes=sorted(set(codes)^set(audit['logCodes'])))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='比较官方 Markdown 全文与文档核验快照')
    parser.add_argument('index', type=Path)
    parser.add_argument('parts',nargs='+',type=Path)
    args=parser.parse_args()
    snapshot=json.loads(load(ROOT/'guide_audit.json'))
    print(json.dumps(review_changes(snapshot,parse_pages(load(args.index),[load(f) for f in args.parts])),ensure_ascii=False))

