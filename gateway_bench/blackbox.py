"""Publish completed external evidence reviews independently of recorded live tests."""
from collections import Counter
from decimal import Decimal
from io import BytesIO
import json
import re
from . import ROOT
from .protocol import digest, require

BASE = ROOT.parent/'studies/gateway-infron'
DIRECTORY = BASE/'blackbox'
REVIEW = 'Infron-review'


def read(name):
    return json.loads((DIRECTORY/name).read_text())


def check_receipt(sample):
    data=sample['analytics']
    require(sample['apiScopeConfirmed'] and sample['requestCount']==1 and sample['http']==200
            and sample['answerMatched'] and sample['modelMatch'] and sample['managementBaseline']==0
            and data['http']==200 and data['validated'] and data['rows']==1 and sample['matched']
            and sample['tokens']==data['tokens'] and Decimal(sample['cost'])==Decimal(data['usd'])<=Decimal(sample['maxUsd'])
            and all(sample[k] for k in ('apiRevoked','managementRevoked','cleanupChecked')),
            '双密钥会话与实际对账不匹配')


def review(data):
    from .faq_run import FOLDER,NAME
    from .build import safe
    bank=data['faq']['items']
    audit,film,sample=read('checks.json'),read('steps.json'),read('key-check.json')
    check_receipt(sample)
    steps=film['steps']
    require(film['movie']=='blackbox/site-review.mp4' and film['clicks']>=20
            and 60000<=film['durationMs']<=180000 and len(steps)==42
            and len({s['url'] for s in steps})==film['pages']>=20
            and digest((BASE/film['movie']).read_bytes())==film['sha256'],'官网录像范围或摘要不匹配')
    for i,s in enumerate(steps):
        require(s['index']==i+1 and (steps[i-1]['at'] if i else 0)<s['at']<film['durationMs']
                and re.fullmatch(r'https://infron\.ai/[a-zA-Z0-9_./-]+',s['url'])
                and re.fullmatch('[0-9a-f]{64}',s['bodyHash']), '官网定位无效')
    source=json.loads((FOLDER/(NAME+'.json')).read_text())
    team=json.loads((BASE/'acceptance/team_checks.json').read_text())['calls']
    require(len(team)==37 and all(t['http']==200 for t in team.values()),'原始批次回执变化')
    rows=audit['decisions']
    plans=audit['plans']
    require(not (set(rows)&set(plans)) and not (set(rows)|set(plans))&data['faqRun']['rows'].keys()
            and (rows.keys()|plans.keys())<=bank.keys()
            and Counter(v['status'] for v in rows.values())=={'未通过':19,'验收失败':9}
            and Counter(v['group'] for v in plans.values())=={'可自行推进':11,'需要特定条件':17},
            '外部验收范围与任务重复或缺项')
    require({k for k,r in source['events'].items() if r['http']!=200}=={'S05','S06','S11'} and
            all(source['events'][k]['http']==400 and not source['events'][k]['streaming']
                and 'rerank' in source['events'][k]['model'] for k in ('S05','S06','S11')),
            '流式与重排证据需要重新核对')
    for k,v in rows.items():
        require(v['evidence']==digest(json.dumps(source['rows'][k]['checks'],sort_keys=True).encode())
                and bool(v['steps'])==(v['status']=='验收失败')
                and all(1<=i<=len(steps) for i in v['steps'])
                and all(v[key] for key in ('observed','missing','criterion','followup','source')),
                '验收缺少证据或依据已变化 '+k)
        v.update(question=bank[k]['question'],id=k)
        v['requests']=[{field:e[field] for field in ('id','http','model','streaming','at','ref')}
                       for e in (source['events'][n] for n in v.pop('receipts'))]
    for k,v in plans.items():
        v.update(question=bank[k]['question'],id=k)
    return safe(dict(date=audit['reviewed'],rows=rows,plans=plans,film=film,probe=sample,
                     archive=dict(requests=len(source['events']),teamRequests=len(team),
                                  teamCost=format(sum(Decimal(t['charged']) for t in team.values()),'f'))))


