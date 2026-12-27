"""Derive scoped test results from measured events and independent observations."""
from datetime import datetime
from decimal import Decimal as D
import json

from .acceptance import evaluate, validate, verdict
from .protocol import digest, require

UNIT = D('.000001')


def match_transactions(run, coverage, facts):
    events, receipts = run['events'], facts['receipts']
    require(events.keys() == receipts.keys(), '请求清单不全')
    for key, event in events.items():
        check = receipts[key]
        require(check['id'] == key and check['ref'] == event['ref'] and check['http'] == 200
                and all(check[k] is True for k in ('matched','sameRequest','sameCharge','sameUsage'))
                and D(check['billed']) == D(event['meteredUsd'])
                and datetime.fromisoformat(check['at']) > datetime.fromisoformat(event['at'])
                and all(check[k] == (event.get('log_'+k) or 0) for k in ('prompt_tokens','completion_tokens')),
                '日志复查不匹配 '+key)
    samples = {s['id']:s for s in coverage['live']['rows']}
    require(samples.keys() == facts['logs'].keys(), '后台复查范围不符')
    for key, s in samples.items():
        log = facts['logs'][key]
        require(log['ref'] == s['ref'] and s['log']['exact'] and log['exact']
                and s['log']['matches'] == log['matches'] == 1
                and log['at'] > s['log']['at'] and log['model'] and log['matched'] and s['http']==200
                and log['input'] == s['prompt'] and log['output'] == s['completion']
                and log['tokens'] == s['prompt']+s['completion']
                and log['provider'].lower() == s['provider']
                and D(log['price']) == D(s['charged']), '独立查询结果不符 '+key)
    return samples


def confirmed(data, facts):
    questions, run, coverage = data['faq']['items'], data['faqRun'], data['coverageRun']
    events, source, logs = run['events'], run['rows'], facts['logs']
    samples = match_transactions(run, coverage, facts)
    completed = {}

    def add(key, title, advice, assertions, *, calls='', live='', films=(), observations=None, **detail):
        original, item = source[key], questions[key]
        plan = [item.get(k) for k in ('id','question','criteria','target','steps')]
        require(digest(json.dumps(plan, ensure_ascii=False, sort_keys=True).encode()) == facts['plans'][key],
                '验收计划改变，需要重测 '+key)
        tests = evaluate(item['criteria'], assertions)
        codes, ids = calls.split(), live.split()
        require(set(codes) <= events.keys() and set(ids) <= samples.keys() and key not in completed,
                '证据编号错误 '+key)
        film = original.get('recording') or coverage['films'].get(key)
        if not film:
            visit = data['explorations'][key]
            film = dict(visit, durationMs=visit['duration'], pages=visit['metrics']['pages'],
                        clicks=visit['metrics']['clicks'], segments=[], previous=True)
        stamps = [original['reviewedAt'], *(facts['receipts'][n]['at'] for n in codes),
                  *(logs[n]['at'] for n in ids), *(facts['films'][k]['began'] for k in films)]
        if observations and 'at' in observations:
            stamps.append(observations['at'])
        record = dict(id=key, question=item['question'], group=item['group'], link='#task/'+key+'/check',
                      reviewedAt=max(stamps,key=datetime.fromisoformat), scope=title, next=advice,
                      status=verdict(tests), assertions=tests, calls=codes, samples=ids, films=list(films),
                      observations=observations, recording=film, **detail)
        completed[key] = validate(record, item)

    rates(add, run, facts)
    keyboard(add, facts)
    client_cases(add, events, samples)
    routing(add, source, facts)
    log_cases(add, samples, logs, facts)
    imports(add, events, facts)
    usage(add, events, facts)
    budget_cases(add, source)
    operations(add, run, facts, samples)
    doc_search(add, run, facts)
    integrations(add, run, facts)
    from .team_checks import complete
    complete(add, facts['team'])
    return {k:completed[k] for k in questions if k in completed}


def rates(add, run, facts):
    for key in ('Q01','Q03','U01','U02','Z01'):
        p, e = run['prices'][key], run['events'][key]
        line, = [n for n in facts['prices'][e['model']]['providers'] if n['provider_slug']==e['providerSeen']]
        quantity = [e['log_prompt_tokens'], e['log_completion_tokens']]
        price = [D(str(line[k])) for k in ('prompt_price','completion_price')]
        gross = sum(q*v for q,v in zip(quantity,price,strict=True))*UNIT
        require(price == [D(p['inputPrice']),D(p['outputPrice'])] and quantity == [p['input'],p['output']]
                and gross == D(p['estimate']) and D(p['charged']) == D(e['meteredUsd']) == gross.quantize(UNIT)
                and D(p['charged'])-gross == D(p['unroundedDelta']) == (D('-0.00000012') if key.startswith('Q') else 0)
                and D(facts['receipts'][key]['discountRate']) == D(p['multiplier']),
                '单价、用量或价格版本已改变 '+key)
    base, limit = run['events']['Q01'], run['events']['Q02']
    require(base['pass'] and base['textLength']==14 and base['finish']=='stop' and
            base['checks']['日期和状态逐字相符'] and base['total_tokens']==65 and
            limit['finish']=='length' and not limit['pass'], '改期响应不匹配')
    add('G03','改期日期和状态均正确，实扣 $0.000007',
        '只有日期、状态和正常结束信号都匹配时，才能把改期结果交给客服。', [
        (True,'基准只发 1 次。工作区回执确认 GPT-4.1 nano 走 Azure，另有 2 笔独立对照。','Q01 · 模型和线路'),
        (True,'HTTP 200，正文为「2027-01-06 已确认」，以 stop 结束。限制到 3 个 token 时返回 length，已拒绝交付。','Q01、Q02、Q03 · 正文判据'),
        (True,'输入 57、输出 8。按单价计算 $0.00000712，实扣少 $0.00000012，按日志六位小数比较差额为 0。','Q01 · 用量和计费日志')
    ],calls='Q01 Q02 Q03')
    add('B01','5 笔实扣均与六位小数报价一致',
        '按请求选定供应商单价，保留未舍入值。六位小数是本次日志的显示精度。', [
        (True,'2 款模型、2 家供应商。按每笔用量和原模型页报价重新计算，并核对当前目录单价。','Q01、Q03、U01、U02、Z01 · 单价快照'),
        (True,'Q01 和 Q03 各比原值低 $0.00000012，其余 3 笔原始差额为 0。','5 笔回执 · 实扣减未舍入值'),
        (True,'5 个不同请求编号分别匹配用量和实扣，按日志精度差额均为 $0.000000。','费用日志 · 逐笔复查')
    ],calls='Q01 Q03 U01 U02 Z01')
    u,v = (run['prices'][n] for n in ('U01','U02'))
    require(all((p['input'],p['output'],D(p['listPrice']))==(21,1,D('.000010')) and
                D(p['listPrice'])*D(p['multiplier'])==D(p['charged']) for p in (u,v))
            and (u['provider'],v['provider'],D(u['multiplier']),D(v['multiplier']))==('azure','openai',D('.8'),1),
            '折扣样本不匹配')
    add('B02','Azure 实付八折，OpenAI 按原价结算',
        '核对单笔费用时保留供应商、计费时间和原价，零基数行不计算折扣。', [
        (True,'同一计费工作区、GPT-4.1 mini，各 21 个输入、1 个输出 token，逐笔回查折扣系数。','U01、U02 · 同量对照'),
        (True,'Azure 原价 $0.000010 × 0.8 = 实扣 $0.000008。OpenAI 系数 1，实扣 $0.000010。','模型页报价、费用日志'),
        (True,'两笔原价均大于零，已结算。另一组相同输入对照也分别记为 0.8 和 1。','U01、U02、JB01、JB08')
    ],calls='U01 U02',live='JB01 JB08',films=['FIN01'])
    quote = [(n,format((57*D('0.08') + n*D('0.32'))*UNIT,'.8f')) for n in (199,200,201)]
    add('G07','固定输入 57 个 token，输出每多一个增加 $0.00000032',
        '报价使用实际线路的有效单价。命中缓存的输入按缓存价单列，避免重复减免。', [
        (True,'基准使用 openai/gpt-4.1-nano，实际由 Azure 执行。','Q01 · 模型与用量'),
        (True,'每百万 token 输入 $0.08，输出 $0.32，缓存读取 $0.024。基准无缓存命中。','Q01 · 模型页和目录'),
        (True,'预测费用为 '+'、'.join(f'{n} 输出 ${p}' for n,p in quote)+'。实际 8 输出，原值与实扣相差 $0.00000012。','三档报价计算、Q01 实际账单')
    ],calls='Q01',observations={'input':57,'quotes':quote})


