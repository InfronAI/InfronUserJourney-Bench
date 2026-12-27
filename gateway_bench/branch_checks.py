"""Recompute extra checks using recorded receipts, dashboard fields and isolated fixtures."""
from decimal import Decimal
from .protocol import require


def capacity(samples):
    """Compare three isolated minute windows. Arrivals are queued for 12 synthetic slots."""
    states=[]
    for n in samples:
        slots=[0]*12
        waits=[]
        for _ in range(min(n,100)):
            wait=min(slots)
            waits.append(wait)
            slots[slots.index(wait)]+=1000
        states.append(dict(offered=n,admitted=len(waits),throttled=n-len(waits),
                           queued=sum(w>0 for w in waits),firstTextMs=waits[0]+250,
                           p95Ms=sorted(w+1000 for w in waits)[(95*len(waits)-1)//100],
                           successPct=round(100*len(waits)/n,2)))
    return states


def context_budget(data):
    """Exercise both boundaries with and without the optional tool schema."""
    result=[]
    for tools in (0,data['overhead']):
        available=data['window']-data['reserved']-tools
        for size in (available-1,available,available+1):
            used=size+tools+data['reserved']
            result.append(dict(input=size,toolOverhead=tools,reserved=data['reserved'],
                               total=used,admit=used<=data['window']))
    return result


def evaluate(live, study):
    calls={x['id']:x for x in live['rows']}
    cases={x['id']:x['diagnostics'] for x in study['rows']}
    extra={}
    def add(tid,scope,ids,values,note):
        require(all(tid in calls[k]['tasks'] and calls[k]['billing']['matched'] and
                    calls[k]['billing']['meteredUsd']==calls[k]['costUsd'] for k in ids),
                '扩展对照缺少关联日志 '+tid)
        extra[tid]=dict(scope=scope,calls=ids,values=values,note=note)

    observed=capacity([60,99,100,101,130])
    require([r['throttled'] for r in observed]==[0,0,0,1,30] and
            all(r['admitted']+r['throttled']==r['offered'] for r in observed),'容量边界检查失败')
    add('G15','本地模拟',[],observed,
        '模拟同时到达、每分钟 100 次、并发 12、每次占用 1 秒。60、99、100、101、130 次分别拒绝 0、0、0、1、30 次。延迟来自虚拟时钟，未对平台施压。')

    ctx=cases['M05']['local']['proof']['evidence']
    boundary=context_budget(ctx)
    require(ctx['window']==8192 and ctx['reserved']==1024 and ctx['overhead']==64 and
            [x['input'] for x in boundary]==[7167,7168,7169,7103,7104,7105] and
            [x['admit'] for x in boundary]==[True,True,False]*2 and ctx['after']==7104,
            '上下文预算判据不符')
    add('M05','本地模拟',[],boundary,
        '窗口 8192，预留输出 1024。加入工具后输入上限从 7168 降至 7104。两个上限的前一位、等值及后一位共 6 个边界均符合预期，未发送超长请求。')

    keys=['Q01','Q03']
    a,b=[calls[k] for k in keys]
    require(all(a[k]==b[k] for k in ('answer','model','providerSeen','outputLimit','prompt_tokens'))
            and not a['streaming'] and b['streaming'],'普通与流式样本不一致')
    values=[]
    for key in keys:
        r=calls[key]
        lookup=cases['G17']['measurements']['lookups'][key]
        f=lookup['fields']
        require(f['Model']==r['model'] and Decimal(lookup['fee'])==Decimal(r['costUsd'])
                and r['headersMs']<=r['textMs']<=r['elapsedMs'],'时延回执不符')
        def milliseconds(name):
            require(f[name].endswith('s'),'时间单位错误')
            return int(Decimal(f[name][:-1])*1000)
        values.append(dict(id=key,headersMs=r['headersMs'],firstTextMs=r['textMs'],
                           elapsedMs=r['elapsedMs'],dashboardFirstTokenMs=milliseconds('TTFT'),
                           dashboardLatencyMs=milliseconds('Latency')))
    add('G17','请求与控制台',keys,values,
        f"Q01、Q03 同模型同输入。普通响应客户端总时长 {values[0]['elapsedMs']} 毫秒，后台 {values[0]['dashboardLatencyMs']} 毫秒。"
        f"流式首段正文 {values[1]['firstTextMs']} 毫秒，后台首个 token 为 {values[1]['dashboardFirstTokenMs']} 毫秒。计时起点不同，无法拆分网络和排队耗时。")

    ids=['R01','R02','R03','R04']
    items=[calls[k] for k in ids]
    require(len({(x['model'],x['prompt_tokens'],x['providerSeen']) for x in items})==1 and
            [x['outputLimit'] for x in items]==[64,512,512,2048] and
            [x['effort'] for x in items]==['default','default','minimal','default'],
            '推理对照需要固定模型和输入')
    values=[]
    for i,r in enumerate(items):
        require(r['http']==200 and r['streaming'] and r['finish']==('length' if i<2 else 'stop')
                and r['pass']==(i>=2)==bool(r['textLength'])==bool(r.get('textMs'))
                and r['prompt_tokens']+r['completion_tokens']==r['total_tokens']
                and r['billing']['output']==r['completion_tokens'],'推理预算判据不符')
        values.append({k:r.get(k) for k in ('id','outputLimit','effort','finish','textLength','textMs',
                      'reasoning_tokens','completion_tokens','costUsd')})
    add('M02','请求与计费日志',ids,values,
        f"同一预约工单默认推理在 64 和 512 上限都没有正文。只调低 512 档推理强度后首段正文用时 {values[2]['textMs']} 毫秒，"
        f"默认推理提高到 2048 后为 {values[3]['textMs']} 毫秒。未替代原题的算术用例。")
    return extra
