"""Project verified cases into one web, Excel and JSON publication."""
from io import BytesIO
from pathlib import Path
import json

from . import ROOT
from .acceptance import FAIL, PASS
from .protocol import require
from .supplement import check_film, NAME as INDEX
from .verified_runs import confirmed

NAME='Infron-results'
FOLDER=ROOT.parent/'studies/gateway-infron/acceptance'


def encode(obj):
    return json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n'


def workbook(rows):
    import xlsxwriter
    buf=BytesIO()
    with xlsxwriter.Workbook(buf,{'in_memory':True,'strings_to_formulas':False,'strings_to_urls':False}) as book:
        header=book.add_format({'bold':True,'font_color':'white','bg_color':'#183555','valign':'vcenter'})
        def cell(color):
            return book.add_format({'font_color':color,'text_wrap':True,'valign':'vcenter'})
        text,ok,error=map(cell,('#273853','#057356','#B13620'))
        for detail in (False,True):
            ws=book.add_worksheet('逐条验收' if detail else '测试记录')
            labels=['编号','结论','验收条件','实际观察','证据'] if detail else [
                '编号','结论','测试问题','实测结果','建议','核对时间','录像','报告定位']
            widths=[12,12,48,65,34] if detail else [12,12,42,46,52,33,48,28]
            ws.freeze_panes(1,2)
            ws.hide_gridlines(2)
            ws.write_row(0,0,labels,header)
            ws.set_row(0,30)
            for i,width in enumerate(widths):
                ws.set_column(i,i,width)
            n=0
            for k,row in rows.items():
                values=[[k,PASS if c['met'] else FAIL,c['expected'],c['actual'],c['proof']]
                        for c in row['assertions']] if detail else [[k,row['status'],row['question'],
                            row['scope'],row['next'],row['reviewedAt'],row['recording']['movie'],row['link']]]
                for line in values:
                    n+=1
                    ws.set_row(n,80)
                    ws.write_row(n,0,line,text)
                    ws.write(n,1,line[1],error if line[1]==FAIL else ok)
            ws.autofilter(0,0,n,len(labels)-1)
    return buf.getvalue()


