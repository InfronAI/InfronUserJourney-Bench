"""Read-only checks on the Infron Markdown export and an observed model list.

The input is untrusted documentation. Never evaluate example code or follow
example endpoints. Only publish positions, explicitly selected fields and counts.
"""
import ast
import hashlib
import json
import re
import shlex

from .protocol import require

FENCE = re.compile(r'^```(\w+)[^\n]*\n(.*?)^```[ \t]*$', re.M | re.S)
MODEL = re.compile(r'''(?<![\w-])["']?model["']?\s*[:=]\s*["']([\w:./-]+)["']''')


def curl_payloads(block):
    # Quoted shell arguments only. No subprocess, expansion or reading @files.
    args = shlex.split(block.replace('\\\n', ''))
    for flag, raw in zip(args, args[1:]):
        if flag in ('-d','--data','--data-raw','--data-binary') and raw.strip().startswith('{'):
            yield raw


def scan_page(doc, md, known, models):
    require('# '+doc['title']+'\n' in md, '文档标题变更 '+doc['path'])
    result = dict(id=doc['id'], path=doc['path'], title=doc['title'],
                  sourceSha256=hashlib.sha256(md.encode()).hexdigest(),
                  images=[], broken=[], targets=[], dashboard=[], code=[], models=[], specs=[])
    specs = {}
    for n,line in enumerate(md.splitlines(),1):
        if 'broken://' in line:
            result['broken'].extend([n]*line.count('broken://'))
        for target in re.findall(r'https://infronai\.gitbook\.io/docs/([a-zA-Z0-9./-]+?)\.md',line):
            if target!=doc['path']:
                result['targets'].append(dict(line=n, target=target, indexed=target in known))
        for target in re.findall(r'https://infron\.ai(/dashboard/[A-Za-z-]+)',line):
            result['dashboard'].append(dict(line=n, target=target))
        if line.startswith('{"openapi"'):
            continue
        for m in MODEL.finditer(line):
            v=m[1]
            if '/' in v and len(v)<88:
                result['models'].append(dict(line=n, value=v, listed=v in models))
    for b in FENCE.finditer(md):
        lang,body=b.groups()
        start=md.count('\n',0,b.start())+1
        obs=dict(line=start,lang=lang,check='inventory')
        if lang=='python':
            try:
                ast.parse(body)
                obs['check']='syntax'
            except SyntaxError as e:
                obs.update(check='syntax-error', errorLine=start+e.lineno)
        elif lang=='json':
            try:
                d=json.loads(body)
                obs['check']='json'
                if isinstance(d,dict) and d.get('openapi'):
                    for path,methods in d['paths'].items():
                        for verb,obj in methods.items():
                            if verb not in ('get','post','put','delete','patch'):continue
                            name=verb.upper()+' '+path
                            specs[name]=obj
                            result['specs'].append(name)
            except json.JSONDecodeError as e:
                # Fragments, response streams and deliberately malformed examples
                # are common here. A parse failure alone is not a defect.
                obs.update(check='fragment', errorLine=start+e.lineno)
        elif lang in ('sh','bash','shellscript') and 'curl ' in body:
            obs.update(check='curl',payloads=[])
            try:
                for raw in curl_payloads(body):
                    try:
                        data=json.loads(raw)
                        obs['payloads'].append(dict(parsed=True,chat='/chat/completions' in body,
                                                    model='model' in data,models='models' in data))
                    except json.JSONDecodeError:
                        obs['payloads'].append(dict(parsed=False))
            except ValueError:
                obs['check']='shell-fragment'
        result['code'].append(obs)
    return result,specs


def compare_schema(specs, items):
    chat=specs['POST /v1/chat/completions']['requestBody']['content']['application/json']['schema']
    model=specs['GET /v1/models']['responses']['200']['content']['application/json']['schema']
    row=model['properties']['data']['items']
    fields=row['properties']
    pfields=fields['providers']['items']['properties']
    providers=[p for r in items.values() for p in r['providers']]
    report=[]
    # Limit comparisons to fields retained verbatim by the catalog capture.
    for name in ('context_length','max_input_tokens','max_output_tokens','min_completion_price',
                 'min_prompt_price','input_modalities','output_modalities','supported_endpoint_types'):
        data=[r[name] for r in items.values() if name in r]
        fractions=[v for v in data if isinstance(v,float) and not v.is_integer()]
        report.append(dict(name=name,type=fields.get(name,{}).get('type'),
                           required=name in row.get('required',[]), missing=len(items)-len(data),
                           nulls=data.count(None), fractional=len(fractions)))
    return dict(models=len(items), providers=len(providers), fields=report,
                providerFields=[dict(name=k,documented=k in pfields,
                                     seen=sum(k in p for p in providers))
                                for k in ('is_zdr','data_collection_policy','cache_read_price','cache_write_price')],
                chatNeeds=chat.get('required',[]),chatPlural='models' in chat['properties'])


def scan(docs, texts, models):
    known={e['path'] for e in docs}
    specs={}
    rows=[]
    for doc,md in zip(docs,texts,strict=True):
        page,found=scan_page(doc,md,known,models['items'])
        rows.append(page)
        # Use the main endpoint description before its scenario-specific variants.
        for name,op in found.items():
            specs.setdefault(name,op)
    return dict(pages=rows, schema=compare_schema(specs,models['items']), observedAt=models['at'])



def compare_export(review, directory):
    """Recheck the local Markdown export without executing or fetching examples."""
    from pathlib import Path
    result=dict(missing=[], changed=[], broken=[], syntaxErrors=[], checkReferences=[], chatField=[])
    docs=review['pages']
    known={p['path'] for p in docs}
    for doc in docs:
        i=doc['id']
        f=Path(directory)/f'{i}.md'
        if not f.is_file():
            result['missing'].append(i)
            continue
        md=f.read_text()
        if hashlib.sha256(md.encode()).hexdigest()!=doc['sourceSha256']:
            result['changed'].append(i)
        if '# '+doc['title']+'\n' not in md:
            result['checkReferences'].append([i,'title'])
            continue
        checks,_=scan_page(doc,md,known,{})
        result['broken'].extend([i,line] for line in checks['broken'])
        result['checkReferences'].extend([i,r['line']] for r in checks['targets'] if not r['indexed'])
        result['syntaxErrors'].extend([i,b['errorLine']] for b in checks['code'] if b['check']=='syntax-error')
        result['chatField'].extend([i,b['line']] for b in checks['code']
            if any(x.get('chat') and x['models'] and not x['model'] for x in b.get('payloads',[])))
    return result


if __name__=='__main__':
    import argparse
    from pathlib import Path
    parser=argparse.ArgumentParser(description='核对按页面 id 编号的本地 Markdown。输出只含页面编号和行号。')
    parser.add_argument('directory',type=Path)
    parser.add_argument('--index',type=Path,default=Path(__file__).resolve().parents[1]/'export/Infron-doc-audit.json')
    args=parser.parse_args()
    print(json.dumps(compare_export(json.loads(args.index.read_text()),args.directory),ensure_ascii=False,indent=None))