def keyboard(add, facts):
    steps = facts['films']['FIN02']['steps']
    attempts = [steps[i:i+8] for i in range(0,len(steps),8)]
    for block, size in zip(attempts, ['mini','nano','mini'], strict=True):
        key = 'openai/gpt-4.1-'+size
        obs = [s['obs'] for s in block]
        require(obs[1]['query']=='gpt-4.1' and obs[2]['model']==obs[3]['id']==key and obs[3]['matched']
                and obs[5]['context'] and obs[5]['stream'] and obs[5]['tools']
                and obs[7]['id']==key and not any(obs[7][k] for k in ('retained','selected','focused','present'))
                and obs[7]['focus']=='BODY','模型目录返回行为有变')
    require(steps[3]['obs']['avg']==steps[19]['obs']['avg']==['0.36','1.44']
            and steps[4]['obs']['rows']==steps[20]['obs']['rows'],'复选后标价不同')
    add('G08','从模型详情返回，3 次都丢失搜索词和键盘焦点',
        '保留检索词和列表位置，返回时将焦点恢复到刚查看的模型。',[
        (True,'只用键盘搜索 gpt-4.1，按顺序选中 mini、nano、mini，3 次均打开对应型号。','键盘录像 · 第 1 至 4、9 至 12、17 至 20 步'),
        (True,'复选 mini 后标识与价格均相同。页面均价为每百万输入 $0.36、输出 $1.44，支持流式和工具调用。','键盘录像 · 第 4 至 6、20 至 22 步'),
        (False,'通过 Model Marketplace 返回后搜索框被清空，原条目不在当前列表，焦点落在 BODY。三轮均需重新查找。','键盘录像 · 第 8、16、24 步')
    ],films=['FIN02'],observations={'keyword':'gpt-4.1','returns':[s[-1]['obs'] for s in attempts]})


def log_cases(add, samples, logs, facts):
    steps = facts['films']['FIN01']['steps']
    empty, match = steps[4:6]
    target = samples['JB02']
    require(empty['empty'] and empty['query']=='JB02' and match['ref']==target['ref']
            and match['matches']==1 and match['ready']-empty['ready']==3215
            and logs['JB02']['success'] and logs['JB02']['retries']=='0'
            and (target['prompt'],target['completion'],D(target['charged']))==(16,3,D('.000009')),
            '空查询与命中查账证据不符')
    # Reopen the serialized handoff. Do not copy the request body into the handoff.
    packet = dict(business='JB02',project='个人测试空间',at=target['at'],ref=target['ref'])
    restored = json.loads(json.dumps(packet))
    hits = [k for k,v in logs.items() if v['ref']==restored['ref']]
    require(hits==['JB02'] and len(set(v['ref'] for v in logs.values()))==8, '交接材料未唯一命中')
    add('G18','换用请求编号后，3.215 秒从空列表找到原记录',
        '在工单中记录业务号到网关请求号的对应关系，同时注明工作区和时区。', [
        (True,'在请求编号筛选框填入业务标签 JB02，列表返回 0 条。','后台录像 · 第 5 步'),
        (True,'改用对应的网关请求编号，3.215 秒后命中 1 条。用时包括修改筛选条件。','后台录像 · 第 5、6 步'),
        (True,'重新读取脱敏交接材料，两轮独立查询都只命中同一摘要，均为 19 token、$0.000009。','JB02 · 首查和本次复查')
    ],live='JB02',films=['FIN01'],observations=packet)
    add('G16','业务号关联到 1 条网关日志，用量和实扣均相符',
        '把请求摘要、项目和 UTC 时间与业务号一起保存。交接表不附提示词、输出或密钥。', [
        (True,'个人测试空间的 JB02 在 8 笔对照中只命中 1 个请求摘要。','脱敏交接表、后台录像 · 第 6 步'),
        (True,'日志命中 GPT-4.1 mini、Azure，正常结束，重试 0 次，未混入其他请求。','JB02 · 第 6 至 9 步'),
        (True,'输入 16、输出 3，共 19 token。计费明细和两次后台读数均为 $0.000009。','JB02 · 用量与费用')
    ],live='JB02',films=['FIN01'],observations=packet)
    fast, slow = samples['JB01'], samples['JB08']
    require(fast['input']['messages']==slow['input']['messages'] and fast['model']==slow['model']
            and (fast['elapsedMs'],slow['elapsedMs'])==(1484,1710)
            and (logs['JB01']['latency'],logs['JB08']['latency'])==(.488,.717)
            and max(samples,key=lambda k:samples[k]['elapsedMs'])=='JB08'
            and logs['JB08']['success'] and logs['JB08']['ttft'] is None,'耗时证据变化')
    add('G17','最慢请求用时 1,710 ms，网关记录 717 ms',
        '把客户端和网关的时钟分列。要进一步归因，需在调用端记录网络分段与首字节时间。', [
        (True,'8 笔同型号请求中 JB08 最慢，两次按编号检索都只命中一次。','JB08 · 后台录像第 22 至 25 步'),
        (True,'同一输入、正常结束。JB01 客户端 1,484 ms、网关 488 ms，JB08 分别为 1,710 ms 和 717 ms。','JB01、JB08 · 客户端计时和日志'),
        (True,'JB08 两个口径相差 993 ms。没有独立首字时间，不能把差值归给模型、排队或网络。两段时长没有相加。','JB08 · 网关耗时与端到端差额')
    ],live='JB01 JB08',films=['FIN01'])


