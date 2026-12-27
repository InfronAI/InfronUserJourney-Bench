"""Static assets and curated report links for the local Infron evaluation dashboard."""

from base64 import b64decode
from hashlib import sha256
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import re
import shutil

from .schema import ROOT


ICONS = ("favicon.svg", "favicon.ico", "favicon-16x16.png", "favicon-32x32.png",
         "apple-touch-icon.png", "icon-192.png", "icon-512.png", "manifest.json")


def icon_tags(prefix=""):
    return f"""<meta name="theme-color" content="#2251d1">
  <meta name="apple-mobile-web-app-title" content="JourneyBench">
  <link rel="icon" type="image/x-icon" href="{prefix}favicon.ico" sizes="16x16 32x32 48x48 64x64">
  <link rel="icon" type="image/png" sizes="16x16" href="{prefix}favicon-16x16.png">
  <link rel="icon" type="image/png" sizes="32x32" href="{prefix}favicon-32x32.png">
  <link rel="icon" type="image/svg+xml" sizes="any" href="{prefix}favicon.svg">
  <link rel="apple-touch-icon" sizes="180x180" href="{prefix}apple-touch-icon.png">
  <link rel="manifest" href="{prefix}manifest.json">"""


def save_file(dst, content):
    """Readers keep seeing the previous complete page during a local refresh."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=dst.parent, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        if isinstance(content, Path):
            shutil.copyfile(content, path)
        elif isinstance(content, str):
            path.write_text(content, encoding="utf-8")
        else:
            path.write_bytes(content)
        path.replace(dst)
    finally:
        path.unlink(missing_ok=True)


def publish_icons(out):
    for name in ICONS:
        save_file(out / name, ROOT / "icons" / name)


# Serve only the curated reports. Never put a link to the project directory in the web root.
JOURNEY_FILES = (
    'index.html', 'summary.json', 'journeys.csv', 'steps.csv', 'issues.csv',
    'criteria.csv', 'usage.csv', 'public-checks.csv', 'walkthrough.md',
    'comparison.csv', 'viewports.csv', 'recovery.csv', 'baseline.json', 'rechecks.json', 'findings.md',
)
PAIRED_FILES = (
    'index.html', 'PROTOCOL.md', 'checks/budget-transfer.csv', 'checks/probes.json',
    'checks/risk-by-stop.csv', 'checks/tests.txt', 'checks/verification.txt',
    'checks/synthetic-tenant/comparison.json', 'reproduction/full.json',
    'review/trials/A/index.html', 'trials/InfronReplay.html',
)
REPLAY_FILES = ('index.html', 'counterexamples.csv', 'interactions.csv', 'recordings.csv',
                'runs.csv', 'scenarios.csv', 'study.csv', 'ui-events.csv')
REVIEW_FILES = {
    'public': ('assessment-live-20261218', 'Infron-live-review.pdf', '公开站点评测复核'),
    'pairs': ('assessment-v0.4-20261218', 'Infron-v04-review.pdf', '配对实验复核'),
    'baseline': ('assessment-20261218', 'Infron-review.pdf', '早期模拟基准复核'),
}


def available(folder, rel):
    p = folder / rel
    return (p.is_file() and not p.is_symlink() and p.resolve() == p.absolute())


def unpack_screens(doc, dest):
    """Serve each verified screenshot once, even when shared by multiple releases."""
    marker = b'<script type="application/json" id="bank">'
    if marker not in doc:
        return doc
    start = doc.index(marker) + len(marker)
    stop = doc.index(b'</script>', start)
    bank = json.loads(doc[start:stop])
    if dest.is_symlink():
        raise ValueError('Unexpected screenshot directory link')
    for key, url in bank.items():
        prefix = 'data:image/jpeg;base64,'
        if not url.startswith(prefix):
            raise ValueError('Unexpected image format in report')
        data = b64decode(url[len(prefix):], validate=True)
        if sha256(data).hexdigest() != key:
            raise ValueError('Screenshot does not match published digest')
        filename = key + '.jpg'
        if not available(dest, filename) or (dest / filename).read_bytes() != data:
            save_file(dest / filename, data)
        bank[key] = '../screens/' + filename
    return doc[:start] + json.dumps(bank, separators=(',', ':')).encode() + doc[stop:]


def with_navigation(src, name, label, root):
    """Only the served copy receives a link back. Signed and offline editions stay intact."""
    prefix = '../' * len(Path(name).parent.parts)
    doc = src.read_bytes()
    if name in ('v0.6/index.html', 'v0.7/index.html'):
        doc = unpack_screens(doc, root / 'screens')
    if name == 'v0.6/index.html':
        # Both versions share an origin on localhost. Isolate legacy writes from current reviewer notes.
        doc = doc.replace(b'infron.journey.lab.notes.v1', b'infron.journey.lab.notes.v1.archive06')
    if name == 'v0.4/index.html':
        # These two links in the original offline edition download databases, not report pages.
        doc = re.sub(rb'<a href="(?:trials|controls)\.sqlite">[^<]+</a>', b'', doc)
    if name == 'v0.4/review/trials/A/index.html':
        # The original mini-review uses implicit head and body tags.
        doc = doc.replace(b'<meta charset=', b'<head><meta charset=', 1)
        doc = doc.replace(b'</style>', b'</style></head><body>', 1)
        doc = doc.replace(b'</html>', b'</body></html>', 1)
    if b'<body>' not in doc or b'</head>' not in doc:
        return doc
    top = f"""<div class="archive-top" role="navigation" aria-label="报告导航">
    <a href="{prefix}index.html">← 全部评测</a><span>{escape(label)}</span>
    <a href="{prefix}../index.html">评测首页</a></div>"""
    extra = """<style>
    .archive-top{display:flex;align-items:center;justify-content:center;gap:18px;padding:8px 10px;
    color:#435573;background:#edf3ff;border-bottom:1px solid #d5e2fa;font:13px/1.5 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}
    .archive-top a{color:#1c47b8;text-decoration:none;font-weight:600;white-space:nowrap}
    .archive-top a:hover{text-decoration:underline}.archive-top span{text-align:center}
    @media(max-width:550px){.archive-top{justify-content:space-between;gap:8px;font-size:12px}.archive-top span{display:none}}
    </style>"""
    head, body = doc.split(b'</head>', 1)
    if name in ('v0.6/index.html', 'v0.7/index.html'):
        head = re.sub(rb'<link rel="icon" href="data:[^"]+">', b'', head)
        head = head.replace(b"default-src 'none';", b"default-src 'none'; manifest-src 'self';", 1)
    extra += icon_tags(prefix + '../')
    return head + extra.encode() + b'</head>' + body.replace(b'<body>', b'<body>' + top.encode(), 1)


def mirror(source, dest, folder, names, label):
    for rel in names:
        if not available(source, rel):
            continue
        src=source/rel
        name=f'{folder}/{rel}'
        dst=dest/name
        if dst.parent.resolve()!=dst.parent.absolute():
            raise ValueError('Invalid report output directory')
        # Rewrite wrappers on every build. Reuse unchanged media and data files.
        if src.suffix=='.html':
            save_file(dst, with_navigation(src, name, label, dest))
        elif not (available(dest,name) and dst.stat().st_size==src.stat().st_size
                  and dst.stat().st_mtime_ns >= src.stat().st_mtime_ns):
            save_file(dst,src)


def mirror_replay(source, dest, folder, label):
    media=source/'media'
    names=list(REPLAY_FILES)
    if media.is_dir() and not media.is_symlink():
        names.extend('media/'+p.name for p in media.iterdir()
                     if re.fullmatch(r'[0-9a-f]{16}\.(?:mp4|jpg|json)', p.name))
    mirror(source,dest,folder,names,label)


def collection_bar(out, batches):
    """Attach local reports only to the project's designated interactive report directory."""
    out=out.resolve()
    if out.parts[-3:]!=('work','live_infron','report'):
        return ''
    workspace=out.parents[2]
    export=workspace/'export'
    if not available(export,'v0.7/index.html') or not available(export,'v0.7/summary.json'):
        return ''
    dest=out/'reports'
    if dest.is_symlink():
        raise ValueError('Unexpected reports link')
    catalog=[]
    summaries={}
    for version in ('v0.7','v0.6'):
        src=export/version
        if not available(src,'index.html') or not available(src,'summary.json'):
            continue
        stats=json.loads((src/'summary.json').read_text(encoding='utf-8'))['stats']
        summaries[version]=stats
        mirror(src,dest,version,JOURNEY_FILES,version+' · 角色旅程')
        if version=='v0.6':
            catalog.append((version,'首批角色走查',f"{stats['roles']} 个角色 · {stats['missions']} 条任务 · {stats['steps']} 个截图步骤",
                            '这组旅程也收录在 v0.7 中。',version+'/index.html','实站'))
    count=sum(len(b['runs']) for b in batches)
    catalog.append(('v0.5','公开站点实测',f'{len(batches)} 个批次 · {count} 场运行',
                      '切换批次，查看脚本与外部提交的原始输出、步骤与验证状态。','../index.html','实站'))
    attempt=export/'v0.5/attempt'
    if available(attempt,'index.html'):
        mirror(attempt,dest,'attempt',('index.html','runs.json','runs.csv','scenarios.csv','ux_findings.csv'),'v0.5 · 受阻记录')
        catalog.append(('v0.5','单次受阻记录','L10 · 浏览器启动受阻','本次未取得实站结果，独立保留受阻原因。','attempt/index.html','实站'))
    checks=export/'v0.5/checks'
    if available(checks,'checks.json'):
        mirror(checks,dest,'checks',('checks.json','probe-pairs.csv','paired-observations.json',
               'sim/policies.csv','sim/late-quote.csv','sim/summary.json'),'v0.5 · 对照检查')
    paired=export/'v0.4'
    if available(paired,'index.html'):
        mirror(paired,dest,'v0.4',PAIRED_FILES,'v0.4 · 模拟配对实验')
        for part in ('trials','controls'):
            mirror_replay(paired/part,dest,'v0.4/'+part,'v0.4 · 模拟配对实验')
        catalog.append(('v0.4','配对实验','试跑、策略对照与录像','对比同类目标在不同模拟条件下的选择。','v0.4/index.html','模拟'))
    replay=workspace/'results'
    if available(replay,'index.html'):
        mirror_replay(replay,dest,'replay','早期模拟评测')
        catalog.append(('12 月 17 日','早期模拟基准','固定题库与逐轮回放','查看早期模拟的录像、关键操作和各轮结果。','replay/index.html','模拟'))
    reviews=[]
    for key,(directory,filename,title) in REVIEW_FILES.items():
        src=export/directory/'output/pdf'
        if available(src,filename):
            save_file(dest/(key+'.pdf'),src/filename)
            reviews.append((title,key+'.pdf'))
    stats=summaries['v0.7']
    catalog_page = catalog_html(catalog,stats,reviews,dest)
    if available(workspace, 'studies/infron-video-v08/benchmark.json'):
        catalog_page = catalog_page.replace('class="entry" href="../index.html"', 'class="entry" href="../batches.html"')
        catalog_page = catalog_page.replace(' 实站批次</a>', ' 返回测试场景</a>')
        save_file(dest/'index.html',catalog_page)
        return f"""<nav class="collection-bar" aria-label="报告入口">
          <a class="collection-all" href="index.html">{symbol('left')}返回测试场景</a>
          <span class="collection-info">历史实站检查　{count} 场运行</span>
          <a class="collection-now" href="reports/index.html">全部报告 {symbol('right')}</a></nav>"""
    save_file(dest/'index.html',catalog_page)
    return f"""<nav class="collection-bar" aria-label="报告入口">
      <a class="collection-all" href="reports/index.html">{symbol('grid')}全部评测</a>
      <span class="collection-info">v0.7 角色旅程　{stats['roles']} 个角色 · {stats['missions']} 条任务 · {stats['issues']} 项问题</span>
      <a class="collection-now" href="reports/v0.7/index.html">打开新版实验室 {symbol('right')}</a>
    </nav>"""


SYMBOLS = {
    'grid': 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
    'right': 'M4 12h16m-6-6 6 6-6 6',
    'left': 'M20 12H4m6-6-6 6 6 6',
    'file': 'M6 3h8l5 5v13H5V3z M14 3v6h5 M8 13h8 M8 17h6',
    'walk': 'M4 4h5v5H4z M15 15h5v5h-5z M15 4h5v5h-5z M9 6.5h6 M17.5 9v6',
    'play': 'M4 4h16v16H4z M10 8l6 4-6 4z',
    'download': 'M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5',
    'analytics': 'M4 19V9 M10 19V4 M16 19v-7 M22 19H2',
    'compare': 'M4 8h16l-4-4 M20 16H4l4 4',
    'findings': 'M12 3 2 21h20L12 3z M12 9v5 M12 17v.2',
}


def symbol(name):
    return (f'<svg class="ui-icon" aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">'
            f'<path d="{SYMBOLS[name]}"/></svg>')


def catalog_html(catalog, stats, reviews, dest):
    def link(label, url, mark='right'):
        attr = ' download' if mark == 'download' else ''
        return f'<a href="{escape(url)}"{attr}>{escape(label)}{symbol(mark)}</a>'
    def panel(row):
        edition, title, details, desc, url, kind=row
        return f"""<a class="entry" href="{escape(url)}">
        <span class="kind {'' if kind=='实站' else 'sim'}">{kind}</span>
        <span class="version">{edition}</span>
        <div><h3>{title}</h3><b>{details}</b><p>{desc}</p></div>{symbol('right')}</a>"""
    archive=''.join(map(panel,catalog))
    links=[('旅程回放','journey'),('排障与绕路','overview/recovery'),('问题清单','issues'),
           ('调用与费用','cost'),('公开复测','check'),('批次对比','compare')]
    shortcuts=''.join(link(k,'v0.7/index.html#'+path) for k,path in links)
    files=[
        ('角色旅程表','v0.7/journeys.csv'),('问题与验收','v0.7/issues.csv'),('排障案例','v0.7/recovery.csv'),
        ('复测对比','v0.7/comparison.csv'),('视口读数','v0.7/viewports.csv'),
        ('页面变体','checks/probe-pairs.csv'),('策略对照','checks/sim/policies.csv'),
        ('检查汇总','checks/checks.json'),('模拟录像清单','replay/recordings.csv'),
    ]
    tables=''.join(link(t,url,'download') for t,url in files if available(dest,url))
    reviews_html=''.join(link(t+' · PDF',url,'file') for t,url in reviews)
    style=(ROOT/'catalog.css').read_text(encoding='utf-8')
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="referrer" content="no-referrer">
  <title>全部评测 · Infron</title>
  {icon_tags('../')}
  <style>{style}</style>
</head>
<body>
  <header><div class="wrap"><a class="brand" href="../index.html"><img src="../favicon.svg" alt="" width="34" height="34">Infron <span>用户旅程评测</span></a>
    <a href="../index.html">{symbol('left')} 实站批次</a></div></header>
  <main class="wrap">
    <h1>全部评测</h1>
    <p>选择一份报告查看过程与证据。各版存在重复任务，实站走查、公开页面复测与模拟实验分别统计。</p>
    <section class="latest">
      <div class="lead"><div><span class="kind">实站</span><span class="version">v0.7 · 初测</span>
      <h2>角色旅程实验室</h2>
      <p>AI 模拟 {stats['roles']} 个角色，走查 {stats['missions']} 条任务，记录 {stats['steps']} 个截图步骤，整理出 {stats['issues']} 项体验问题。</p></div>
      <a class="open" href="v0.7/index.html">打开实验室 {symbol('right')}</a></div>
      <nav aria-label="快速查看">{shortcuts}</nav>
    </section>
    <div class="columns">
      <section><h2>其他评测与历史版本</h2>
        <div class="list">{archive}</div></section>
      <aside><h2>专项复核</h2><div class="list files">{reviews_html or '<p>暂无复核报告</p>'}</div>
        <h2>数据下载</h2><div class="list tables">{tables}</div></aside>
    </div>
  </main>
</body></html>
"""
