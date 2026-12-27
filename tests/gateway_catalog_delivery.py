"""Validate the final report, workbook, media and downloadable data as one publication."""
import json
from decimal import Decimal
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from tests.gateway_delivery import RELEASE, checked_zip, load
from tests.gateway_published import check_text
from gateway_bench import REPORT
from gateway_bench.build import safe
from gateway_bench.catalog import CATALOG_PACK
from gateway_bench.catalog_book import NAME
from gateway_bench.protocol import digest
from gateway_bench.release import CATALOG_SITE
from gateway_bench.acceptance import validate
from gateway_bench.results import NAME as RESULTS


def check_question_evidence(gw, data):
    from openpyxl import load_workbook
    run=load(gw/(RESULTS+'.json'))
    assert data['faqRun']==run and run['total']==len(data['faq']['items'])
    entries=run['rows']
    assert entries and entries.keys()<=data['faq']['items'].keys()
    for k,r in entries.items():
        assert validate(r,data['faq']['items'][k]) is r
        assert all(n in run['films'] for n in r['films'])
        assert all(n in run['events'] for n in r['calls'])
        assert r['status'] in ('没问题','有问题')
    for k,event in run['events'].items():
        log=run['receipts'][k]
        assert log['matched'] and log['ref']==event['ref'] and Decimal(log['billed'])==Decimal(event['meteredUsd'])
    book=load_workbook(gw/(RESULTS+'.xlsx'),read_only=True,data_only=True)
    try:
        assert book.sheetnames==['测试记录','逐条验收']
        assert list(book['测试记录'].values)[1:]==[(k,r['status'],r['question'],r['scope'],r['next'],
               r['reviewedAt'],r['recording']['movie'],r['link']) for k,r in entries.items()]
        assert list(book['逐条验收'].values)[1:]==[(k,'没问题' if c['met'] else '有问题',c['expected'],
               c['actual'],c['proof']) for k,r in entries.items() for c in r['assertions']]
    finally:
        book.close()