def routing(add, source, facts):
    preset = source['API02']['presetReview']
    calls = {s['id']:s for s in preset['requests'] if s['scope']=='temporary'}
    timing = preset['timing']
    late = [g for g in timing['groups'] if g['oldCount']]
    require(len(calls)==10 and len(preset['configuration'])==5
            and [calls[k].get('provider') for k in ('PS2','PS3','PS4','PS6','PS9','PS10')]
                ==['azure','azure','openai','azure','openai','azure']
            and calls['PS5']['http']==404 and D(calls['PS5']['charged'])==0
            and calls['PS9']['afterSaveSeconds']==2.964 and len(late)==4
            and max(g['stableMs'] for g in late)==23503 and all(e['billMatched'] for e in timing['receipts']),
            '预设实测对照变化')
    add('API02','预设保存后仍走旧线路，6 轮切换有 4 轮复现',
        '同步完成后再提示生效。同步期间标明状态，严格限制生效前拒绝不符合新规则的请求。',[
        (True,'5 组配置重开后一致。允许和排除名单互斥，开启 ZDR 会锁定禁止训练。','预设表单、保存回读'),
        (False,'继承和显式覆盖均正确。改回仅 Azure 后 2.964 秒，PS9 仍走 OpenAI。独立复测最晚从 23.503 秒起连续命中新线路。','PS2 至 PS11、T1 至 T6'),
        (True,'关闭回退且没有合格端点时，PS5 返回 404，0 token，实扣 $0。相同编号按一笔核对。','PS5 · 请求与费用日志')
    ],presetReview=preset)
    directory = facts['directory']
    first,last = directory['samples']
    clip = facts['films']['FIN03']
    a,b,c,d,repeat = clip['cases']
    require(first['candidates']==last['candidates'] and first['at'] < clip['began'] < last['at']
            and all(not s['published']['zdr'] and s['published']['provider']=='OpenAI' for s in (first,last))
            and [n['name'] for n in a['rows']]==['Azure','OpenAI']
            and [{k:v for k,v in n.items() if k!='seq'} for n in a['rows']]
                ==[{k:v for k,v in n.items() if k!='seq'} for n in repeat['rows']],
            '节点对照不一致')
    nodes = []
    for sample in (a,b,c,d):
        mid = sample['model']
        choices = last['candidates'][mid]
        require(len(choices)==len(sample['rows']), '节点计数不一致')
        for observed in sample['rows']:
            node, = [v for v in choices if v['provider_slug']==observed['name'].lower()
                     and v['endpoint_name']==observed['endpoint']]
            require(node['is_zdr'] and observed['region']=='US' and observed['retention']=='Zero retention'
                    and clip['steps'][observed['seq']-1]['obs']['endpoint']==observed['endpoint'], '节点未对应')
            protocols = ['WebSocket'] if 'WebSocket' in sample['protocols'] else ['Chat Completions','Responses']
            nodes.append(dict(observed, **node, model=mid, protocols=protocols,
                              source='https://infron.ai/models/'+mid, projectProof=None))
    require(len(nodes)==6 and all(not n['projectProof'] for n in nodes), '资格清单变化')
    add('ZDR11','同一 OpenAI 端点的 ZDR 标记相反，不能据此承诺零留存',
        '让模型页和目录使用相同的节点数据。上线前按项目、区域、协议和有效期取得书面证明。',[
        (False,'目标语音模型的目录两次都返回 Azure、OpenAI，is_zdr 均为 true。公开 HTML 只列 OpenAI 且标为 No。页面加载后显示两个候选，详情写 Zero retention。','GET /v1/models、公开 HTML、节点录像第 2 和 4 步'),
        (True,'四款模型共 6 个美国区节点，均未提供当前项目的有效授权证明。按规则排除 6 个。','节点明细 · 项目证明'),
        (True,'重新选择目标型号，两个候选的端点和留存说明未变。可承诺清单为 0，仅代表现有证据不能确认资格。','节点录像 · 首次与重新选择')
    ],films=['FIN03'],observations={'nodes':nodes,'comparison':directory})


def client_cases(add, events, samples):
    stream, normal, cut = (samples[k] for k in ('JB02','JB03','JB07'))
    require(stream['input']['messages']==normal['input']['messages']==cut['input']['messages']
            and stream['output']==normal['output']=='693#END' and stream['sse'] and stream['done']
            and stream['finish']=='stop' and cut['finish']=='length'
            and [p['chars'] for p in stream['pieces']]==[3,1,3], '流式响应不符')
    parts, offset = [], 0
    for segment in stream['pieces']:
        end = offset+segment['chars']
        parts.append(stream['output'][offset:end])
        offset = end
    def consume(sequence):
        buffer = []
        for kind, payload in sequence:
            if kind=='text':
                buffer.append(payload)
            if kind=='done':
                return ''.join(buffer), payload=='stop'
        return ''.join(buffer), False
    trace = [('heartbeat','')]+[('text',s) for s in parts]
    broken = consume(trace[:2])
    success = consume(trace+[('done',stream['finish'])])
    require(success==(normal['output'],True) and broken==('693',False) and
            not consume([('text',cut['output']),('done',cut['finish'])])[1], '流式异常对照失效')
    add('G10','三段正文拼接正确，仅正常结束时交付',
        '正文、心跳、结束信号分别处理。遇到 length 或连接中断时保留未交付标记。',[
        (True,'同一输入的整段与流式结果都是 693#END。回放时插入心跳，未追加到正文。','JB02、JB03 · 响应和分段长度'),
        (True,'实际分段长度 3、1、3，stop 后收到 [DONE]。回放首段后断开及真实 length 对照，误报完成 0 次。','JB02、JB07 · 分段与断流回放'),
        (True,'流式请求输入 16、输出 3，两轮日志查询均只命中这一笔 $0.000009。','JB02 · Logs 唯一匹配')
    ],live='JB02 JB03 JB07',films=['FIN01'],observations={'parts':parts,'interruptedReplay':broken})
    committed = [s for s,complete in [broken,success] if complete]
    require(committed==['693#END'], '重复交付')
    add('G12','断流回放只保留首段，恢复后完整答案只交付一次',
        '断线先查询原请求终态及实扣。无法确认时不自动重发，恢复时替换未完成文本。',[
        (True,'对同一实际响应回放两条路径。只收到首段时无结束信号，完整路径收到 stop 和 [DONE]。','JB02 · 完整响应与首段中断对照'),
        (True,'客户端最后可信内容为 693。只收到正文而费用明细尚未到达时，结算金额未知。','JB02 · 第 1 段'),
        (True,'账单回查确认原请求为 $0.000009。回放恢复后仅提交 693#END 一次，未拼接前一段，也未重发请求。','JB02 · 费用日志和恢复回放')
    ],live='JB02',films=['FIN01'],observations={'interruptedReplay':broken,'delivered':committed})
    tools(add, events)
    ranked(add, events)


