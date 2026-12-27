"""Participant-only files. Do not give the report or the scoring data to participants."""
from html import escape
from base64 import b64encode
from io import BytesIO
import json
from zipfile import ZipFile
from .protocol import task_card,practice_suite,require,content,digest,BRANDS,SECRETS
from . import ROOT

PACK='JourneyBench-participants-42.zip'


def materials(suite):
    return practice_suite(suite,json.loads((ROOT/'materials.json').read_text(encoding='utf-8')))


def moderator(exercise):
    """Private calibration examples. Deliberately separate from the participant packet."""
    guide=json.loads((ROOT/'moderator.json').read_text(encoding='utf-8'))
    require(guide['revision']==exercise['revision'] and guide['suite_sha256']==digest(content(exercise).encode()),
            '演练材料有变化，须复核主持人说明')
    require(set(guide['notes'])==set(exercise['practice']['use']) and len(guide['fields'])==3
            and all(len(row)==3 and all(isinstance(s,str) and s.strip() for s in row)
                    for row in guide['notes'].values()),'主持人说明未覆盖演练材料')
    require(not BRANDS.search(content(guide)) and not SECRETS.search(content(guide)),'说明中有品牌或敏感内容')
    return guide


def page(card):
    t=card['task']
    role=card['role']
    d=card['device']
    brief=card.get('brief')
    visit=card.get('exploration')
    budget=card.get('budget')
    if visit and budget:
        budget=budget.removeprefix(visit['timing']+' ')
        if brief and budget==brief['control']:
            budget=None
    fields=[('当前情境',card['phase']),('从这里开始',card['start']),
            ('使用设备',f"{d['name']} · {d['width']} × {d['height']} · {d['input']}"),
            ('可以使用',card['access']),('工作习惯',role['style']),('操作边界',role['boundary']),
            ('任务输入',card['fixture'])]
    for name,value in [('前一项任务',t.get('prior')),('选择范围',card.get('selection')),
                       ('可用路径',card.get('route')),('操作预算',budget)]:
        if value:fields.append((name,value))
    desc=''.join(f'<dt>{escape(k)}</dt><dd>{escape(v)}</dd>' for k,v in fields)
    appendix=''
    question=''
    if visit:
        question=(f"<article><b>你现在要解决的问题</b><p>{escape(visit['question'])}</p>"
                  f"<p>{escape(visit['situation'])}</p></article>"
                  f"<p>{escape(visit['timing'])} {escape(visit['method'])}</p>"
                  f"<p><b>找到第一个答案后</b>　{escape(visit['followup'])}</p>")
    if brief:
        appendix=(f"<h2>交付与复核</h2><p>{escape(brief['deliverable'])}</p>"
                  f"<p>{escape(brief['control'])}</p>"
                  "<p>标注对象、时间、环境和脱敏证据编号。把实测、回放和未核实的内容分开。</p>")
    if 'materials' in card:
        appendix+=f"<h2>练习材料</h2><p>{escape(card['notice'])}</p>"
        for b in card['materials']:
            heads=''.join('<th scope="col">'+escape(v)+'</th>' for v in b['columns'])
            rows=''.join('<tr>'+''.join('<td>'+escape(v)+'</td>' for v in row)+'</tr>' for row in b['rows'])
            appendix+=(f"<section><h3>{escape(b['name'])}</h3><div class='scroll' tabindex='0'>"
                       f"<table><thead><tr>{heads}</tr></thead><tbody>{rows}</tbody></table></div>"
                       f"<p>{escape(b.get('note',''))}</p></section>")
    css=(ROOT/'participant.css').read_text(encoding='utf-8')
    icon=b64encode((ROOT/'icons'/'favicon.svg').read_bytes()).decode('ascii')
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<link rel="icon" href="data:image/svg+xml;base64,{icon}">
<title>JourneyBench</title><style>{css}</style></head>
<body><main>
<header>JourneyBench　/　{'自由探索' if card['exposure']=='unassisted' else '指定路径复查'} <span>{escape(t['id'])}</span></header>
<p class="scene">{escape(card['scenario_name'])}　/　{escape(role['job'])}</p>
<h1>{escape(t['title'])}</h1>
<p>{escape(brief['context'] if brief else card['scenario'])} {escape(role['context'])}</p>
{question}
<article><b>你要完成的工作</b><p>{escape(t['goal'])}</p></article>
<dl>{desc}</dl>
{appendix}
<aside><strong>遇到限制时</strong><p>{escape(card['stop'])}</p></aside>
<footer>任务包 {escape(card['revision'])}　·　请使用主持人分配的入口。只在获准的环境中操作。</footer>
</main></body></html>"""


def packet(suite):
    from ux_bench.release import _manifest,_write
    buf=BytesIO()
    prefix='JourneyBench-participants/'
    hashes={}
    with ZipFile(buf,'w') as z:
        for t in suite['tasks']:
            c=task_card(suite,t['id'])
            _write(z,prefix+t['id']+'.html',page(c).encode('utf8'),hashes)
            _write(z,prefix+t['id']+'.json',(json.dumps(c,ensure_ascii=False,indent=2)+'\n').encode(),hashes)
        _manifest(z,prefix,hashes)
    return buf.getvalue()