def workbook(report,faq):
    import xlsxwriter
    from .catalog_book import lines
    out=BytesIO()
    film=report['film']
    base='http://127.0.0.1:8788/'
    with xlsxwriter.Workbook(out,{'in_memory':True,'strings_to_urls':False,'strings_to_formulas':False}) as wb:
        def style(bg,fg,bold=False,underline=False):
            return wb.add_format(dict(font_name='PingFang SC',font_size=11,bold=bold,underline=underline,
                text_wrap=True,valign='vcenter',font_color=fg,bg_color=bg,indent=1))
        head=style('#153658','#FFFFFF',True)
        formats=[[style(color,'#173857'),style(color,'#065999',True,True),style(color,'#A53619',True)]
                 for color in ('#FFFFFF','#F0F5FB')]
        def sheet(name,labels,widths,rows):
            ws=wb.add_worksheet(name)
            ws.freeze_panes(1,2)
            ws.hide_gridlines(2)
            ws.set_tab_color('#2764BF')
            ws.write_row(0,0,labels,head)
            ws.set_row(0,32)
            for j,w in enumerate(widths):ws.set_column(j,j,w)
            for i,row in enumerate(rows,1):
                norm,url,bad=formats[(i-1)%2]
                height=2
                for j,v in enumerate(row):
                    if isinstance(v,tuple):
                        value,href=v
                        ws.write_url(i,j,href,url,value)
                    else:
                        value=v
                        ws.write(i,j,v,bad if v in ('未通过','验收失败') else norm)
                    height=max(height,lines(value,widths[j]-3))
                ws.set_row(i,min(407,20*height+14))
            ws.autofilter(0,0,len(rows),len(labels)-1)
        def link(k):return (k,base+'#task/'+k)
        sheet('黑盒验收',['用例','结论','用户问题','已观察到','未满足的条件','依据','复查方法','验收目标'],
              [13,15,38,50,48,32,44,46],
              [[link(k),v['status'],v['question'],v['observed'],v['missing'],
                v['source']+'\n'+('官网步骤 '+'、'.join(map(str,v['steps'])) if v['steps'] else
                                    ' '.join(e['id'] for e in v['requests'])),v['followup'],v['criterion']]
               for k,v in report['rows'].items()])
        sheet('官网定位',['用例','步骤','核查内容','录像时间','官网来源'],[13,10,44,18,70],
              [[link(k),i,s['label'],('%02d:%02d'%(s['at']//60000,s['at']//1000%60),
               base+'gw/'+film['movie']+'#t='+str(s['at']/1000)),(s['url'],s['url'])]
               for k,v in report['rows'].items() for i in v['steps'] for s in [film['steps'][i-1]]])
        sheet('历史请求',['用例','请求代号','HTTP','接口模型','是否流式','时间','回执摘要'],[13,14,11,41,14,37,27],
              [[link(k),e['id'],e['http'],e['model'],'是' if e['streaming'] else '否',e['at'],e['ref']]
               for k,v in report['rows'].items() for e in v['requests']])
        sheet('后续测试',['用例','执行条件','用户问题','要确认什么','操作方法','判据'],[13,21,40,40,58,53],
              [[link(k),v['group'],v['question'],v['condition'],v['action'],v['criterion']] for k,v in report['plans'].items()])
        for tab,belongs in [('合规检查',lambda v:v['group']=='compliance'),('行业用例',lambda v:v.get('industry'))]:
            sheet(tab,['用例','行业或分类','用户问题','角色','模型能力或来源','操作','后台核验','验收条件'],[12,22,44,23,42,54,48,55],
                  [[link(k),faq['industries'][v['industry']]['name'] if 'industry' in v else '合规与数据保护',
                    v['question'],v['role'],(v['models']+'\n'+'、'.join(v['candidates'])) if 'industry' in v else '、'.join(r[0] for r in v['references'].values()),
                    v['steps'][1]['actions'][0],v['steps'][3]['actions'][0],'\n'.join(v['criteria'])]
                   for k,v in faq['items'].items() if belongs(v)])
        from .model_plans import HEADERS, WIDTHS, matrix
        sheet('行业模型需求',HEADERS,WIDTHS,[
            [link(row[0]),*row[1:13],('打开模型',row[13]),row[14]]
            for row in matrix(faq) if faq['items'][row[0]].get('industry')])
        probe=report['probe']
        sheet('独立密钥联调',['检查','结果','核对依据'],[26,33,72],[
            ['API Key',probe['model'],'仅调用一次，预期数字 7，实际符合。'],
            ['Management Key','0 条 → 1 条','按本次 session_id 过滤，查询范围限本轮。'],
            ['用量与计费',str(probe['tokens'])+' token',probe['cost']+' USD，与单笔请求明细一致。'],
            ['密钥筛选','HTTP 400','显示名和费用页编号均未匹配。改用会话标识后查询成功。'],
            ['清理','已确认','两把临时密钥均已撤销，刷新后确认，本机临时凭据已移除。']])
    return out.getvalue()


def attach(data, assets):
    from .results import encode
    report=data['blackbox']=review(data)
    movie=report['film']['movie']
    assets[movie]=BASE/movie
    assets[REVIEW+'.json']=encode(report)
    try:
        assets[REVIEW+'.xlsx']=workbook(report,data['faq'])
    except ModuleNotFoundError as exc:
        if exc.name!='xlsxwriter':raise
    data['reviewWorkbook']=REVIEW+'.xlsx' in assets