def tools(add, events):
    # Replay the recorded read-only contract. The gateway round trip used
    # whole tool messages. Split/duplicate events are client-side fault tests.
    args = ['{"sku":','"TX4"}']
    require(all(events[k]['pass'] and all(events[k]['checks'].values()) for k in
                ['T01A','T01B','T02A','T02B','J01','J02','J03','J04']), '结构化响应有变')
    for prefix in ('T01','T02'):
        a,b = events[prefix+'A'],events[prefix+'B']
        require(a['finish']=='tool_calls' and a['textLength']==0 and b['finish']=='stop'
                and b['parent']==a['id'] and b['checks']['结果按标识归位'], '工具调用配对有误')
    received = {}
    fragments = {}
    for i,seq in [(0,0),(1,0),(1,1),(1,1),(0,1)]:
        if i in received:
            continue
        fragments.setdefault(i,{})[seq] = args[seq]
        if seq==1:
            require(json.loads(''.join(fragments[i].values()))=={'sku':'TX4'}, '工具参数缺失')
            received[i] = [17,23][i]
    require(list(received)==[1,0] and received[0]*received[1]==391, '工具执行顺序不符')
    tools = 'T01A T01B T02A T02B'
    add('M04','库存和单价倒序回填后，两种模型均给出 391',
        '按调用标识保存结果，收到结束事件后再解析参数，重复事件按同一标识去重。',[
        (True,'两组实调均取得两个不同标识和完整参数。客户端分段回放只在最后一段解析 TX4。','T01A、T02A · 参数判据与分段回放'),
        (True,'实调按标识倒序回填。客户端回放额外插入 1 个重复结束事件，两个工具各执行 1 次。','两组父子回执、事件去重'),
        (True,'库存 17 件，单价 23，复算总价 391。两轮模型正文都是 17/23/391，未再次请求工具。','T01B、T02B · 回答及终态')
    ],calls=tools,observations={'reverseOrder':list(received),'stock':17,'unitPrice':23,'total':391})
    def decide(params,allowed):
        if not allowed:
            return '拒绝'
        if params!={'sku':'TX4'}:
            return '缺参数'
        return '只读执行'
    decisions = [decide({'sku':'TX4'},True),decide({},True),decide({'sku':'TX4'},False)]
    require(decisions==['只读执行','缺参数','拒绝'],'工具授权分流异常')
    add('F14','两笔空正文都在等待工具，回填后均正常结束',
        '以 tool_calls 和参数完整性区分工具等待与失败。执行前检查授权，保留原调用标识。',[
        (True,'两笔 HTTP 200 的正文长度均为 0，结束原因均为 tool_calls。','T01A、T02A · 原响应'),
        (True,'客户端分别回放合法参数、缺少 sku 和策略拒绝三种情况。只有合法且获准的分支进入执行。','TX4 · 只读工具分流'),
        (True,'各自按原调用标识回填后两笔都以 stop 结束，正文均为 17/23/391。','T01B → T01A、T02B → T02A')
    ],calls=tools,observations={'replay':decisions})
    payload = dict(batch='L-69',lines=[dict(code='K7',count=3),dict(code='T8',count=12)],paid=False)
    def invalid(obj):
        if obj.keys()!=payload.keys():
            return sorted(obj.keys()^payload.keys())[0]
        if type(obj['paid']) is not bool:
            return 'paid'
        return '' if obj==payload else 'lines'
    invalids = [dict(lines=payload['lines'],paid=False),dict(payload,paid='false'),dict(payload,extra=1)]
    submitted = [v for v in [payload,*invalids] if not invalid(v)]
    require([invalid(v) for v in invalids]==['batch','paid','extra'] and submitted==[payload], '模式校验失败')
    add('X01','四份真实响应都符合结构，三类异常回放均被拦截',
        '先校验 JSON 语法，再按严格模式校验类型和字段，失败时记录字段路径并停止写入。',[
        (True,'GPT-4.1 mini 与 Gemini 2.5 Flash Lite 均通过 json_schema 严格嵌套检查，各含一次流式和一次整段响应。','J01 至 J04 · 模式校验'),
        (True,'实际返回均通过逐值比对。批次 L-69，K7 数量 3、T8 数量 12，paid 为布尔值 false。','J01 至 J04 · 字段判据'),
        (True,'对同样结构回放缺 batch、paid 类型错误和新增 extra，三个错误均定位到字段，写入 0 条。','客户端入库校验')
    ],calls='J01 J02 J03 J04',observations={'accepted':submitted,'rejected':[invalid(v) for v in invalids]})


def ranked(add, events):
    selected = 'S01 S02 S03 S04 S05 S06 S07 S08 S09 S11 S12 S13 S14 S15'
    result = {}
    for k in selected.split():
        e = events[k]
        if k in ['S05','S06','S11']:
            require(e['http']==400 and D(e['meteredUsd'])==0,'请求拒绝状态变化')
            continue
        idx, scores = e['rankIndices'], e['scores']
        n = {'S12':1,'S13':1,'S14':3,'S15':3}.get(k,2)
        order = sorted(zip(idx,scores,strict=True),key=lambda t:-t[1])
        top = [i for i,s in order[:n]]
        require(e['http']==200 and top[0]==e['expectedIndex'] and len(set(top))==len(top)==n,
                '原文索引与得分不匹配 '+k)
        result[k] = dict(expected=n,original=idx,sorted=top,matched=idx==top)
    require([k for k,v in result.items() if not v['matched']]==['S01','S02','S07','S12','S14'],
            '重排差异有变')
    add('M09','要求返回前 2 条，默认线路和 DeepInfra 返回 4 条且未降序',
        '按分数降序并按 top_n 截断，始终以原文索引关联。修复前可在客户端排序，保留原始响应。',[
        (False,'原序和反序输入均返回索引 0、1、2、3，最高分实际在索引 2 和 1。','S01、S02 · 原始索引与分数'),
        (True,'用原文编号对照同仓库的两条内容，本地排序两轮都命中蓝色 B17 货架。取前两条，重复引用为 0。','S01、S02 · 降序复算'),
        (False,'指定 DeepInfra 时 top_n 为 1、2、3 都返回 4 项。SiliconFlow 同条件分别返回 1、2、3 项。','S07、S08、S12 至 S15')
    ],calls=selected,observations=result)


def imports(add, events, facts):
    from hashlib import sha256
    measured = facts['observer']
    rows = [dict(ref=e['ref'],at=e['at'],model=e['model'],http=e['http'],
                 amount=int(D(e['meteredUsd'])*10**6),ms=e['elapsedMs']) for e in events.values()]
    raw = json.dumps(sorted(rows,key=lambda r:r['ref']),sort_keys=True)
    stages = measured['steps']
    require(len(rows)==len(set(r['ref'] for r in rows))==92 and
            [s['count'] for s in stages]==[91,92,92] and [s['sent'] for s in stages]==[91,1,92]
            and measured['reopened']==[sha256(raw.encode()).hexdigest()]*2
            and measured['lateRef'] in {r['ref'] for r in rows if r['http']==400}
            and all(set(r)==set(measured['fields']) for r in rows)
            and sum(r['amount'] for r in rows)==stages[-1]['total']==6384,
            '接收端与逐笔复查不一致')
    add('X06','92 条导入全部匹配，逆序重放无重复',
        '按请求摘要去重，并单独对照迟到的错误事件。这里测的是主动导入，接收端为本机独立 HTTP 服务。',[
        (True,'把已核对的网关日志发送到独立 HTTP 进程，接收端写入 SQLite。首批 91 条，补发 1 条。','HTTP 接收端 · 三轮导入'),
        (True,'按请求摘要核对 92/92 条。逆序重放 92 条后仍为 92 行，合计 $0.006384。','新连接重读 · 逐字段摘要'),
        (True,'首批故意漏发 1 条 HTTP 400，补发后缺失 0 条。三批本机收发耗时分别为 '+
            '、'.join(str(s['ms']) for s in stages)+' ms。仅传 6 个字段，不含正文。','导入计时、字段白名单')
    ],observations=measured)
    from datetime import timezone,timedelta
    lo,hi = [datetime(y,m,1,tzinfo=timezone.utc) for y,m in ((2026,12),(2027,1))]
    require(all(lo<=datetime.fromisoformat(r['at'])<hi for r in rows), '账期越界')
    boundaries = [lo,hi-timedelta(microseconds=1),hi]
    count = [sum(a<=t<b for a,b in [(lo,hi),(hi,hi+timedelta(days=31))]) for t in boundaries]
    require(count==[1,1,1] and sum(lo<=t<hi for t in boundaries)==2, '账期重叠')
    add('G36','同一 UTC 账期重开两次，92 行和金额完全相同',
        '交接时保存项目代号与左闭右开的 UTC 账期。支付凭证和请求消耗分开。',[
        (True,'选取同一测试工作区 2026 年 12 月的 92 笔样本。月初计入，次月零点归下月。','月初、月末、次月零点三点对照'),
        (True,'两次独立打开数据库并复算，费用均为 $0.006384，行数均为 92，按微美元整数求和差额为 0。','两次导出内容摘要一致'),
        (True,'仅含请求摘要、时间、模型、HTTP 状态、实扣、耗时。无账户字段或客户正文。','交接字段白名单')
    ],observations=measured)


