"""Dispatch only probes belonging to the chosen Infron question.

Loaded in the single-use worker after an up-to-date catalogue, balance and
per-run spending ceiling have been installed. No batch entry point is run.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from gateway_bench.question_bank import matrix

ARITHMETIC = '只回答一个数字。计算 21 乘以 33。'
POLICY = dict(zdr=True, data_collection='deny', allow_fallbacks=False, order=['azure'])


def dependencies(calls):
    selected = set(calls)
    # Some speech tests require freshly synthesized source segments.
    for code in ('H32','H42','H52'):
        if code in selected:
            selected.update({'H31',code[:2]+'1'})
    for code in calls:
        if code.endswith(('A','B')) and code[0] in 'DT':
            selected.update({code[:-1]+'A',code[:-1]+'B'})
        if code.endswith('Q'):
            selected.add(code[:-1])
    return sorted(selected)


def text_test(probe, key, task):
    if key.startswith('A'):
        options = ({},{'temperature':0},{'temperature':0,'top_p':1},
                   {'temperature':0,'top_p':1,'stop':['#']})[int(key[1:])-1]
        body = probe.chat('请完全照抄下面这串编号，不要解释，不要加引号。\n693#END',48,
                          provider={'order':['azure'],'allow_fallbacks':False},**options)
        def judge(t,obj,row):
            row['control'] = options
            return {'控制条件与正文一致':t==('693' if 'stop' in options else '693#END'),
                    '正常结束':row.get('finish')=='stop','返回用量':row.get('total_tokens',0)>0}
        return probe.test(key,task,'参数递增对照',probe.MINI,body,judge)
    providers = probe.items[probe.MINI]['providers']
    assert providers and all(p.get('is_zdr') is True and p.get('data_collection_policy')=='deny' for p in providers)
    policy = POLICY if key=='Z01' else next(row['preferences'] for row in matrix() if row['id'][1:]==key[1:])
    def strict(t,obj,row):
        allowed = policy.get('order') or [p['provider_slug'] for p in providers]
        return {'结果为 693':t=='693','正常结束':row.get('finish')=='stop',
                '返回线路与目录一致':row.get('providerSeen') in allowed,
                '用量正确':row.get('total_tokens',-1)==row.get('prompt_tokens',0)+row.get('completion_tokens',0)}
    options = {} if key=='Z01' else {'temperature':0}
    probe.test(key,task,'文本隐私路由',probe.MINI,probe.chat(ARITHMETIC,128,provider=policy,**options),strict)


def execute(plan):
    import live
    from live import MINI, NANO, GEM, CHAT
    import batch as probes
    task = plan['id']
    ids = dependencies(plan['calls'])
    clips = {}
    for key in ids:
        path = live.events/(key+'.json')
        if path.exists():  # produced by a paired probe
            continue
        kind, n = key[0], int(key[1:3])
        if kind in 'AXZ':
            text_test(live,key,task)
        elif kind=='Q':
            probes.order(key,task,n in (2,3),{4:MINI,5:GEM}.get(n,NANO),3 if n==2 else 80)
        elif kind=='C':
            probes.cache(key,[NANO,GEM][n//10-1],n%10-1)
        elif kind=='R':
            live.greeting(key,'openai/gpt-5-nano',True,[64,512,512,2048][n-1],n==3)
        elif kind=='P':
            probes.paired(key,MINI,[CHAT,'responses','messages'][(n-1)//2],n%2==0)
        elif kind=='U':
            probes.fixed(key,['azure','openai'][n-1])
        elif kind=='J':
            probes.form(key,[MINI,GEM][(n-1)//2],n%2==0)
        elif kind=='T' and key.endswith('A'):
            probes.tools(key[:-1],[MINI,GEM][n-1])
        elif kind=='E' and len(key)==3:
            model = {1:'openai/text-embedding-3-small',2:'openai/text-embedding-3-large',
                     3:'qwen/qwen3-embedding-0.6b',5:'openai/text-embedding-3-small',6:'openai/text-embedding-3-large'}[n]
            probes.embed(key,model,{5:256,6:1024}.get(n),{1:NANO,3:GEM}.get(n) if key+'Q' in ids else None)
        elif kind=='S':
            model = 'qwen/qwen3-reranker-0.6b'
            if n<=6:
                probes.rerank(key,[model,'jina/jina-reranker-v2-base-multilingual','voyage/voyage-rerank-2.5-lite'][(n-1)//2],n%2==0)
            elif n<=9:
                probes.rerank(key,model,False,['deepinfra','siliconflow','primeintellect'][n-7])
            elif n==11:
                probes.rerank(key,'voyage/voyage-rerank-2.5',False)
            else:
                probes.rerank(key,model,False,['deepinfra','siliconflow'][n%2],1 if n<14 else 3)
        elif kind=='V':
            media = ['image','pdf','video'][n//10-1]
            _,label,body,judge,_ = probes.fixture(media)
            models = [MINI,GEM] if media=='image' else [GEM,'google/gemini-2.5-flash']
            live.test(key,task,label,models[n%10-1],body,judge,group='多模态理解')
        elif kind=='H':
            if n in (31,41,51):
                clips[n] = probes.audio(key,'Blue shelf seven.' if n==31 else 'Red box nine.')
            elif n in (32,42,52):
                data,seconds = clips[n-1]
                probes.audio(key,prior=(data,seconds,0 if n==32 else clips[31][1],key[:2]+'1'))
            else:
                sample = 'pauses' if n==64 else 'reference'
                file = live.lab.parent/'faq-recheck'/'private'/(sample+'.mp3')
                duration = float(subprocess.check_output(['ffprobe','-v','error','-show_entries',
                    'format=duration','-of','csv=p=0',str(file)]))
                probes.audio(key,prior=(file.read_bytes(),duration,0,'local-red'))
        elif kind=='D' and key.endswith('A'):
            import clients
            clients.tool(key[:-1],['responses','messages'][n-1])
        elif kind=='L':
            import clients
            clients.chain(key,[MINI,GEM][n//10-1],[CHAT,'messages'][n%10-1])
        else:
            raise RuntimeError('missing probe or interrupted pair')
        assert path.is_file()
    events = live.all_events()
    assert {event['id'] for event in events}==set(ids)
    assert all(event.get('billMatched') and event.get('ref') for event in events)
    return events

