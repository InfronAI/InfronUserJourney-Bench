"""Generate a workbook from the exact catalog and records served in the report."""
import json
from datetime import datetime, timedelta, timezone
from textwrap import wrap
from unicodedata import east_asian_width

from .protocol import require, unique

NAME='JourneyBench-catalog.xlsx'


def lines(text,width):
    return sum(max(1,len(wrap(''.join(('xx' if east_asian_width(c) in 'FWA' else 'x') for c in line),
                              width=max(1,int(width*.9)-2)))) for line in str(text).splitlines())


def make(path,catalog,rows,observations,explorations,supplemental,faq,guides=None,coverage=None,blackbox=None):
    import xlsxwriter
    from openpyxl import load_workbook

    tasks=unique(catalog['tasks'])
    scenes=unique(catalog['scenes'])
    people=unique(catalog['roles'])
    from .exploration import missions
    visits=missions(catalog['tasks'])
    def evidence(tid):
        api=observations['byTask'].get(tid)
        console=observations['controls'].get(tid)
        movie=next((r['method'] for r in rows if r['taskId']==tid and r['media'].get('measurements')),None)
        scope=console['method'] if console else movie
        if not api:
            return [scope,None,None,None,None,None,None,console['scope'] if console else None]
        return [scope,len(api['ids']),api['httpOK'],api['passed'],api['matched'],float(api['costUsd']),
                '、'.join(api['ids']),api['scope']]
    sheets={}
    with xlsxwriter.Workbook(path,{'strings_to_urls':False,'strings_to_formulas':False}) as book:
        base={'font_name':'Microsoft YaHei','font_size':10,'text_wrap':True,'valign':'vcenter'}
        heading=book.add_format({**base,'bold':True,'font_color':'white','bg_color':'#183555'})
        colors=('#FFFFFF','#EFF5FC')
        formats=[book.add_format({**base,'font_color':'#213855','bg_color':color}) for color in colors]
        money=[book.add_format({**base,'num_format':'0.000000','bg_color':color}) for color in colors]

        def table(name,headers,widths,records):
            sheets[name]=len(records)
            sheet=book.add_worksheet(name)
            sheet.hide_gridlines(2)
            sheet.freeze_panes(1,2)
            sheet.set_tab_color('#2862BA')
            sheet.write_row(0,0,headers,heading)
            sheet.set_row(0,32)
            for i,width in enumerate(widths):
                sheet.set_column(i,i,width)
            for n,record in enumerate(records,1):
                sheet.write_row(n,0,record,formats[(n-1)%2])
                if '本项实付 USD' in headers:
                    j=headers.index('本项实付 USD')
                    if record[j] is not None:
                        sheet.write_number(n,j,record[j],money[(n-1)%2])
                size=max(lines(v,w) for v,w in zip(record,widths,strict=True))
                sheet.set_row(n,min(407,max(34,19*size+12)))
            sheet.autofilter(0,0,len(records),len(headers)-1)

        topics={g['id']:g['name'] for g in faq['groups']}
        kind_names={'review':'实验录像','walk':'网站补录','previous':'历史走查','document':'文档检索','audit':'一致性核对'}
        def state(k,r):
            if blackbox and k in blackbox['rows']:
                return blackbox['rows'][k]['status']
            if coverage:
                return coverage['rows'].get(k,{}).get('status','')
            return '待复测' if r.get('updated') else '已录制' if k in explorations else '待实测'
        table('用户问题',['题号','我想解决的问题','分类','角色','场景','验收结论','准备样本','执行任务','对照测试','后台核验','恢复复测','量化验收','留存证据','验收条件','操作边界','页面','行业','候选模型能力','模型目录'],
              [12,49,25,24,52,15,46,48,48,48,46,46,46,50,50,28,22,42,60],
              [[k,r['question'],topics[r['group']],r['role'],r['situation'],
                state(k,r),*['\n'.join(s['actions']) for s in r['steps']],
                '\n'.join(r['criteria']),r['boundary'],r['link'],faq.get('industries',{}).get(r.get('industry'),{}).get('name'),r.get('models'),'\n'.join(name+' · '+url for name,url in r.get('candidates',{}).items()) or None] for k,r in faq['items'].items()])
        table('测试场景',['题号','测试项','分类','场景','角色','阶段','任务目标','录像对象数','后台功能',
              'Infron 后台取证','关联请求数','HTTP 200','业务通过','账单匹配','本项实付 USD','请求编号（跨项去重）','实测范围'],
              [10,35,22,30,25,20,65,14,17,23,16,15,14,14,20,39,59],[
              [tid,t['title'],catalog['tracks'][scenes[t['scene']]['track']],scenes[t['scene']]['name'],
               people[t['role']]['job'],catalog['phases'][t['phase']],t['goal'],sum(r['taskId']==tid for r in rows),
               t['journey']['area'],*evidence(tid)]
              for tid,t in tasks.items()])
        table('任务条件',['题号','测试项','业务情境','测试方法','后台功能','起点','权限','操作边界','输入',
              '准备样本','执行任务','对照测试','后台核验','恢复复测','量化验收','留存证据','完成条件','执行范围','停止条件','后台路径','核对字段','逐步操作','扩展核验场景'],
              [10,35,48,20,18,30,40,45,55,48,48,48,48,48,48,48,60,48,45,42,42,114,58],[
              [tid,t['title'],t['journey']['story'],t['journey']['technique'],t['journey']['area'],
               catalog['entries'][t['entry']],catalog['access'][t['access']],
               people[t['role']]['boundary'],t.get('input') or catalog['fixtures'].get(t.get('fixture'),''),
               *(s['action'] for s in t['journey']['steps']),'\n'.join(t['criteria']),t['journey']['boundary'],
               t.get('stop') or catalog['controls']['budget'],t['journey']['console'],t['journey']['join'],
               '\n'.join(str(i)+'. '+step for i,step in enumerate((a for phase in t['journey']['steps'] for a in phase['actions']),1)), t['journey'].get('branch',{}).get('action','')] for tid,t in tasks.items()])
        table('角色探索',['题号','角色','起因','本次问题','追问','执行要求','停止条件','连续录像','秒数','不同页面','有效点击','后台页面','回访','回看入口'],
              [10,23,44,59,54,72,48,14,11,13,13,13,11,56],[
              [tid,people[t['role']]['job'],v['situation'],v['question'],v['followup'],v['timing']+v['method'],v['stop'],
               '已录制' if film else '待录制',film['duration']/1000 if film else None,
               *(film.get('metrics',{}).get(k) for k in ('pages','clicks','dashboard','revisits')),film.get('link')]
              for tid,t in tasks.items() for v in [visits[tid]]
              for film in [explorations.get(tid,{})]])
        table('测试记录',['题号','测试对象','场景','测试项','时间（北京）','核验结果','观察','改进建议','主动操作次数',
                         '录像秒数','验证范围','录像文件','录像 SHA-256','详情锚点'],
              [10,20,25,36,25,17,60,60,14,14,55,46,42,47],[
              [r['taskId'],r['subject'],r['scene'],r['task'],
               datetime.fromisoformat(r['at']).astimezone(timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S'),
               r['verdict'],r['note'],'\n'.join(r['suggestions']),r['actions'],r['durationMs']/1000,
               r['limits'],'gw/'+r['media']['movie'],r['media']['sha256'],r['link']] for r in rows])
        table('实时语音 ZDR',['编号','补充用例','状态','所属测试项','关联题号','模型与协议','角色','待回答的问题',
              '原覆盖缺口','准备样本','执行任务','对照测试','后台核验','恢复复测','三项判据','证据','操作边界','参考资料','报告路径'],
              [12,34,12,14,18,32,20,42,48,47,52,52,52,42,58,42,46,54,27],
              [[c['id'],c['title'],'待实测',c['task'],'、'.join(c['related']),supplemental['model']+'\n'+supplemental['transport'] if c['protocol'] else '按所选模型与可用端点核验',
                c['role'],c['question'],c['gap'],*['\n'.join(s['actions']) for s in c['steps']],supplemental['boundary'],
                '\n'.join(supplemental['sources'][k][1] for k in c['sources']),c['link']] for c in supplemental['cases']])
        table('ZDR 参数对照',['ZDR05','zdr','data_collection','allow_fallbacks','验收要求','状态','有效参数','候选变化','实际去向与资格','证据或缺口'],
              [12,12,22,23,66,14,24,24,34,42],
              [[r['id'],str(p['zdr']).lower(),p['data_collection'],str(p.get('allow_fallbacks','未传')).lower(),
                r['expected'],'待实测','','','',''] for r in supplemental['matrix'] for p in [r['preferences']]])
        if guides:
            from .guide_audit import DOC_ROOT, ERROR_LABELS, LABELS, TABS
            docs=guides['docs']
            groups=unique(guides['groups'])
            for area,title in TABS.items():
                labels=ERROR_LABELS if area=='errors' else LABELS
                entries=[]
                for c in guides['cases']:
                    g=groups[c['group']]
                    if g['area']!=area:
                        continue
                    sources='\n'.join(DOC_ROOT+docs[i]['path'] for i in c['refs'])
                    entries.append([c['id'],g['name'],c['question'],labels[c['status']],c['note'],
                                    c['query'],len(c['hits']),sources,c['task'],g['role'],g['path'],g['setup'],
                                    c['action'],c['expect'],g['restore'],c['observed'] or '待实测',
                                    'http://127.0.0.1:8788/#scenes/'+area+'/'+c['id']])
                table(title+' 用例',['编号','功能组','用户问题','文档核验','判断依据','检索词','命中页数','参考文档','关联问题','角色',
                                   '入口','准备','验证步骤','预期结果','恢复','已有观察 · 非整题结论','定位'],
                      [11,23,44,15,44,29,12,66,12,20,31,44,57,53,40,44,49],entries)
            table('文档索引',['页名','官方文档','关联用例','地址核验 UTC','正文 SHA-256','HTTP','标题匹配'],
                  [32,67,42,30,62,10,15],[[doc['title'],DOC_ROOT+doc['path'],
                    '、'.join(c['id'] for c in guides['cases'] if i in c['refs']),
                    doc['checkedAt'],doc['sha256'],doc['http'],'是' if doc['matchedTitle'] else '否'] for i,doc in enumerate(docs)])
        if coverage:
            table('录像与步骤',['编号','核验问题','录像范围','结果口径','录像开始（UTC）','本项起点 ms','本项终点 ms','步骤数','录像路径（相对 gw）','步骤文件（相对 gw）','报告定位'],
                  [11,49,16,19,33,16,16,12,46,46,34],
                  [[k,r['question'],kind_names[r['kind']],r.get('status',''),r['began'],r['ms'],r['end'],r['steps'],r['movie'],r['record'],r['link']]
                   for k,r in coverage['rows'].items()])
            table('本轮实调',['编号','目的','模型','供应商','参数与输入','预期','输出','结束原因','调用时间（UTC）','HTTP',
                           '输入 token','输出 token','计费系数','本项实付 USD','日志匹配数','请求摘要','判据','报告定位'],
                  [11,25,25,14,50,15,17,14,33,10,13,13,12,16,14,23,39,26],
                  [[r['id'],r['label'],r['model'],r['provider'],json.dumps(r['input'],ensure_ascii=False),r['expected'],
                    r['output'],r['finish'],r['at'],r['http'],r['prompt'],r['completion'],float(r['factor']),float(r['charged']),
                    r['log']['matches'],r['ref'],'、'.join(k+'通过' if ok else k+'未通过' for k,ok in r['checks'].items()),
                    '#records/requests/'+r['id']] for r in coverage['live']['rows']])
            table('历史日志复核',['编号','请求摘要','复核时间（UTC）','日志 HTTP','用量及实扣','原实扣 USD','按原单价复算 USD','差额 USD'],
                  [11,23,33,15,19,19,21,16],
                  [[k,r['ref'],r['at'],r['http'],'一致' if r['matched'] else '待核对',r.get('billed'),r.get('expected'),r.get('delta')]
                   for k,r in coverage['receipts'].items()])
            if review:=coverage.get('audit'):
                from .doc_review import VERDICTS
                table('文档一致性',['编号','主题','角色','场景','步骤','验收条件','测试边界','录像与结果'],
                      [10,43,20,48,55,46,55,32],
                      [[c['id'],c['question'],c['role'],c['scenario'],c['process'],c['accept'],c['scope'],
                        '#scenes/consistency/'+c['id']] for c in review['cases']])
                table('文档核对结果',['编号','判定','检查项','预期','实际','建议','原文位置与证据','官方文档','建议目标','报告定位'],
                      [13,14,39,40,58,50,40,70,54,34],
                      [[f['key'],VERDICTS[f['status']],f['title'],f['expected'],f['actual'],f['fix'],f['proof'],
                        '\n'.join(DOC_ROOT+docs[i]['path'] for i in f['refs']),
                        DOC_ROOT+docs[f['target']]['path'] if 'target' in f else 'https://infron.ai'+f['dashboard'] if f.get('dashboard') else '',
                        '#scenes/consistency/'+f['case']+('' if f.get('static') else '/'+str(f['step']))] for f in review['findings']])
                table('文档逐页证据',['文档','页面地址','抓取 UTC','配图','代码块','接口定义','引用异常所在行','后台地址','目录未命中的示例名','Markdown SHA-256'],
                      [34,66,26,9,10,32,16,36,46,65],
                      [[p['title'],DOC_ROOT+p['path'],p['receivedAt'],len(p['images']),len(p['code']),
                        '\n'.join(p['specs']),', '.join(map(str,p['broken'])),
                        '\n'.join(dict.fromkeys(d['target'] for d in p['dashboard'])),
                        '\n'.join(dict.fromkeys(m['value'] for m in p['models'] if not m['listed'])),p['sourceSha256']] for p in review['pages']])
                table('文档图片',['图号','来源文档','原文行号','格式','宽','高','旧标识','抓取 UTC','图片 SHA-256'],
                      [9,44,10,10,10,10,15,30,67],
                      [[f['id'],p['title'],f['line'],f['format'],f['width'] or None,f['height'] or None,
                        'OneRouter' if f['brand'] else '未命中' if f['ocr'] else '矢量图',f['at'],f['sha256']]
                        for p in review['pages'] for f in p['images']])
                table('目录字段',['字段','文档类型','必填','模型数','缺失','空值','小数','实测 UTC'],
                      [28,25,10,10,10,10,10,32],
                      [[v['name'],json.dumps(v['type']),v['required'],review['schema']['models'],v['missing'],v['nulls'],
                        v['fractional'],review['observedAt']] for v in review['schema']['fields']])
        references = [[k,r['question'],title,url] for k,r in faq['items'].items()
                      for title,url in r.get('references',{}).values()]
        if references:
            table('条款与数据保护依据', ['题号','用户问题','来源','官网地址'], [12,53,28,65], references)
        if faq.get('market'):
            from .model_plans import matrix,HEADERS,WIDTHS
            table('模型需求',HEADERS,WIDTHS,list(matrix(faq)))
            market=faq['market']
            table('模型目录核对',['名称','完整目录标识','官网收录','核对时间 UTC','来源','网页摘要 SHA-256'],
                  [32,54,15,32,37,69],[[label,v['id'],'已收录' if v['listed'] else '未收录',market['observedAt'],
                    market['source'],market['sha256']] for label,v in market['models'].items()])
    check=load_workbook(path,read_only=True)
    try:
        require({sheet.title:sheet.max_row-1 for sheet in check}==sheets,'表格行数与发布数据不符')
    finally:
        check.close()