def usage(add, events, facts):
    selected = 'C11 C12 C13 C21 C22 C23'
    keys = selected.split()
    require(len({facts['features'][k]['prefixHash'] for k in keys})==1
            and [events[k]['cached_tokens'] for k in keys]==[0,3584,3584,0,0,0]
            and events['Q01']['model']==events['C11']['model']
            and not events['Q01']['cached_tokens'],'前缀对照数据不同')
    costs = {}
    for k in keys:
        e = events[k]
        hit, total = e['cached_tokens'],e['prompt_tokens']
        p = e['rates']
        expected = ((total-hit)*D(p['input']) + hit*D(p['cached_input']) +
                    e['completion_tokens']*D(p['output'])) * UNIT
        diff = D(e['meteredUsd'])-expected
        require(e['pass'] and 0<=hit<=total and abs(diff)<=UNIT,'缓存定价异常 '+k)
        costs[k]=dict(hit=hit,input=total,estimate=str(expected),delta=str(diff))
    require([D(events[k]['meteredUsd']) for k in keys]==[D('.000297'),D('.000097'),D('.000097')]+[D('.000408')]*3,
            '缓存费用变化')
    add('X03','重复前缀命中 3,584 个 token，每次少付 $0.000200',
        '以每笔 cached_tokens 为准。不同前缀样本未命中，本次不推断缓存失效时长。',[
        (True,'同一工作区两组各 3 笔，长前缀摘要相同。另用同模型不同输入 Q01 对照，命中量为 0。','C11 至 C23 · 前缀摘要、Q01'),
        (True,'GPT-4.1 nano 的命中量为 0、3,584、3,584，每次输入 3,710，后两次命中率 96.60%。Gemini 三次均为 0。','6 笔独立用量'),
        (True,'nano 从 $0.000297 降到 $0.000097，Gemini 三次均为 $0.000408。分开计算普通输入、缓存输入和输出，六笔误差均小于 $0.000001。','原计费规则和日志实扣')
    ],calls=selected+' Q01',observations=costs)
    vector_ids = 'E01 E02 E03 E05 E06'
    snapshots = {k:facts['features'][k] for k in vector_ids.split()}
    require([s['width'] for s in snapshots.values()]==[1536,3072,1024,256,1024] and
            all(events[k]['pass'] and events[k]['width']==s['width'] and events[k]['vectors']==5
                and max(range(4),key=s['similarities'].__getitem__)==s['topIndex']==2
                for k,s in snapshots.items()),'向量维度或检索结果异常')
    def compatible(index, candidate):
        return (index['model'],index['width'])==(candidate['model'],candidate['width'])
    original = json.dumps(snapshots['E01'])
    require(not compatible(events['E01'],events['E02']) and not compatible(events['E01'],events['E05'])
            and not compatible(events['E03'],events['E06']) and json.loads(original)==snapshots['E01'],
            '索引兼容性测试失败')
    add('M07','1,536 维与 3,072 维不能混用，切换前后都命中第 3 篇',
        '按模型和向量宽度分开建索引。新索引核对成功后再切换，保留可回读的原索引。',[
        (True,'以实测宽度校验本地索引，拒绝 3,072 和 256 维写入 1,536 维配置。同为 1,024 维的不同模型也被分开。','E01 至 E06 · 维度和模型检查'),
        (True,'每批 1 个查询、4 篇文档使用同一模型，均按余弦相似度复算，五组首位都是原文索引 2。','5 个批次的相似度记录'),
        (True,'回读切换前的检索结果，原模型的相似度记录逐项未变，首选仍是蓝色 B17 货架。','E01 → E02 → E01 · 本地检索重放')
    ],calls=vector_ids,observations=snapshots)


def budget_cases(add, source):
    shared = source['G27']['recording']
    def evidence(key, numbers):
        selected = [c for c in source[key]['checks'] if c.get('video')]
        require([c['video']['seq'] for c in selected]==numbers and
                all(c['kind']=='后台复测' and c['video']['task']=='G27'
                    and c['sha256']==shared['recordSha256'] for c in selected),'预算录像未对应 '+key)
        return [c['note'] for c in selected]
    initial, = evidence('G29',[14])
    require('10 改为 9' in initial and '重开仍为 10' in initial and '50%、80%、100%' in initial,'取消后预算异常')
    limit = D(9)
    points = [limit/2-D('.01'),limit/2,limit]
    require([[t for t in (50,80,100) if p*100>=limit*t] for p in points]==[[],[50],[50,80,100]],'预算计算错误')
    add('G29','取消 $9 草稿后，团队月预算仍为 $10',
        '取消后重开同一团队，核对周期和上限。以下为提醒线推演，未触发实际扣款或通知。',[
        (True,'使用原测试团队，核对团队身份、空密钥列表和原有每月 $10 上限。操作未切入生产项目。','团队设置录像 · 第 14 步'),
        (True,'草稿对象为测试团队，周期为月。按 $9 推演，$4.49 低于首条提醒线，$4.50 达到 50%，$9 达上限。','预算档位 50%、80%、100%'),
        (True,'取消后重开仍为 $10，次日再次读取仍为 $10。持久化改动 0 项。','取消记录、团队设置回读')
    ],observations={'source':initial,'draftUsd':9,'points':[str(p) for p in points]},films=['TEAM01'])
    fees, control = evidence('G31',[25,26])
    require('105.35' in fees and '2.35' in fees and '9.80' in control and '未提交订单' in control,
            '支付预览来源变化')
    require(D(100)+D(3)+D('2.35')==D('105.35'),'支付预览合计有误')
    add('G31','获取 $100 额度，结账预览税前共 $105.35',
        '付款前以结账页最终税费为准。报价试算没有提交订单，也没有开通自动充值。',[
        (True,'按量方案以 $100 可用额度作为基数。另以 $9 额度对照，预览为 $9.80。','团队 Billing · 第 25、26 步'),
        (True,'$100 额度对应服务费 $3、支付手续费 $2.35。预览未确定税费，不能按零税费承诺。','付款明细预览'),
        (True,'额度加两项费用得到 $105.35，与预览相差 $0.00。含税总额为 $105.35 加结账税额。','Billing · 第 25 至 28 步')
    ],observations={'preview':fees,'control':control},films=['TEAM01'])


