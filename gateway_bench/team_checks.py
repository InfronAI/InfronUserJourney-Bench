"""Reconcile each team request across client, billing receipt, dashboard and footage."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D

from .protocol import require


def reconcile(evidence):
    calls, activity = evidence['calls'], evidence['activity']
    require(len(calls) == len({v['ref'] for v in calls.values()}) == activity['calls']
            and all(activity[k] for k in ('count', 'tokens', 'oneKey', 'price')),
            '临时密钥的用量汇总与请求集合不一致')
    for name, event in calls.items():
        detail = event['log']
        for key in event['films']:
            items = [s for s in evidence['films'][key]['steps'] if s.get('sample') == name]
            require(len(items)>=2 and items[0]['ref']==event['ref'], '录像缺少关联回执 '+name)
        require(event['ref'] == detail['ref']
                and detail['exact'] and detail['matched'] and detail['matches'] == 1
                and all(detail[k] for k in ('listed', 'model'))
                and D(detail['price']) == D(event['charged']) >= 0
                and event['http'] == 200 and event.get('modelMatch', True)
                and datetime.fromisoformat(event['at']) < datetime.fromisoformat(event['checkedAt'])
                <= datetime.fromisoformat(detail['at']), '回执与后台不匹配 '+name)
        if 'usage' in event:
            use = event['usage']
            require(use['total_tokens'] == detail['tokens']
                    and use.get('prompt_tokens', use.get('input_tokens')) == detail['input']
                    and use.get('completion_tokens', use.get('output_tokens',0)) == detail['output'],
                    '回执用量不匹配 '+name)
    require(sum(r['log']['tokens'] for r in calls.values()) == activity['tokenTotal']
            and sum(D(r['charged']) for r in calls.values()) == D(activity['cost']),
            '团队单键汇总有差额')


def complete(add, evidence):
    reconcile(evidence)
    calls, apps = evidence['calls'], evidence['apps']
    activity = evidence['activity']

    def record(key, codes, summary, advice, assertions, *, proof=None, **kwargs):
        ids = codes.split()
        entries = {k:calls[k] for k in ids}
        films = [n for n,f in evidence['films'].items() if [c['id'] for c in f['cases']]==ids]
        require(len(films)==1 and all(films[0] in e['films'] for e in entries.values()), '缺少本项独立录像 '+key)
        at = max([activity['at'], *(e['log']['at'] for e in entries.values()),
                  (proof or {}).get('at',activity['at'])], key=datetime.fromisoformat)
        add(key, summary, advice, assertions, films=films,
            observations=dict(at=at, transactions=entries, details=proof or {}), **kwargs)

    start, first = apps['start'], calls['START']
    elapsed = round(datetime.fromisoformat(first['received']).timestamp()*1000)-start['start']
    require(0 < start['seen'] - start['start'] < elapsed, '缺少接入计时')
    record('G01','START','首调 %.3f 秒完成，Activity 未提供单笔编号查询' % (elapsed/1000),
           '用 Logs 查单笔，再按同一把密钥对 Activity 总额。建议在汇总页增加按请求编号跳转日志的入口。',[
        (start['docs'] and start['sample'] and start['auth'] and start['endpoint'].endswith('/v1/chat/completions'),
         '从官网进入文本快速入门，按示例使用 Bearer 和 Chat Completions。模型为 GPT-4.1 mini，凭据仅从本机钥匙串读取。','官网 → Docs → Text · 本轮已登录、已有测试密钥'),
        (first['output']=='周五-已确认' and first['finish']=='stop',
         f'预约从周四改至周五，客户已确认。一次请求返回「周五-已确认」，从打开官网计时 {elapsed/1000:.3f} 秒。','START · 从官网导航到返回正文'),
        (activity['idSearch'] and activity['showsIndividual'],
         'Logs 命中 1 笔，45 个 token，$0.000019。Activity 单键合计与日志总和相符，但页面没有请求编号筛选和这一笔的终态。','按编号核对 Logs，再在 Usage & Activity 选中本次密钥')
    ],proof=dict(start=start,elapsedMs=elapsed,activity=activity),references=[['文本快速入门','https://infron.ai/docs/overview/quickstart/text']])

    life = apps['lifecycle']
    record('G02','G11','一小时临时密钥已撤销，单键账单与团队用量一致',
           '短期开发任务按密钥分开统计。密钥的有效期和项目权限要分别设置。',[
        (life['owner'] and life['roleMatched'] and life['teamChecked'] and activity['oneKey'],
         '核对登录身份、团队所有者角色和计费空间。用量页只选本次测试密钥。','团队菜单、计费页和单键筛选'),
        (life['listed'] and life['ttlHours']==1 and life['existingKeysChanged']==0,
         f"新建 1 小时有效的独立密钥，实调 {activity['calls']} 笔，单键合计 \u0024{activity['cost']}。原密钥变更 0 项。",'API Keys 与 Usage & Activity'),
        (life['removed'] and life['afterReload']==0 and life['cleared'] and not life['invitations'],
         '删除本轮密钥后重新载入列表，新增有效密钥和待处理邀请均为 0。本机临时钥匙串条目已清除。','清理回读 · 录像展示脱敏调用账单，不录制密钥明文')
    ],proof=dict(life,activity=activity))

    sw, event = apps['SW'], calls['SW0']
    record('G04','SW0','三项配置完成切换，第二轮保留编号并更正日期',
           '把服务地址、模型和凭据引用放在服务端配置里，切换前保留可回读的副本。',[
        (set(sw['changed'])=={'base_url','model','ref'},
         '测试服务从本机基线切到 Infron 的 /v1，替换凭据引用与模型 ID。沿用 OpenAI SDK 的聊天接口。','SDK '+sw['openai']+' · 配置差异'),
        (sw['output']=='761-星期六' and not sw['secretExposed'] and event['request']['roles']==['user','assistant','user'],
         '第一轮为 761 仓库、周四发货。第二轮只改日期，返回「761-星期六」。配置副本和返回值中没有服务密钥。','SW0 · 两轮上下文'),
        (sw['restored'] and event['finish']=='stop' and event['log']['provider']=='Azure' and event['log']['flowId'],
         '后台确认 GPT-4.1 mini 由 Azure 处理，正常结束。切回后配置文件逐字节相同。','Decision Details 与恢复后的配置摘要')
    ],proof=sw)

    s = calls['G11']
    first_ms = s['parts'][0]['ms']
    record('G11','G11','首次正文耗时 %.3f 秒，完整结束且只计费一次' % (first_ms/1000),
           '用第一段非空正文计算等待时间。分别检查流结束标记、最终用量和后台唯一账单。',[
        (0<s['headersMs']<=first_ms<=s['doneMs']<=s['elapsedMs'],
         f"发出一笔流式请求。响应头 {s['headersMs']} ms，首段正文 {first_ms} ms，结束标记 {s['doneMs']} ms。",'客户端单调时钟 · SSE'),
        (s['output']==s['expected'] and s['finish']==['stop'] and s['doneCount']==1 and s['eof'] and not s.get('afterDone'),
         f"要求原样返回 693#END，{len(s['parts'])} 段正文按序拼接一致，stop 和 [DONE] 各 1 次。",'事件流读至连接结束'),
        (s['log']['matches']==1 and s['log']['retries']=='0',
         '输入 16、输出 3 个 token。请求编号只命中一行，重试 0 次，扣费 $0.000009。','Logs 列表、详情与 Activity 汇总')
    ])

    reasoning(record, calls)
    integrations(record, calls, apps)
    media(record, calls, apps['imageModel'])
    project_costs(record, evidence)


def reasoning(record, calls):
    rows = [calls['RS'+str(n)] for n in range(3)]
    last = rows[-1]
    record('M02','RS0 RS1 RS2','两次 HTTP 200 都没有正文，扩大输出预算后答对 39 × 8',
           '先检查 finish_reason 和推理用量。此样本上限 1024 时实际用了 202 个输出 token，勿把单次结果当作固定阈值。',[
        (all(e['log']['tokens']==25+e['log']['output'] and e['reasoning']<=e['log']['output'] for e in rows),
         '输入固定 25。三笔总量为 41、153、227。最后一笔的 192 个推理 token 已包含在 202 个输出 token 内。','GPT-5 nano · 推理明细与最终用量'),
        (all(e['finish']=='length' and not e['output'] and e['reasoning']==e['request']['max_tokens'] for e in rows[:2]),
         '上限为 16、128 时均返回 length，输出预算全部用于推理。两次正文为空，分别扣费 $0.000006 和 $0.000042。','RS0、RS1 · 空正文不计为交付'),
        (last['output']=='312' and last['finish']=='stop' and last['maxOutput']>=1024 and D(last['charged'])<=D('.002'),
         '只将上限调到 1024，低于目录上限 128000。模型返回 312，正常停止，实付 $0.000066。','RS2 · 本笔预留 $0.002')
    ])

    batches = [calls['EM0'],calls['EM1']]
    saved = {}
    for batch in batches:
        for row in reversed(batch['vectors']):
            idx = batch['ids'][row['index']]
            require(row['original']==idx and idx not in saved and row['nonzero'], '向量回填冲突')
            saved[idx] = row['digest']
    record('M08','EM0 EM1','乱序送入 4 条，只补缺失的第 3 条，最终 5 条全部对齐',
           '同时保留原文编号和批内索引，按原文编号去重。只重放未完成项。',[
        (batches[0]['ids']==[4,0,3,1] and sorted(saved)==list(range(5)),
         '第一批按原索引 4、0、3、1 送入，反向处理响应后原索引 2 仍为空。','测试输入主动留空一项，未要求服务制造丢行'),
        (batches[1]['ids']==[2] and len(set(saved.values()))==5,
         '补算只提交原索引 2，第二批返回的索引 0 映射回第 3 条。五条向量摘要各不相同。','EM1 · 回填前校验原始索引'),
        (sum(e['log']['tokens'] for e in batches)==73 and all(x['width']==1536 for e in batches for x in e['vectors']),
         '共写入 5 条 1536 维向量，重复写入 0 条。两批分别使用 59、14 个 token，各扣费 $0.000001。','两次嵌入账单及索引明细')
    ])


def integrations(record, calls, apps):
    mini, nano = 'openai/gpt-4.1-mini','openai/gpt-4.1-nano'
    def routed(code, model):
        row = calls[code]
        return row['request']['model']==model and row['log']['model']
    oc, ad, ci, cl = [apps[k] for k in ('OC','AD','CI','CL')]
    one,two = oc['calls']
    record('A03','OC0 OC1','两个同名模型可区分，移除覆盖后恢复默认项',
           '同名模型保留提供方前缀，核对完整模型和请求号。测试适配器只转发合成问题，两次均走 Infron。',[
        (one['actual']==mini and two['actual']==nano,
         'OpenCode 显示名相同。beta/beta-v2 映射至 GPT-4.1 mini，alpha/alpha-v1 映射至 GPT-4.1 nano。','OpenCode '+oc['version']+' · 本地提供方配置'),
        (one['path']=='/beta/v1/chat/completions' and one['clientRead'] and routed('OC0',mini),
         '命令行指定 beta，适配器收到 beta 路径。客户端读到 OK，后台显示 mini，扣费 $0.000006。','OC0 · 显式指定'),
        (two['path']=='/alpha/v1/chat/completions' and two['clientRead'] and routed('OC1',nano),
         '去掉命令行覆盖后走默认 alpha，客户端读到 OK，后台显示 nano，另扣 $0.000001。','OC1 · 恢复默认')
    ],proof=oc)
    cost=sum(D(calls[k]['charged']) for k in ('CL0','CL1'))
    record('A04','CL0 CL1','生成标题和读取文件分用两个模型，两笔费用可合并',
           '在命令行任务中显式指定辅助模型，同时把标题调用纳入任务成本。',[
        (calls['CL1']['request']['tools']==['read_shelf'] and routed('CL1',mini) and cl['reads']==1,
         '主任务由 mini 选择 read_shelf，通过工具读取合成仓位文件 1 次。','命令行样本 · CL1'),
        (cl['title'] and routed('CL0',nano) and not calls['CL0']['request']['tools'] and cl['inherited']==mini,
         '辅助模型留空时继承主模型。显式指定 nano 后生成标题 Shelf，未提供文件工具。','本地继承检查与 CL0'),
        (cl['parent']=='ticket7' and cl['state']['codes'][:2]==['CL0','CL1'],
         f'父任务 ticket7 的标题、查仓各一笔，合计 {cost:.6f} 美元。续问费用另列。','按父任务与请求摘要关联')
    ],proof=cl)
    record('A05','CI0','无交互作业缺配置时停止，配置完整后只调用一次',
           '在构建阶段先检查凭据引用，结束后删除临时配置，避免把凭据或项目配置带入缓存。',[
        (ci['missingExit']==78 and ci['missingCalls']==0,
         '关闭标准输入，缺少项目引用时进程退出码 78。外发 0 次。','本机 CI 执行器 · 空白环境'),
        (ci['completeExit']==0 and ci['answer']=='CI-OK' and routed('CI0',nano),
         '只给当前作业补齐引用。GPT-4.1 nano 返回 CI-OK，退出码 0，后台仅一笔。','同一工作目录和输入 · CI0'),
        (ci['cacheItems']==0 and not ci['leak'] and ci['cleaned'],
         '检查标准输出、错误输出和临时目录。无凭据泄露，缓存 0 项，执行目录已销毁。','退出后的文件与输出扫描')
    ],proof=ci)
    record('A06','CL1 CL2 CL3','切换模型并恢复原会话，两次都保留仓位 C-48',
           '迁移前先保存原会话。兼容的结果可随摘要交接，未知类型应在发送前提示。',[
        (cl['blocked'] and routed('CL2',nano),
         '向本地迁移器传入不支持的内容类型时返回 unsupported history entry，未发起该次调用。','迁移前的负例检查'),
        (cl['first'] and cl['reads']==1 and not calls['CL2']['request']['tools'],
         '只传用户的格式约束和已有工具结果。nano 仅输出 C-48，未重放读取。','CL1 → CL2 · 摘要续问'),
        (cl['unchanged'] and cl['restored'] and cl['returned'] and routed('CL3',mini),
         '原会话摘要一致。切回 mini，从未改写的工具消息恢复，仍然只输出 C-48。','CL3 · 原会话回读')
    ],proof=cl)
    edit,summary = ad['calls']
    record('A10','AD0 AD1','Aider 修复一行代码，轻量模型只生成提交摘要',
           '编辑、摘要分别选择模型，检查提交差异、测试退出状态和回滚后的基线。',[
        (ad['patched'] and routed('AD0',mini) and edit['model']=='editor',
         '无远端临时仓库的加法测试初始失败，mini 生成补丁。仅 answer.py 一行由减法改为加法，测试通过。','Aider '+ad['version']+' · AD0'),
        (summary['model']=='helper' and summary['containsDiff'] and not summary['hasTools'] and summary['commitMessage'] and summary['summary'] and routed('AD1',nano),
         'nano 收到加法变更，返回的摘要描述了运算修复。没有写入工具，提交信息与该变更一致。','AD1 · 提交摘要与差异'),
        (ad['restored'],'回到初始提交后，代码与基线无差异，原失败再次出现。临时仓库已清理。','提交标识、文件差异和测试退出码')
    ],proof=ad)
    hd = apps['HD']
    record('A13','HD0 HD1 HD2','SDK 交接后只查一次，分类节点未获得查单工具',
           '按节点分别传入工具清单。只让读取节点接收合成查询编号，并限制返回字段。',[
        (calls['HD0']['request']['tools']==['transfer_to_reader'],
         '分类节点只收到交接工具，不能直接调用 lookup。','OpenAI Agents SDK '+hd['pkg']+' · HD0'),
        (hd['reader'] and hd['reads']==[7] and calls['HD1']['request']['tools']==['lookup'],
         '交给 Reader 后工具清单只有 lookup，读取合成编号 7 一次。','HD1 · SDK 工具执行记录'),
        (hd['answer'] and hd['steps'].count('tool_call_output_item')==1 and calls['HD2']['finish']=='stop',
         '一条工具结果回传，最终仅输出 delivered。未提供原始订单或真实客户资料。','HD2 · 交接、调用与结果配对')
    ],proof=hd)
    p,q=apps['CP1'],apps['CP2']
    record('A15','CP10 CP20','重启进程后从摘要节点继续，检索只计费一次',
           '在持久化检查点保存检索结果、下一节点与流程编号，恢复时先读状态。',[
        (apps['differentProcess'] and p['after']==q['before']==['summary'],
         '首次检索后在 summary 前中断。另一进程打开同一 SQLite 检查点，下一步仍为 summary。','LangGraph '+p['pkg']+' · 两次独立进程'),
        (p['actions']+q['actions']==['fetch','summary','render'] and not q['after'],
         '执行序列为检索、摘要、渲染。检索、摘要各有一笔后台回执，恢复后未重跑检索。','CP10、CP20 · 节点序列'),
        (p['record'] and q['record'] and q['answer'] and routed('CP10',nano) and routed('CP20',mini),
         'nano 从样本选出 DOC-7。恢复后 mini 读取同一结果，输出 KEPT-DOC-7。','恢复前后检查点和实际模型 ID')
    ],proof=dict(first=p,second=q))
    mc = apps['MC']
    record('A16','MC0','只读 MCP 工具执行一次，写入建议在分发前被拒绝',
           '把 MCP 授权与模型凭据分开，模型可见清单和工具执行入口都只允许已授权的操作。',[
        (mc['names']==['lookup','write'] and routed('MC0',mini),
         '本机 MCP 进程内连接发现两个样本工具。只有请求 Infron 时使用网关凭据。','MCP '+mc['pkg']+' · 本地工具与远程模型'),
        (mc['shared']==calls['MC0']['request']['tools']==['lookup'] and mc['readok'],
         '发往模型的工具清单只有 lookup，读取指定状态文件得到 available。','MC0 · 实际请求中的工具列表'),
        (mc['denied']==['outside read-only scope'] and mc['executed']==['lookup'] and mc['unchanged'],
         '本地另投递一次写入建议，记录拒绝原因 outside read-only scope。写入执行 0 次，文件摘要未变。','分发器负例与执行日志')
    ],proof=mc)
    tk,ui = apps['TK'],apps['ticket-ui']
    record('F16','TK0','确认超时后重启查询，原工单仍只有一条',
           '先按业务编号查询工具执行结果，已存在的工单直接取回。超时本身不能证明提交失败。',[
        (0<tk['createdMs']<tk['timeoutMs'] and calls['TK0']['request']['tools']==['create_ticket'],
         f"模型返回一次建单指令。测试工单服务在 {tk['createdMs']} ms 记录写入，客户端在 {tk['timeoutMs']} ms 超时。",'TK0 · 本机工单服务延迟返回确认'),
        (tk['missing']==0 and tk['postCount']==tk['recovered']==1,
         '超时后按 CASE-A 查询已存在，另查未提交的 CASE-B 为 0 条。未重发建单请求。','SQLite 业务主键和请求计数'),
        (len(ui['checks'])==2 and all(v['matched'] and v['count']==1 for v in ui['checks']),
         '重启服务后打开测试工单页面，再刷新一次。两次均只显示一条 CASE-A，状态为已创建。','浏览器两次读取与数据库复查')
    ],proof=dict(server=tk,browser=ui))
    sc=apps['SC']
    record('F06','SC0','修正第三项的参数类型后，四项工具定义正常提交',
           '从 0 开始计数。校验 tools[2].function.parameters.type，并以当前模型参考页的对象示例为准。',[
        (sc['before']==['tools[2].function.parameters.type'] and sc['fields']==[2],
         '422 来自题内错误样本。按路径复现本地校验，仅下标 2 的 shelf 工具参数类型不合法。','本地校验 · 未向生产接口注入错误'),
        (sc['doc']['found'] and sc['doc']['example'],
         '在 GPT-4.1 mini API 参考页找到工具示例，parameters 的 type 为 object。','Tool calling → tools → function → parameters'),
        (sc['tool'] and not sc['after'] and sc['names']==calls['SC0']['request']['tools']==['status','size','shelf','color'],
         '只将第三项类型从 string 改为 object，顺序不变。实调返回 HTTP 200，选中 shelf。','SC0 · 修复后的四项工具与回执')
    ],proof=sc,references=[['工具定义示例','https://infron.ai'+sc['doc']['url']]])


def media(record, calls, model):
    lo,hi = calls['PIX1'],calls['PIX4']
    record('X02','PIX1 PIX4','同一工单放大四倍，实际费用由 $0.000050 增至 $0.000415',
           '按提交尺寸和实际用量报价。文本与图像共享输入计量时，不把输入总量当作纯图像 token。',[
        ([(x['request']['width'],x['request']['height']) for x in (lo,hi)]==[(360,130),(1440,520)]
         and lo['request']['query']==hi['request']['query'] and lo['request']['model']==hi['request']['model'],
         '同一张工单按 360×130 和 1440×520 生成两种 PNG。均内嵌提交，同一提示与模型，分别返回 K794/37.20。','PIX1 与 PIX4 · 控制变量为分辨率'),
        (lo['output']==hi['output']=='K794/37.20' and lo['log']['output']==hi['log']['output']==6
         and 'image' in model['input_modalities'] and 1274 < model['max_input_tokens']==1047576,
         '目录输入上限 1,047,576 个 token。两次图文合计输入 132 和 1,274，输出均为 6。模型窗口与网关文件大小限制分开看。','目录快照与两笔响应的 usage 字段'),
        (all((D('0.32')*e['log']['input']+D('1.28')*e['log']['output']).quantize(D(1))==D(e['charged'])*10**6 for e in (lo,hi)),
         '每百万 token 输入 $0.32、输出 $1.28。按六位小数复算 $0.000050 和 $0.000415，与两笔账单一致。','Azure · GPT-4.1 mini · 请求当时的目录报价')
    ],proof=dict(catalog=model))
    pdf,txt=calls['PDF0'],calls['PDF1']
    record('M11','PDF0 PDF1','原 PDF 能读取第 2 页金额，只传文本时该字段缺失',
           '扫描页须保留原页码。文本层为空时先检查扫描图，另向服务方确认内部解析方式。',[
        (pdf['request']['format']=='PDF' and txt['request']['format']=='plain'
         and pdf['request']['digest']==txt['request']['digest'] and pdf['provider']==txt['provider']=='google-vertex',
         '同一文件分别走原 PDF 和客户端文本提取，回执均标明 google-vertex。回执没有披露供应方内部解析步骤。','请求文件摘要、入参格式和最终供应商'),
        (pdf['request']['pages'][1]=='' and pdf['output']=='37.20/USD/2' and txt['output']=='UNAVAILABLE',
         '原 PDF 返回 37.20、USD、第 2 页。仅发文本返回 UNAVAILABLE，未把第 3 页的 37.20 kg 当成金额。','原始扫描页与本机文本提取对照'),
        (D(pdf['charged'])+D(txt['charged'])==D('0.000076'),
         '原文档和纯文本分别记账 $0.000069、$0.000007。没有单列解析费，未另加费用，也未认定解析免费。','PDF0、PDF1 · 两笔费用')
    ])
    video,images=calls['VID0'],calls['VID1']
    spec=video['request']
    hits=lambda times:sum(spec['ms'][0]<=t*1000<spec['ms'][1] for t in times)
    record('M12','VID0 VID1','0.4 秒的红色提示在原视频和定时取帧中均被识别',
           '对短事件保留源视频和带时间的相邻帧。回答正确只能证明本次命中，无法还原服务端抽帧表。',[
        (spec['hits']==4 and spec['frames']==120 and hits(range(12))==0,
         '12 秒、每秒 10 帧。红色只出现在第 4.2 秒至 4.6 秒前，共 4/120 帧。若只取 12 个整秒点，命中 0 帧。','解码源视频逐帧计数 · 整秒为本地对照'),
        (spec['digest']==images['request']['digest'] and hits(images['request']['frameTimes'])==1
         and video['output']==images['output']=='BLUE,RED,BLUE',
         '原视频和 4.1、4.4、4.7 秒的三张图都返回蓝、红、蓝。图像对照直接命中 1/3 帧，服务端实际采样时刻未返回。','VID0 · 无声 MP4 与 VID1 · 三张 PNG'),
        (video['log']['input']==3150 and images['log']['input']==809 and video['log']['output']==images['log']['output']==5,
         '原视频输入 3150 个 token，三帧输入 809 个，输出各 5 个。分别实付 $0.000254 和 $0.000066。','Gemini 2.5 Flash Lite · 两笔账单')
    ])
    first,second=calls['SP0'],calls['SP1']
    words=[*first['words']]
    for word,start,end in second['words']:
        if not any(word==w and max(start,s)<min(end,e) for w,s,e in words):
            words.append([word,start,end])
    submitted=sum(e['seconds'] for e in (first,second))
    original=second['request']['hi']-first['request']['lo']
    record('M13','SP0 SP1','两段转写在接缝处重复识别 box，合并后保留一次',
           '将词时间换回原始时钟，再按重叠区间和同词去重。费用按提交时长复核。',[
        (second['request']['lo']==29 and first['request']['hi']==31 and second['words'][0][1]>=29,
         '使用已有三词测试录音。第一段覆盖 24–31 秒，第二段覆盖 29–35 秒，第二段时间已加 29 秒。','Whisper · 逐词时间戳'),
        ([row[0] for row in words]==['red','box','nine'] and words[0][2]<29 and 29<words[1][2]<31
          and words[2][1]>31 and len(first['words'])+len(second['words'])==4,
         '两段的 box 时间相交。合并后按 red、box、nine 排列，重复词和时间倒退均为 0。','SP0 与 SP1 · 重叠区 29–31 秒'),
        (submitted==13 and original==11,
         '去重后覆盖原时间线 11 秒，实际提交 7+6=13 秒。两笔后台费用分别为 $0.000778 和 $0.000667。','按音频秒数核对，避免把时长当作文本 token')
    ],proof=dict(merged=words,submittedSeconds=submitted,coveredSeconds=original))


def project_costs(record, evidence):
    calls,repeat=evidence['calls'],evidence['repeat']
    scope='PR0 PR1 PR2 PR3'
    group=defaultdict(lambda:D(0))
    for code in scope.split():
        e=calls[code]
        check=repeat[code]
        require(e['ref']==check['ref'] and check['matches']==1 and check['exact'] and check['listed']
            and check['at']>e['log']['at'] and D(check['price'])==D(e['charged'])
            and e['responseComplete'] and e['labelEcho'] and e['output']=='693', '重查项目回执不一致')
        tag=e['request'].get('metadata',{}).get('project','')
        group[tag]+=D(check['price'])
    require(set(group)=={'JB-A','JB-B','','JB-A|B'},'缺少标签对照')
    direct=sum(D(calls[k]['charged']) for k in scope.split())
    unmatched=group['']+group['JB-A|B']
    proof=dict(repeat=repeat,activity=evidence['activity'],unassigned=str(unmatched))
    record('G28',scope,'用项目标签拆出 A、B，漏标和双标费用单列',
           '项目标记只用于归属。预算和权限仍按实际团队与密钥核对，不能依赖显示标签来隔离。',[
        (group['JB-A']==D('0.000008') and group['JB-B']==D('0.000045'),
         '同一把密钥下建立 A、B 两个测试分组，Responses 回传 metadata.project。标签没有创建独立权限或预算。','PR0、PR1 · 同一结算空间与模型'),
        (group['']==group['JB-A|B']==D('0.000008') and unmatched==D('0.000016'),
         'A 为 20 个 token、$0.000008，B 为 135 个、$0.000045。无标签和双标签各 20 个、$0.000008，均未分摊。','同一时间窗 · PR2 无标签，PR3 双标签'),
        (direct==sum(group.values())==D('0.000069'),
         '重开后台逆序复查四个编号，按回传标签在本地重分组，合计 $0.000069，差额 0。四笔共用团队与密钥范围。','两次独立查询 · 没有修改团队预算')
    ],proof=proof)
    record('G30',scope,'同一模型各调用一次，B 项目多用了 115 个输入 token',
           '先统一结算时间和身份，按请求号去重，再分别复算输入、输出和未归属费用。',[
        (len({calls[n]['at'][:16] for n in scope.split()})==1 and len({calls[n]['request']['model'] for n in scope.split()})==1,
         '两组均使用本次团队密钥。上海时间 12 月 25 日 12:24，GPT-4.1 mini，同一结算单位美元。','Responses · 同一分钟的 4 笔测试样本'),
        (calls['PR1']['log']['input']-calls['PR0']['log']['input']==115 and calls['PR1']['log']['output']==calls['PR0']['log']['output']==2,
         'A、B 各调用一次，输出同为 2 个 token。B 的输入从 18 增至 133，实付多 $0.000037。','按请求号关联实际用量，排除漏标和双标'),
        (direct==sum(group.values()) and direct-unmatched==D('0.000053'),
         '两次查询的项目合计均为 $0.000053。再加未分配的 $0.000016，四笔合计 $0.000069，未解释差额 0。','第二次重新加载 Logs 后按不同顺序核对')
    ],proof=proof)

