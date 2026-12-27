"""Join reviewed browser runs by frozen task, actor and environment, never by title."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import re

from live_scenarios.portal import available, save_file
from .dataset import add_recordings, ensure, evaluate, index, specification
from .protocol import fingerprint
from .portable import shared_suite


def load(root,name):
    ensure(available(root,name),'缺少已核准文件 '+name)
    return json.loads((root/name).read_text(encoding='utf-8'))


def save(root,name,data):
    save_file(root/name,json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')


def check_decision(t,judgment,frames):
    refs=judgment['results']
    ensure(len(refs)==len(t['criteria']),t['id']+' 条件数不符')
    ensure(all(n is None or type(n) is int and 0<abs(n)<=frames for n in refs),t['id']+' 条件引用无效')
    outcome=judgment.get('outcome',t['outcome'])
    reason=judgment.get('blocked_reason')
    ensure(bool(reason)==(outcome=='blocked'),t['id']+' 必须说明受阻原因')
    observed=[None if n is None else n>0 for n in refs]
    result=evaluate(observed,t.get('essential',[]),detour=outcome=='detour',blocked=bool(reason))
    ensure(result==outcome,t['id']+' 条件与判定不符')
    ensure(all(x is not None for x in refs) or reason or judgment.get('confound'),t['id']+' 缺少未核对原因')
    ensure(judgment['review'].strip(),t['id']+' 缺少现场观察')
    return result


def evidence(site,web,t):
    sid=t['id']
    data=load(site,'screens/'+sid+'.json')
    ensure(len(data)==len(t['movie']['steps']),'缺少分步画面')
    for i,(s,op) in enumerate(zip(data,t['movie']['steps']),1):
        ensure(s['id']==f'{sid}-{i:02}' and s['action']==op['label'] and s['path']==op['path']
               and s['note']==op['result'] and op['visible']<=s['frame_ms']<=op['until'], '画面与动作不符')
        digest=s['sha256']
        ensure(re.fullmatch('[0-9a-f]{64}',digest),'非法附件摘要')
        name='screens/'+digest+'.jpg'
        ensure(available(site,name),'步骤图缺失')
        raw=(site/name).read_bytes()
        ensure(sha256(raw).hexdigest()==digest,'步骤图校验失败')
        if not available(web,name) or (web/name).read_bytes()!=raw:
            save_file(web/name,raw)
    return data


def product_view(base,root,out):
    site,web=root/'openrouter',out/'openrouter'
    reviews=load(site,'reviews.json')
    spec=specification(base)
    ensure(set(reviews)<=set(index(spec['tasks'])),'出现未知题目')
    obj={**spec,'product':'OpenRouter','origin':'https://openrouter.ai','revision':'0.9',
         'scenarios':[{**s,'probes':[]} for s in base['scenarios']],'probes':[],
         'issues':[],'levels':base['levels'],'outcomes':{**base['outcomes'],'pending':'待测'}}
    # Select only the takes that have been reviewed, never expose the staging directory.
    chosen=[t for t in obj['tasks'] if t['id'] in reviews and not reviews[t['id']].get('no_video')]
    add_recordings(web,site/'records',chosen)
    refs=set()
    for t in obj['tasks']:
        sid=t['id']
        r=reviews.get(sid)
        t.pop('memory',None)
        t.update(path='/',via='等待核对本产品的任务入口',steps=[],outcome='pending',
                 results=[None]*len(t['criteria']),review='尚未取得这项任务的实站记录，不参与统计。')
        if not r:continue
        if r.get('no_video'):
            ensure(r['outcome']=='blocked' and all(n is None for n in r['results']),'无证据不可判分')
        else:
            m=t.get('movie')
            ensure(m and m.get('site')=='openrouter','缺少 OpenRouter 实录 '+sid)
            t['path']=m['entry']
            t['steps']=evidence(site,web,t)
            refs.update(s['id'] for s in t['steps'])
        t['outcome']=check_decision(t,r,len(t['steps']))
        t.update({k:r[k] for k in ('review','results','via','memory','confound','blocked_reason','requires','related') if k in r})
        if r.get('path'):t['path']=r['path']
    by_id=index(obj['tasks'])
    for t in obj['tasks']:
        if 'related' in t:
            target,step=t['related']
            ensure(target!=t['id'] and target in by_id and type(step) is int
                   and 0<step<=len(by_id[target].get('movie',{}).get('steps',[])), '关联示例录像不存在')
    if available(site,'issues.json'):
        for i in load(site,'issues.json'):
            ensure(i['evidence'] and set(i['evidence'])<=refs and i['level'] in obj['levels'],'问题引用错误')
            first=i['evidence'][0]
            sid,num=first.split('-')
            i['focus']={'task':sid,'step':int(num),'note':i.pop('jump')}
            obj['issues'].append(i)
        index(obj['issues'])
    statuses=Counter(t['outcome'] for t in obj['tasks'])
    obj['stats']={'outcomes':{k:statuses[k] for k in obj['outcomes']},
                  'complete':statuses['done']+statuses['detour'],'missions':len(obj['tasks'])-statuses['pending']-statuses['blocked'],
                  'images':len({s['sha256'] for t in obj['tasks'] for s in t['steps']}),'steps':len(refs)}
    save(web,'issues.json',obj['issues'])
    save(web,'benchmark.json',specification(obj))
    return obj,reviews


def pair_row(left,right,lr,rr):
    sid=left['id']
    keys=['id','role','title','phase','goal','device','criteria','essential','prior']
    ensure(all(left.get(k)==right.get(k) for k in keys),'双站题目不同 '+sid)
    reason='';common=[]
    if right['outcome']=='pending':
        reason='OpenRouter 还没有实测记录。'
    elif right['outcome']=='blocked' and 'movie' not in right:
        reason=right['blocked_reason']
    elif not lr or 'movie' not in left or 'movie' not in right:
        reason='缺少同轮实录或逐项判定。'
    else:
        a,b=left['movie'],right['movie']
        ensure(a.get('site','infron')=='infron' and b.get('site')=='openrouter','录像的产品不符')
        check_decision(left,lr,len(a['steps']))
        if any(a['capture'][k]!=b['capture'][k] for k in ['width','height']):
            reason='录像视口不一致。'
        else:
            reason=rr.get('blocked_reason') or rr.get('confound') or lr.get('confound','')
        for label,i,j in rr.get('common',[]):
            ensure(label.strip() and 1<=i<=len(a['steps']) and 1<=j<=len(b['steps']),sid+' 对照步骤越界')
            common.append(dict(label=label,infron=i,openrouter=j))
    return dict(id=sid,paired=not reason,reason=reason,note=rr.get('note',''),landmarks=common,
                left=lr or {},right={k:rr[k] for k in ('review','results','outcome') if k in rr})


def assemble(out,base):
    root=out.parents[2]/'studies/paired-v09'
    if not available(root,'execution.json'):
        return None
    env=load(root,'execution.json')
    for k in ('agent','model'):
        ensure(re.fullmatch('[a-z0-9-]+',env[k]['id']) and env[k]['name'] and env[k]['source'],'执行者元数据不完整')
    suite=shared_suite(base)
    if available(root,'suite.json'):
        ensure(load(root,'suite.json')==suite,'公共题面发生变化，请创建新基准版本')
    left=index(base['tasks'])
    decisions=load(root,'infron.json')
    ensure(set(decisions)<=set(left),'Infron 判定有未知题目')
    for sid,lr in decisions.items():
        if left[sid].get('movie'):check_decision(left[sid],lr,len(left[sid]['movie']['steps']))
    other,rr=product_view(base,root,out)
    pairs=[pair_row(left[t['id']],t,decisions.get(t['id']),rr.get(t['id'],{})) for t in other['tasks']]
    meta=dict(format='ux-cohort-1',suite_sha256=fingerprint(suite),execution=env,
              execution_sha256=fingerprint(env),products=[
                 {'id':'infron','name':base['product'],'origin':base['origin']},
                 {'id':'openrouter','name':other['product'],'origin':other['origin']}])
    ensure(len(index(pairs))==len(left),'题目数量不一致')
    for name,data in [('infron',base),('openrouter',other)]:
        data['run']={**meta,'product':name}
        for t in data['tasks']:
            if 'movie' in t:
                t['movie']['run_id']=env['id']+'-'+name+'-'+t['id']
                t['movie']['site']=name
    save(out,'suite.json',suite)
    save(out,'openrouter/results.json',other)
    save(out,'comparison.json',{**meta,'pairs':pairs})
    return {**meta,'alternate':other,'pairs':pairs}