def operations(add, run, facts, samples):
    """Evaluate real dashboard queries and compare them with the assigned incident fixtures."""
    cards, events = facts['fixtures'], run['events']
    desktop = facts['desktop']
    preset = {r['id']:r for r in run['rows']['API02']['presetReview']['requests'] if r['scope']=='temporary'}
    pages = ['FIN04','FIN05']
    films = [facts['films'][k] for k in pages]
    times = []
    for film, size in zip(films, ((390,844),(844,390)), strict=True):
        view, = film['cases']
        steps = film['steps']
        require((view['width'],view['height']) == size and view['same'] and view['items']==desktop['items']
                and len(steps)==22 and all(s['obs']['inView'] for s in steps if s.get('obs'))
                and steps[7]['obs']['col']==15 and steps[7]['label'].endswith('404'), '窄屏与桌面查询不一致')
        times.append(steps[7]['ready'])
    group = [i for i in desktop['items'] if '21:10:15' <= i['time'] < '21:10:23']
    distinct = {r['id']:r for r in group}
    failed = {k for k,v in distinct.items() if v['error']!='-'}
    require(desktop['width']>=1024 and {r['id'] for r in desktop['items']}==preset.keys()
            and all(r['model'] and D(r['usd']).quantize(UNIT)==D(preset[r['id']]['charged'])
                    and (r['error']=='-' if preset[r['id']]['http']==200 else r['error']==str(preset[r['id']]['http']))
                    for r in desktop['items'])
            and [r['id'] for r in group]==['PS5','PS5','PS4','PS3'] and failed=={'PS5'}
            and group[0]==group[1], '窗口、边界或请求的实付不同')
    window, limits = cards['G14']
    selected, = (r for r in window if r[:3]==['11-17 09:00','甲','文本'])
    total,errors,concurrent=map(int,selected[3:])
    require(total-int(limits[0][-1])==errors==4 and concurrent<int(limits[1][-1])
            and '429' in limits[2][-1] and sum(r[1]=='甲' for r in window)==3, '分钟边界样本变化')
    observation = {'zone':'Asia/Shanghai','items':group, 'first404Ms':times,
                   'desktopAt':desktop['at'],'sameIDs':True,'requests':len(distinct),'errors':len(failed)}
    add('G14','同一笔 404 显示两次，按行统计会把 1/3 算成 2/4',
        '日志显示唯一请求数。若同一请求有多条路由明细，放在该请求下展开，并明确标出重试。',[
        (True,'12 月 24 日个人空间，GPT-4.1 mini。北京时间 21:10:15 起至 21:10:23 前，排除前后两笔。','Dashboard → Logs · PS2 至 PS6'),
        (len(group)==len(distinct),'21:10:20 的 PS5 出现两行，编号相同，实扣为零。共 4 行、3 笔，仅 1 笔失败，失败率 33.33%。','两段录像第 7–13 步 · PS5 计费回执'),
        (True,f'在定位好的日志页开始计时，竖屏 {times[0]/1000:.3f} 秒、横屏 {times[1]/1000:.3f} 秒读到 404。翻页返回后，两种视口和桌面的请求集合完全一致。','浏览器模拟手机视口 · 第 6–22 步')
    ],observations=dict(observation,control=f'独立限流样本 09:00 UTC，甲项目 429 共 {errors}/{total}，下个自然分钟恢复。'),
        films=pages)

    text = ' '.join(v[0] for v in cards['T10'][0])
    import re
    timeline = [int(x.replace(',','')) for x in re.findall(r'([\d,]+) ms',text)]
    intervals = [b-a for a,b in zip(timeline,timeline[1:])]
    stream, full = samples['JB02'], samples['JB03']
    first = min(p['ms'] for p in stream['pieces'] if p.get('chars'))
    require(timeline==[0,80,150,1500,1650] and min(intervals)>=0
            and stream['stream'] and not full['stream'] and stream['done']
            and stream['input']['messages']==full['input']['messages']
            and stream['output']==full['output']==stream['expected']
            and stream['headersMs']<=first<=stream['elapsedMs']
            and stream['provider']==full['provider'], '响应时序或输入发生变化')
    add('T10','样本首段在 1,500 ms 到达，客户端又等了 150 ms 才绘制',
        '分别埋点响应头、首段非空文字、界面首次绘制和完成事件。网关耗时采用独立时钟。',[
        (True,'回放时 80 ms 收到响应头、150 ms 收到心跳，两者均无正文。首段有效文本在 1,500 ms。','客户端时序样本 · 提交为零点'),
        (True,'1,650 ms 首次绘制，减去 1,500 ms 为 150 ms。四段耗时都非负。','时序样本 · 首次可见与首段之差'),
        (True,f"真实流式请求在 {stream['headersMs']} ms 收到响应头、{first} ms 收到正文、{stream['elapsedMs']} ms 结束。整段对照 {full['elapsedMs']} ms。实调未拆分网络与排队时间。",'JB02、JB03 · 同一输入，两份后台回执')
    ],live='JB02 JB03',films=['FIN01'],observations={'timelineMs':timeline,'intervalsMs':intervals,
        'gatewayTTFT':facts['logs']['JB02']['ttft'],'firstContentMs':first})

    settlements = cards['F18'][0]
    amounts = [D(x) for x in re.findall(r'\$([0-9.]+)',' '.join(a[0] for a in settlements))]
    a,b = (events[k] for k in ('U01','U02'))
    require(amounts==[D('.02'),D('.02'),D('.01')] and '内部回退' in settlements[0][0] and '暂扣' in settlements[1][0]
            and a['ref']!=b['ref'] and a['model']==b['model'] and a['providerSeen']!=b['providerSeen']
            and all(run['dashboardRetry']['logs'][k]['retries']=='0' for k in ('U01','U02'))
            and D(a['meteredUsd'])+D(b['meteredUsd'])==D('.000018'), '结算分组不一致')
    add('F18','两笔提交各结算一次，同号重复展示的 404 未扣费',
        '以客户端提交号和网关请求号对账。结算后仍有差额时，携带两份脱敏回执和收费时间交账务支持。',[
        (True,'两笔真实提交的请求摘要不同，各自重试 0 次。另查 PS5，两个 404 行对应同一个编号。','U01、U02 与手机录屏第 7–13 步'),
        (True,'账务样本首笔含一次内部回退，结算仍计一次。两笔各 $0.02，合计 $0.04。暂扣 $0.01 不计入结算。','业务单 A · 已结算和暂扣分组'),
        (True,'样本较单次提交多 $0.02。真实对照的 Azure、OpenAI 两笔共 $0.000018，与逐笔后台金额差 $0。PS5 为 $0。','U01、U02 的用量和价格、PS5 回执')
    ],calls='U01 U02',films=pages,observations={'sampleUsd':[str(a) for a in amounts],
        'settled':str(sum(amounts[:2])),'duplicateRows':group[:2]})


    periods = cards['G33'][-1]
    prior = {r[1]:list(map(D,r[2:])) for r in periods if r[0]=='11-03 至 11-10'}
    recent = {r[1]:list(map(D,r[2:])) for r in periods if r[0]=='11-10 至 11-17'}
    require(prior.keys()==recent.keys()=={'甲','乙'}, '预算周期或项目不同')
    def total(rows):
        return sum(qty*rate+adjust for qty,rate,adjust in rows.values())
    volume = sum((recent[k][0]-p[0])*p[1] for k,p in prior.items())
    price = sum(recent[k][0]*(recent[k][1]-p[1]) for k,p in prior.items())
    adjust = sum(recent[k][2]-p[2] for k,p in prior.items())
    ledger = {}
    for key, event in events.items():
        ledger.setdefault(event['model'],[]).append(key)
    sums = {model:sum(D(facts['receipts'][k]['billed']) for k in keys) for model,keys in ledger.items()}
    lead = max(sums,key=sums.get)
    require([total(prior),total(recent),volume,price,adjust]==[30,47,10,5,2]
            and total(recent)-total(prior)==volume+price+adjust and len(sums)==14
            and len(ledger[lead])==14 and sums[lead]==D('.001615') and sum(sums.values())==D('.006384'),
            '账期分解或实际消费不同')
    add('G33','账期样本多出 $17，量差 $10、价差 $5、调整项 $2',
        '对调整项单独查交易凭证。当前实调批次只用于验证分组和回执金额，不推断真实周环比。',[
        (True,'按 UTC 零点分界，11 月 3 日到 10 日、10 日到 17 日均为左闭右开 7 天，两个项目分别汇总，共 $30 和 $47。','周费用样本 · 两组美元账单'),
        (True,'甲增加 50 份，单价 $0.20。乙仍为 50 份，单价从 $0.20 涨到 $0.30。加上 $2 调整后差额为 $0。','费用样本 · 按项目固定单价和数量'),
        (True,f'样本 $2 调整缺少原因凭证。真实批次 92 笔共 $0.006384，14 个模型中 {lead} 最高，14 笔合计 $0.001615。','后台逐笔回读 · 点击查看最大分组的 14 笔回执')
    ],calls=' '.join(ledger[lead]),observations={'weeklySample':periods,'actualBatchUsd':{k:str(v) for k,v in sums.items()}})