def main(source=RELEASE):
    from openpyxl import load_workbook
    source=Path(source)
    names={'Infron-review.json','Infron-review.xlsx',CATALOG_PACK,NAME,'records.json','catalog.json','questions.json','infron-guides.json','Infron-results.json','Infron-results.xlsx','Infron-coverage.json','Infron-doc-audit.json',CATALOG_SITE}
    # The local records page can publish its own regression report beside the offline bundle.
    standalone={'Infron-regression.json','Infron-regression.xlsx'}
    files={p.name for p in source.glob('*') if not p.name.startswith('.')}
    expected=names
    if files & standalone:
        report=REPORT/'full-regression'
        assert (report/'index.html').is_file()
        for name in standalone:
            assert (report/name).read_bytes()==(source/name).read_bytes()
        expected=names|standalone
    assert files==expected|{n+'.sha256' for n in expected}
    for name in expected:
        assert (source/(name+'.sha256')).read_text().strip()==digest((source/name).read_bytes())+'  '+name
    with TemporaryDirectory() as tmp:
        directory=Path(tmp)
        root=checked_zip(source/CATALOG_SITE,directory)
        participants=checked_zip(source/CATALOG_PACK,directory)
        for path in directory.rglob('*'):
            if path.is_file():
                check_text(path)
        gw=root/'gw'
        assert not (root/'full-regression').exists()
        assert not any((gw/name).exists() for name in standalone)
        for name in names-{CATALOG_SITE}:
            assert (gw/name).read_bytes()==(source/name).read_bytes()
        body=(root/'index.html').read_text()
        data=safe(json.loads(re.search(r'<script type="application/json" id="bench-data">(.+)</script>',body)[1]))
        check_question_evidence(gw,data)
        rows=safe(load(gw/'records.json'))
        catalog=safe(load(gw/'catalog.json'))
        tasks={t['id']:t for t in catalog['tasks']}
        assert len(tasks)==110 and len(catalog['scenes'])==27
        assert not set(data)&{'experimentMedia','retests','trials','requests','scores','connections','progress'}
        assert {p.stem for p in (gw/'cards').glob('*.html')}==tasks.keys()
        assert load(gw/'missions.json')==data['missions'] and data['missions'].keys()==tasks.keys()
        for tid,t in tasks.items():
            html=(participants/(tid+'.html')).read_text()
            card=load(participants/(tid+'.json'))
            assert t['journey']==data['journeys'][tid]
            assert card['exploration']==data['missions'][tid] and card['exploration']['question'] in html
            assert '最多 8 次' not in html and '至少访问 20 个不同页面' in html
            assert card['brief']['deliverable']==t['journey']['steps'][-1]['action']
            assert card['brief']['context'] in html and t['journey']['steps'][5]['action'] not in html
            assert (gw/'cards'/(tid+'.json')).read_bytes()==(participants/(tid+'.json')).read_bytes()
            assert card['task']['id']==tid and not set(card['task'])&{'criteria','bar','alternative','search'}
            assert not any(text in html for text in t['criteria'])
            assert (gw/'cards'/(tid+'.html')).read_text()==html
        assert [r['taskId'] for r in rows]==list(data['faqRun']['rows'])
        assert len(rows)==len({r['link'] for r in rows})>0
        visits=data['explorations']
        movies={p.relative_to(gw).as_posix() for p in gw.rglob('*.mp4')}
        question_movies=[v['recording'] for v in data['faqRun']['rows'].values()]
        coverage=load(gw/'Infron-coverage.json')
        assert data['coverageRun']==coverage
        assert {k for k,v in coverage['rows'].items() if v['area']=='faq'}==data['faqRun']['rows'].keys()
        audit=load(gw/'Infron-doc-audit.json')
        assert coverage['audit']==audit
        assert len(coverage['rows'])==len(data['faqRun']['rows'])+len(data['guides']['cases'])+len(audit['cases'])
        assert {r['id'] for r in audit['cases']}=={'C01','C02','C03'}
        assert len(audit['pages'])==len(data['guides']['docs'])
        assert all(row['movie'] in movies and (gw/row['record']).is_file() for row in coverage['rows'].values())
        question_movies.extend(coverage['films'].values())
        assert movies=={data['blackbox']['film']['movie']}|{r['media']['movie'] for r in rows}|{v['movie'] for v in visits.values()}|{v['movie'] for v in question_movies}
        for film in question_movies:
            assert digest((gw/film['movie']).read_bytes())==film['sha256']
            assert digest((gw/film['record']).read_bytes())==film.get('recordSha256',film.get('record_sha256'))
            assert load(gw/film['record'])['steps']==film['steps']
            assert (gw/film['poster']).is_file()
            for step in film['steps']:
                assert digest((gw/film['movie']).with_name(step['frame']+'.jpg').read_bytes())==step['frame']
        for k,visit in visits.items():
            from gateway_bench.exploration import validate_visit
            assert validate_visit(load(gw/visit['record']),data['missions'][k])==visit['metrics']
            assert digest((gw/visit['record']).read_bytes())==visit['record_sha256']
            assert digest((gw/visit['movie']).read_bytes())==visit['sha256']
        for r in rows:
            m=r['media']
            item=data['faqRun']['rows'][r['taskId']]
            assert r['verdict']==r['status']==item['status']
            assert r['suggestions']==[item['next']] and r['criteria']==item['assertions']
            assert r['link']==item['link'] and r['link']=='#task/'+r['taskId']+'/check'
            assert m['sha256']==item['recording']['sha256']==digest((gw/m['movie']).read_bytes())
        book=load_workbook(gw/NAME,read_only=True)
        try:
            assert book.sheetnames==['用户问题','测试场景','任务条件','角色探索','测试记录','实时语音 ZDR','ZDR 参数对照',
                                     'Dashboard 用例','产品与 API 用例','网关报错 用例','文档索引','录像与步骤','本轮实调','历史日志复核',
                                     '文档一致性','文档核对结果','文档逐页证据','文档图片','目录字段','条款与数据保护依据','模型需求','模型目录核对']
            assert book['文档一致性'].max_row==len(audit['cases'])+1
            assert book['文档核对结果'].max_row==len(audit['findings'])+1
            assert book['文档逐页证据'].max_row==len(audit['pages'])+1
            assert book['文档图片'].max_row==audit['stats']['images']+1
            assert book['目录字段'].max_row==len(audit['schema']['fields'])+1
            assert book['录像与步骤'].max_row==len(coverage['rows'])+1
            assert book['本轮实调'].max_row==len(coverage['live']['rows'])+1
            assert book['历史日志复核'].max_row==len(coverage['receipts'])+1
            guides=safe(load(gw/'infron-guides.json'))
            assert guides==data['guides']
            from gateway_bench.guide_audit import TABS, DOC_ROOT, LABELS, ERROR_LABELS
            groups={g['id']:g for g in guides['groups']}
            for area,title in TABS.items():
                statuses=ERROR_LABELS if area=='errors' else LABELS
                cases=[c for c in guides['cases'] if groups[c['group']]['area']==area]
                entries=book[title+' 用例'].iter_rows(min_row=2,values_only=True)
                for row,c in zip(entries,cases,strict=True):
                    assert row[:6]==(c['id'],groups[c['group']]['name'],c['question'],statuses[c['status']],c['note'],c['query'])
                    assert row[7].splitlines()==[DOC_ROOT+guides['docs'][i]['path'] for i in c['refs']]
                    assert row[12:14]==(c['action'],c['expect'])
            assert book['文档索引'].max_row==len(guides['docs'])+1
            extra=safe(load(gw/'realtime-zdr.json'))
            assert extra==data['supplemental']
            faq=safe(load(gw/'questions.json'))
            assert faq==data['faq'] and len(faq['items'])==153
            from gateway_bench.model_plans import matrix
            assert list(book['模型需求'].values)[1:]==[tuple(r) for r in matrix(faq)]
            assert book['模型目录核对'].max_row==1+len(faq['market']['models'])
            assert list(book['条款与数据保护依据'].values)[1:]==[
                (k,r['question'],label,url) for k,r in faq['items'].items()
                for label,url in r.get('references',{}).values()]
            labels={g['id']:g['name'] for g in faq['groups']}
            values=book['用户问题'].iter_rows(min_row=2,values_only=True)
            for (key,q),row in zip(faq['items'].items(),values,strict=True):
                status=data['blackbox']['rows'].get(key,coverage['rows'].get(key,{})).get('status')
                assert row[:6]==(key,q['question'],labels[q['group']],q['role'],q['situation'],status)
                assert row[6:13]==tuple('\n'.join(s['actions']) for s in q['steps'])
                assert row[18]==('\n'.join(name+' · '+url for name,url in q.get('candidates',{}).items()) or None)
                assert row[16:18]==(faq['industries'].get(q.get('industry'),{}).get('name'),q.get('models'))
                assert row[13:16]==('\n'.join(q['criteria']),q['boundary'],q['link'])
            assert [row[0] for row in list(book['实时语音 ZDR'].values)[1:]]==[c['id'] for c in extra['cases']]
            assert [row[0] for row in list(book['ZDR 参数对照'].values)[1:]]==[r['id'] for r in extra['matrix']]
            assert all(sheet.max_row==111 for sheet in book.worksheets[1:4])
            for row in list(book['角色探索'].values)[1:]:
                assert row[3]==data['missions'][row[0]]['question']
                assert row[13]==visits.get(row[0],{}).get('link')
            for row in list(book['任务条件'].values)[1:]:
                plan=tasks[row[0]]['journey']
                assert list(row[9:16])==[s['action'] for s in plan['steps']]
            for row in list(book['测试场景'].values)[1:]:
                facts=data['qaEvidence']['byTask'].get(row[0])
                if facts:
                    assert row[10:15]==(len(facts['ids']),facts['httpOK'],facts['passed'],facts['matched'],float(facts['costUsd']))
                else:
                    assert all(value is None for value in row[10:15])
            table=list(book['测试记录'].values)[1:]
            assert [(row[0],row[1],row[7],row[-1]) for row in table]==[
                (r['taskId'],r['subject'],'\n'.join(r['suggestions']),r['link']) for r in rows]
        finally:
            book.close()
        print({'tasks':len(tasks),'records':len(rows),'films':len(movies),'workbook':NAME})


if __name__=='__main__':main()
