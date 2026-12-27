"""Product-independent suite, site entry mapping and controlled comparisons.

All functions operate on local inputs and verified attachments only.
"""
from copy import deepcopy
from . import VERSION
from .dataset import ensure, specification, validate_spec, index
from .protocol import aggregate, evaluate_batch, fingerprint


def shared_suite(base):
    """Exclude all product paths, prior observations and answers."""
    spec=specification(base)
    plain={key:spec[key] for key in ('scenarios','roles','phases','protocol')}
    plain.update(format='ux-suite-1',revision='0.9',tasks=[
        {k:v for k,v in t.items() if k not in ('path','via','memory')} for t in spec['tasks']])
    return plain


def bind(suite, product, origin, entries=None):
    """Attach product routes without allowing an adapter to rewrite any task."""
    ensure(suite['format']=='ux-suite-1' and suite['revision']=='0.9','未知公共题面版本')
    ensure(isinstance(product,str) and product==product.strip() and product,'产品名称为空或有多余空格')
    data=deepcopy(suite)
    data.update(format=VERSION,product=product,origin=origin)
    if entries is None:
        entries={}
    ensure(type(entries) is dict and set(entries)<=set(index(data['tasks'])),'入口映射中有未知任务')
    for t in data['tasks']:
        loc=entries.get(t['id'],{'path':'/','via':'产品首页'})
        ensure(type(loc) is dict and set(loc)=={'path','via'},'入口映射只能声明 path 和 via')
        t.update(loc)
    validate_spec(data)
    ensure(shared_suite(data)==suite,'公共题面含产品信息或执行结果')
    return data


def _observations(spec,path):
    batch=evaluate_batch(spec,[path])
    ensure(len(batch['cohorts'])==1,'请先按产品、Agent 和模型版本分开批次')
    rows=batch['runs']
    by_task={r['task']:r for r in rows}
    ensure(len(by_task)==len(rows),'每组每题仅允许一条运行记录，请按轮次分组')
    return by_task


def compare(spec_a,file_a,spec_b,file_b,axis='product',strict=False):
    """Paired counts only. No ranking by scripted dwell time or by unmatched tasks."""
    ensure(axis in ('product','agent','model'),'未知比较维度')
    sa=shared_suite(spec_a)
    ensure(sa==shared_suite(spec_b),'比较需要相同题目、角色、前序任务和判据')
    a,b=_observations(spec_a,file_a),_observations(spec_b,file_b)
    aa,bb=next(iter(a.values())),next(iter(b.values()))
    ensure(aa['operator']==bb['operator'],'操作者类型不同')
    if axis!='product':
        ensure(aa['operator']=='ai','比较 Agent 或模型时必须为 AI 记录')
        ensure(fingerprint(spec_a)==fingerprint(spec_b),'比较执行者需要相同产品和入口')
    else:
        ensure(aa['product']!=bb['product'],'比较产品时应指定两个不同产品')
    axes=('agent','model') if aa['operator']=='ai' else ()
    fixed=[k for k in axes if k!=axis]
    for k in axes:
        same=(aa[k],aa[k+'_version'])==(bb[k],bb[k+'_version'])
        ensure(same==(k!=axis),k+' 与选定的对比条件不符')
    unknown=[k for k in fixed if aa[k+'_version'] is None]
    if strict:
        ensure(not unknown,'严格比较需要完整的固定版本信息')
    valid=[]
    results=[]
    counts={'both':0,'left_only':0,'right_only':0,'neither':0}
    for t in sa['tasks']:
        tid=t['id']
        left,right=a.get(tid),b.get(tid)
        why=''
        if not left or not right:
            why='缺少一侧或两侧的实测记录'
        else:
            for r in (left,right):
                why=r['blocked_reason'] or r['comparison_exclusion']
                if why:break
            if not why and left['environment']!=right['environment']:
                why='环境或视口不同'
            if not why and unknown and (not left['session_id'] or left['session_id']!=right['session_id']):
                why='没有固定版本时，需要可核对的同一执行批次'
            if not why and left['id']==right['id']:
                why='两侧引用了同一个运行编号'
        pair={'task':tid,'left':left['outcome'] if left else None,'right':right['outcome'] if right else None,
              'included':not why,'reason':why}
        if not why:
            valid.append(tid)
            l=left['outcome'] in ('done','detour')
            r=right['outcome'] in ('done','detour')
            key='both' if l and r else 'left_only' if l else 'right_only' if r else 'neither'
            counts[key]+=1
            pair['group']=key
        results.append(pair)
    def summary(m):
        identity={k:next(iter(m.values())).get(k) for k in
                  ('product','operator','agent','agent_version','model','model_version')}
        return {**identity,**aggregate([m[i] for i in valid])}
    return {'format':'ux-comparison-1','axis':axis,'suite_sha256':fingerprint(sa),
            'unverified_fixed_versions':unknown,'eligible':len(valid),'total':len(results),
            'left':summary(a),'right':summary(b),'counts':counts,'pairs':results}