def integrations(add, run, facts):
    """Use SDK captures for client transformations, gateway receipts for model behaviour."""
    events = run['events']
    controls = facts['clients']
    def tested(key, group):
        rows = [events[k] for k in group.split()]
        require(all(e['http']==200 and e['pass'] and e['checks'] and all(e['checks'].values()) for e in rows)
                and controls[key]['checks']==[True]*3, '客户端或回执校验失败 '+key)
        return rows,controls[key]['evidence']

    ids = 'P01 P02 P03 P04'
    rows,proof = tested('M01',ids)
    require(proof['references']==[0,0,1,1] and proof['visibleMatch'] and proof['ends']==['stop','completed','incomplete']
            and proof['roles']==['system','user','assistant','user']
            and [e['route'] for e in rows]==['chat/completions']*2+['responses']*2
            and [e['finish'] for e in rows]==['stop']*2+['completed']*2
            and [e['streaming'] for e in rows]==[False,True]*2
            and [e['log_completion_tokens'] for e in rows]==[4,4,5,5]
            and all(e['returnedModel']=='openai/gpt-4.1-mini' and e['checks']['保留编号并应用更正']
                    and e['log_prompt_tokens']==61 for e in rows), '迁移回执变化')
    add('M01','Chat 与 Responses 的普通、流式请求都返回「761-星期六」',
        '按原顺序传入历史。只有结束原因为 stop 或状态为 completed 时才交付最终回答。',[
        (True,'两种 SDK 序列化后都保留系统、用户、助手、用户的顺序。移除上一轮后编号各为 0 份，恢复后各为 1 份。','客户端回放 · 7 次本机 SDK 请求'),
        (True,'实调保留仓库 761，把星期四改为星期六。4 次均精确返回新日期。后台输入均 61 个 token，Chat 输出 4 个，Responses 输出 5 个。','P01 至 P04 · GPT-4.1 mini'),
        (True,'实调为两次 stop、两次 completed。附加 SDK 短回执含正文，但状态为 incomplete，客户端拒绝将其作为成功。','实际终态与本地输出上限对照')
    ],calls=ids,observations=proof)

    ids = 'L11 L12 L21 L22'
    rows,proof = tested('A14',ids)
    require(proof['multipart'] and proof['idsAligned'] and proof['states']==['complete','complete']
            and proof['system_positions']==['message','top-level']
            and [e['route'] for e in rows]==['chat/completions','messages']*2
            and len({e['model'] for e in rows})==2 and all(e['checks']['跨消息保留工具结果'] for e in rows)
            and [e['log_prompt_tokens']+e['log_completion_tokens'] for e in rows]==[59,59,37,37],
            'LangChain 历史映射变化')
    add('A14','LangChain 切换两种协议，两个模型的 4 次实调都读到库存 184',
        '迁移时保留工具调用标识和原始类型。历史结果已存在时直接引用，避免再次执行工具。',[
        (True,'同一条系统指令在 Chat 中是独立的 system 消息，在 Messages 中是顶层 system。用户正文保持原样。','本地 LangChain 适配器 · 请求体'),
        (True,'SKU 7 在两端都是整数。单段、两段库存结果均与原工具标识匹配，回放新增工具调用 0 次。','两种协议各比较 2 份序列化历史'),
        (True,'stop 与 end_turn 都映射为完成。实调 GPT-4.1 mini 每次 59 个 token，Gemini Flash Lite 每次 37 个，均返回 184。','L11、L12、L21、L22 · 后台用量及返回判据')
    ],calls=ids,observations=proof)

    ids = 'C11 C12 C13 C21 C22 C23'
    rows,proof = tested('M05',ids)
    limit = proof['window']-proof['reserved']
    threshold = {str(n):n<=limit for n in (7167,7168,7169)}
    require(list(threshold.values())==[True,True,False] and proof['input']-limit==432
            and proof['overhead']==64 and proof['after']==limit-64 and proof['blocked']
            and [e['prompt_tokens'] for e in rows]==[3710]*3+[5086]*3
            and all(e['prompt_tokens']==e['log_prompt_tokens'] and e['checks']['正确定位指定行']
                    and e['prompt_tokens']+e['outputLimit']<=facts['contexts'][e['model']] for e in rows),
            '窗口与输入计数不符')
    add('M05','8,192 窗口样本须压缩 496 个 token，系统和末轮请求均保留',
        '按目标模型重算输入量，预留工具和输出空间。受保护消息本身超限时停止发送。',[
        (True,'本地上限 8,192，输出留 1,024。7,600 输入先超 432，加 64 个工具 token 后需要移除 496。','窗口样本 · 输入、输出与工具开销'),
        (True,'仅裁旧历史，保留系统 160、末轮请求 340，剩余输入 7,104。两款真实模型共 6 笔都准确定位指定行。','客户端裁剪检查与 C11 至 C23 回执'),
        (True,'本地 7,167 和 7,168 放行，7,169 拦截。实调两款模型的输入分别为 3,710、5,086，与后台相差 0。8,192 是应用限额，实调未触及模型上限。','本地准入边界 · 实际模型目录与输入用量')
    ],calls=ids,observations={'threshold':threshold,'modelContext':facts['contexts'],'control':proof})

    ids = 'S05 S06 S11'
    proof = controls['T12']['evidence']
    draft = json.loads(json.dumps(proof['draft']))
    require(set(draft)=={'adapter','elapsedMs','stream','batch'} and draft['stream'] and draft['batch']
            and proof['before']==proof['replayed']=='conflict(stream,batch)' and proof['corrected']=='ok'
            and all(events[k]['http']==400 and D(events[k]['meteredUsd'])==0
                and run['dashboardRetry']['logs'][k]['unsupported']
                and run['dashboardRetry']['logs'][k]['retries']=='5' for k in ids.split()),
            '最小复现与脱敏检查变化')
    add('T12','删除身份、认证、地址和正文后，仍能复现同一参数冲突',
        '适配器冲突交客户端维护人。上游字段不兼容时，通过 Infron 支持渠道仅提交脱敏编号、时间、模型和出错字段。',[
        (True,'客户端示例的 stream 与 batch 同时开启触发冲突。另核对 3 笔真实重排错误，均为上游不支持 queries 的 HTTP 400。','示例适配器与 S05、S06、S11 · 两类独立错误'),
        (True,'本地移除 4 类敏感信息，只保留适配器名、耗时、stream、batch。无账号回放前后冲突类别和字段相同。','本地复现包 · 允许字段复扫'),
        (True,'客户端维护人只需将 batch 改为 false，回放即通过。真实重排错误均重试 5 次、计费 $0，交接材料只引用脱敏摘要。','本地单变量对照及 3 份日志')
    ],calls=ids,observations=proof)


    ids = 'J01 J02 J03 J04'
    rows,proof = tested('M03',ids)
    require(proof['syntaxValid']==3 and proof['accepted']==1
            and [e['field'] for e in proof['manualReview']]==['callback','extra']
            and all(e['finish']=='stop' and e['checks']['符合严格嵌套结构']
                    and run['dashboardRetry']['logs'][e['id']]['retries']=='0' for e in rows),
            '严格结构输出核对不一致')
    add('M03','3 份 JSON 都能解析，字段校验只允许 1 份写入',
        '用独立的 JSON Schema 校验器检查类型、必需字段和多余字段。合法空日期保留为 null。',[
        (True,'本地解析 3 份工单均成功，模式校验只通过 1 份。独立实调的两款模型在整段、流式模式下均输出合规嵌套订单。','工单回放与 J01 至 J04'),
        (True,'第 2 份将布尔值写成字符串，第 3 份多出字段。两份都被写入前校验拦截。','JSON Schema 2020-12 · type、additionalProperties'),
        (True,'错误字段是 callback、extra。保留的工单数量为整数 3，回访为 true，日期为 null。4 笔实调均 stop，重试 0 次。','本地入库列表与后台结束原因')
    ],calls=ids,observations=proof)

    ids = 'D01A D01B'
    first,second=(events[k] for k in ids.split())
    trace,=facts['fixtures']['T09'][0]
    nodes=trace[0].split(' → ')
    attempts=[n for n in nodes if '模型尝试' in n]
    charges=sum(D(events[k]['meteredUsd']) for k in ids.split())
    require(len(nodes)==len(set(nodes))==5 and len(attempts)==2 and nodes[-1]=='工具一次'
            and [s[-3:] for s in attempts]==['503','200'] and first['ref']!=second['ref']
            and first['checks']['只请求指定工具'] and second['checks']['未重复调用']
            and charges==D('.000062') and all(run['dashboardRetry']['logs'][k]['retries']=='0' for k in ids.split()),
            '工具链路或成本与原始事件不符')
    add('T09','一次操作可以经过两次模型尝试，工具仍只执行一次',
        '用业务操作号归组，网关请求、上游尝试和工具执行分别编号。按有结算凭证的请求计费。',[
        (True,'交接样本只有 1 个根操作，依次关联检索、模型和工具。两次尝试均归同一模型节点，没有孤立事件。','操作甲 · 顺序轨迹与父节点'),
        (True,'样本同一模型先 503 再 200，工具执行 1 次。实际 Responses 对照先请求一次工具，回填后未重复调用。','操作甲对照 D01A、D01B'),
        (True,'两笔真实请求各自重试 0 次，分别实扣 $0.000032 和 $0.000030。两笔合计 $0.000062。样本的两次尝试不参与收费计算。','按两个独立请求编号复核结算记录')
    ],calls=ids,observations={'sample':nodes,'actualUsd':str(charges)})

    copy=facts['connection']
    require(copy['changed']==['服务地址','凭据','模型'] and copy['missingSent']==0
            and copy['identical'] and copy['removed'] and copy['payload']=={'text':'761 Saturday','finish':'stop'}
            and [e['http'] for e in copy['receiver']]==[200,200,401,403,200,200]
            and [e['path'] for e in copy['receiver']]==['/before']+['/test']*4+['/before'],
            '配置恢复或接收端观测异常')
    add('G05','切换测试副本后再恢复，原文件逐字节一致',
        '只替换副本的地址、引用和模型。加载不到引用时在本机停止，恢复后重启并核对同一输入。',[
        (True,'用临时目录和本地 HTTP 接收器，每次用独立进程读取配置。原路径和测试路径分别记录，未改线上配置。','本机进程与两条接收路径'),
        (True,'只改地址、凭据占位引用、模型 3 项。保留 15 秒超时和原响应字段。缺少引用时接收器新增 0 条请求。','配置差异与接收器计数'),
        (True,'切回后文件逐字节相同，改期输入仍返回 761 和星期六，终态 stop。副本已删除。另查真实网关同题回执，编号与日期一致。','本机恢复对照、P01 实调')
    ],calls='P01',observations=copy)
    add('G06','引用缺失、本机认证失败和项目拒绝能分别定位',
        '引用未加载先检查服务配置与重启时间。401 查身份绑定，403 查目标项目授权。保留引用名即可。',[
        (True,'脱敏工单在 09:00:01 启动时引用未解析。副本删除引用后，在发起 HTTP 前停止。','启动记录与本机接收器计数'),
        (True,'本地接收器按样本分别返回 401（未识别身份）和 403（项目不允许）。各收到 1 次，没有自动重试。','两种拒绝均为本机故障回放'),
        (True,'修正引用并重启后，原输入返回 200。独立的 Infron 成功样本 P01 有唯一回执，模型与用量均能匹配。','副本恢复步骤、P01 回执')
    ],calls='P01',observations=copy)