def publish(data,assets):
    from .build import safe
    from .faq_run import NAME as prior
    if 'faqRun' not in data:
        return
    raw, coverage = data['faqRun'], data['coverageRun']
    facts = safe(json.loads((FOLDER/'observations.json').read_text()))
    facts['team'] = safe(json.loads((FOLDER/'team_checks.json').read_text()))
    facts['films'].update(facts['team']['films'])
    for key, film in facts['films'].items():
        assets.update(check_film(key,film,FOLDER))
    facts['films']['TEAM01'] = dict(raw['rows']['G27']['recording'],title='测试团队的预算与充值预览')
    final = confirmed(data,facts)
    from .policy_tests import replay_plans
    from .retest_service import AUTOMATED
    data['automated']=list(AUTOMATED)
    data['policyTests']=safe(replay_plans(data['faq']['items']))
    require(not set(final).intersection(data['policyTests']), '本地回放不能重复记为线上实测')
    assets['policy-tests.json']=encode(data['policyTests'])
    # A document lookup is a chapter in the reference material, never a test outcome.
    index = coverage['rows']
    media = {}
    for key, entry in index.items():
        if key in final:
            media[key]=dict(entry,status=final[key]['status'],reviewedAt=final[key]['reviewedAt'])
        elif entry['kind']=='document':
            media[key]={k:v for k,v in entry.items() if k!='status'}
        elif entry['kind']=='audit':
            media[key]=dict(entry,status=FAIL) if entry['status']=='确认不一致' else entry
    coverage['rows']=media
    if 'audit' in coverage:
        from .doc_review import NAME as AUDIT
        audit=coverage['audit']
        audit['findings']=[f for f in audit['findings'] if f['status'] in ('error','stale','match')]
        audit['stats']['results'].pop('review',None)
        audit['stats'].pop('pendingModels',None)
        assets[AUDIT]=encode(audit)
    coverage['films']={k:f for k,f in coverage['films'].items()
                       if k in final or k.startswith('DOC') or k in ('C01','C02','C03','LOG01','LIVE01')}
    coverage['films'].update(facts['films'])
    coverage['related']={k:v for k,v in coverage['related'].items() if v['task'] in final and not final[v['task']]['films']}
    coverage['catalog']=facts['directory']
    coverage['logChecks']=facts['logs']
    for k,check in facts['receipts'].items():
        coverage['receipts'][k].update(check)
    used={n for row in final.values() for n in row['calls']}
    logs=raw['dashboardRetry']['logs']
    session=facts['team']
    assignments={name:[k for k,row in final.items() if name in
                      (row.get('observations') or {}).get('transactions',{})] for name in session['calls']}
    require(all(assignments.values()),'存在没有关联用例的团队账单')
    ledger=dict(activity=session['activity'], cases=assignments, calls=session['calls'])
    data['faqRun']=safe(dict(product=raw['product'],rows=final,ledger=ledger,
        total=len(data['faq']['items']),events={k:e for k,e in raw['events'].items() if k in used},
        prices={k:v for k,v in raw['prices'].items() if k in used},dashboardRetry=dict(
            logs={k:v for k,v in logs.items() if k in used}),
        films=facts['films'],logChecks=facts['logs'],samples=coverage['live']['rows'],
        receipts=facts['receipts']))
    # Keep execution plans independent of the public record list.
    data['retestCalls']={k:r['calls'] for k,r in raw['rows'].items()}
    for ext in ('.xlsx','.json'):
        assets.pop(prior+ext,None)
    try:
        assets[NAME+'.xlsx']=workbook(final)
    except ModuleNotFoundError as error:
        if error.name != 'xlsxwriter':
            raise
    data['resultsWorkbook']=NAME+'.xlsx' in assets
    assets[NAME+'.json']=encode(data['faqRun'])
    assets[INDEX]=encode(coverage)
    records=[]
    for key,r in final.items():
        film = r['recording']
        require(film['movie'] in assets and film['record'] in assets and film['poster'] in assets,
                '记录缺少可播放的录像 '+key)
        records.append(dict(taskId=key,scene=r['group'],subject='Infron',task=r['question'],
            at=r['reviewedAt'],status=r['status'],verdict=r['status'],criteria=r['assertions'],
            note=r['scope'],suggestions=[r['next']],actions=film['clicks'],durationMs=film['durationMs'],
            media={k:film[k] for k in ('movie','record','sha256')},link=r['link'],
            method='完整验收',limits='、'.join(r['calls']+r['samples'])))
    assets['records.json']=encode(records)
    data['records_file']='records.json'
    prune(data,assets)
    from .scope import project_report
    project_report(data,assets)
    from . import blackbox
    blackbox.attach(data,assets)


def prune(data,assets):
    """Remove obsolete output only after checking every promoted record."""
    cases=data['faqRun']['rows']
    coverage=data['coverageRun']
    keep = {Path(f['movie']).parent for f in coverage['films'].values()}
    keep.update(Path(r['recording']['movie']).parent for r in cases.values())
    for name in list(assets):
        path=Path(name)
        if (name.startswith(('console/','regression/','Infron-Live.','Infron-120.','Infron-Regression-'))
            or name.startswith(('faq/','supplement/','explore/')) and path.parent not in keep):
            del assets[name]
    data.pop('regression',None)
    data['explorations']={k:dict(v,link=cases[k]['link']) for k,v in data['explorations'].items()
                          if k in cases and Path(v['movie']).parent in keep}
    assets.pop('explorations.json',None)
    data['runs']={}
    evidence=dict(controls={},byTask={},featureRows=[],extraChecks={})
    for k,row in cases.items():
        evidence['controls'][k]=dict(method='完整验收',scope=row['scope'])
        entries=[data['faqRun']['events'][n] for n in row['calls']]
        entries.extend(dict(id=n,http=s['http'],meteredUsd=s['charged'],**{'pass':s['log']['exact']})
                       for n,s in (row.get('observations') or {}).get('transactions',{}).items())
        entries.extend(dict(id=n,http=s['http'],meteredUsd=s['charged'],**{'pass':s['passed']})
                       for n in row['samples'] for s in coverage['live']['rows'] if s['id']==n)
        if entries:
            from decimal import Decimal
            evidence['byTask'][k]=dict(ids=[e['id'] for e in entries],httpOK=sum(e['http']==200 for e in entries),
                passed=sum(e['pass'] for e in entries),matched=len(entries),
                costUsd=str(sum(Decimal(e['meteredUsd']) for e in entries)),scope=row['scope'])
    data['qaEvidence']=evidence
    for row in coverage['rows'].values():
        require(row['movie'] in assets and row['record'] in assets,'录像索引已失效 '+row['id'])