def doc_search(add, run, facts):
    """Separate the observed search failure from any hypothesis about field rewriting."""
    trial=facts['films']['FIN06']
    corpus=facts['search']
    ids='S05 S06 S11'
    queries=["argument 'queries' is not supported",'upstream_error']
    require(corpus['count']==127 and corpus['matches']=={term:[] for term in queries}
            and corpus['wireField']=='query' and not corpus['fixtureBefore'] and corpus['fixtureAfter']
            and all(row['ref']==run['events'][key]['ref'] and row['http']==400
                and row['err_type']==queries[1] and str(row['err_code'])=='400'
                and run['dashboardRetry']['logs'][key]['unsupported']
                for key,row in corpus['events'].items()) and set(corpus['events'])==set(ids.split()),
            '检索词、文档内容或原始请求变化')
    require(len(trial['cases'])==2 and len(trial['steps'])==35, '两轮搜索未完成')
    for attempt in trial['cases']:
        require([attempt[k]['q'] for k in ('phrase','code')]==queries and not attempt['code']['pages']
                and attempt['phrase']['pages'][0].startswith('/docs/support/contact-us')
                and attempt['contact']['support'] and attempt['index']==4 and attempt['common']['http400']
                and attempt['field']['pages'][1].endswith('embedding#reranker-quickstart')
                and all(attempt[k]['query'] and not attempt[k]['plural'] for k in ('sample','spec'))
                and not any(attempt[k]['error'] or attempt[k]['kind'] for k in ('contact','sample','spec','common')),
                '检索排名或接口说明发生变化')
    add('T08','重排报错指向 queries，文档只写 query，未找到针对该错误的修复说明',
        '在重排指南补充这类 400 的排查步骤。先对照客户端原始字段和上游日志，再凭请求编号联系技术支持。',[
        (True,'两轮均从文档首页开始。点击搜索框、输入报错短语、打开首项，共 3 步到达技术支持。另用 2 步查 upstream_error，0 条结果。','文档实录 · 第 1–6、19–24 步'),
        (False,'搜 400 时，第 5 项兼容接口说明只给出通用原因。搜 queries 时，第 2 项重排示例用的是 query。127 页存档中未精确匹配错误原文或类型。','第 7–17、25–35 步 · 公开文档快照'),
        (True,'本地样本改成 query 后通过字段检查。3 笔真实请求本来就用 query，上游却报不支持 queries。可从 Contact Us 的 Technical Support 升级，字段变化位置无法仅凭这些回执判定。','S05、S06、S11 · 对照原请求和后台错误')
    ],calls=ids,films=['FIN06'],observations=corpus,
       references=[['重排示例','https://infron.ai/docs/overview/quickstart/embedding#reranker-quickstart'],
                   ['400 说明','https://infron.ai/docs/llm-apis/openai-compatible-api/overview#common-error-codes'],
                   ['技术支持','https://infron.ai/docs/support/contact-us#technical-support']])

