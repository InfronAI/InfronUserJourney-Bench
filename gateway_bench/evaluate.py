"""Offline recomputation. Python 3.11+, standard library only, never touches a product."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re

if __package__:
    from .protocol import (require,content,SECRETS,load_suite,unique,classify,summarize,task_card,digest,make_freeze,validate_products)
    from .protocol import execution_order,ORDER_MISMATCH,validate
else:
    from protocol import (require,content,SECRETS,load_suite,unique,classify,summarize,task_card,digest,make_freeze,validate_products)
    from protocol import execution_order,ORDER_MISMATCH,validate


def load_json(path):
    def no_duplicates(items):
        require(len(items)==len(dict(items)),'重复字段或多次结果覆盖')
        return dict(items)
    return json.loads(path.read_text(encoding='utf8'),object_pairs_hook=no_duplicates)


def file_under(root,name):
    p=(root/name).resolve()
    require(p.is_relative_to(root.resolve()) and not Path(name).is_absolute() and p.is_file(), '未在指定目录中找到录像或日志')
    return p


def verify_frames(media,r,rec):
    """The public manifest binds each criterion to an actual, time-matched still."""
    log=file_under(media,r['record'])
    require(digest(log.read_bytes())==r['record_sha256'],'日志内容已变更')
    path=file_under(media,r['frames'])
    require(digest(path.read_bytes())==r['frames_sha256'],'原帧索引已变更')
    frames=load_json(path)
    require(len(frames)==r['step_count'],'原帧不完整')
    cap=rec['capture']
    skipped=set(rec.get('frameQA',{}).get('skipped',[]))
    kept={t for i,t in enumerate(cap['clock']) if i not in skipped}
    for frame,event in zip(frames,rec['steps'],strict=True):
        require(frame['frame_ms'] in kept and event['visible']<=frame['frame_ms']<=event['until']
            and event['ms']<=event['visible'] and frame['action']==event['label']
            and frame['path']==event['path'] and frame['note']==event['result']
            and frame['kind']==event['kind'] and frame['id']==r['task']+'-%02d'%event['seq'],
            '原帧与步骤时序、路径或反馈不符')
        sha=frame['sha256']
        require(re.fullmatch('[0-9a-f]{64}',sha) and
            digest(file_under(media,Path(r['frames']).parent/(sha+'.jpg')).read_bytes())==sha,'原帧已变更')


def verify(suite,freeze,groups,axis='product',media=None):
    """Recompute from criterion decisions. Do not infer a result from film length or clicks."""
    tasks=unique(suite['tasks'])
    ids=set()
    seen=set()
    design=freeze.get('design')
    if design:
        require(axis==freeze['axis'],'比较维度偏离预登记')
    require(isinstance(groups,dict) and set(groups)<=set(tasks),'有未知题号')
    require(not SECRETS.search(content(groups)),'结果含敏感内容')
    for key,group in groups.items():
        t=tasks[key]
        require(isinstance(group,dict),'按题目和比较对象提供运行')
        if design and group:
            planned=freeze['schedule'][key]
            require(set(group)<=set(planned),'存在未登记实验组')
            # A missing run stays missing. Check first attempts of all groups actually observed.
            subset=[arm for arm in planned if arm in group]
            actual=execution_order({**freeze,'orders':{key:subset}},key,group)
            if actual!=subset:
                require(all(r.get('exclude')==ORDER_MISMATCH for r in group.values()),'顺序偏差必须排除')
            if freeze['arms']:
                for name,r in group.items():
                    require(all(r.get(k)==v and k in r for k,v in freeze['arms'][name].items()),
                            '实验组与登记的产品、Agent 或模型不符')
        elif axis=='product' and key in freeze['orders'] and any('starts' in r for r in group.values()):
            actual=execution_order(freeze,key,group)
            if actual!=freeze['orders'][key]:
                require(all(r.get('exclude')==ORDER_MISMATCH for r in group.values()),'顺序偏差必须排除')
        for name,r in group.items():
            require(re.fullmatch(r'[\w.-]{1,64}',name) and r['task']==key
                and r['suite']==freeze['sha256'],'题面或对象不符')
            require(r['role']==t['role'] and all(t[k]==r[k] for k in ['phase','device','access','fixture']),'角色、设备或输入不一致')
            if design:
                require(r['language']==suite['locale'],'实际语言偏离登记')
                if suite['trial']['exposure']=='unassisted':
                    require(r['mode']=='unassisted','自由探索批次不能使用复查路径')
                else:
                    require(r['mode']!='unassisted','自由探索需另行登记题库')
                if r['entry']!=t['entry']:
                    require(t['access']=='public' and (t['entry'],r['entry']) in
                        {('catalog','docs'),('catalog','home'),('docs','home')} and r.get('entry_note','').strip(),
                        '实际入口或替代理由有误')
            if 'conditions' in r:
                require(isinstance(r['conditions'],dict) and all(isinstance(v,str) and v.strip()
                    for v in r['conditions'].values()),'隔离工作区的预置条件无效')
            if 'prior_run_id' in r or 'handoff' in r.get('conditions',{}):
                require(t.get('prior') and ('prior_run_id' in r)!=('handoff' in r.get('conditions',{})),
                        '只可为有前序任务的题目声明一种交接来源')
                if 'prior_run_id' in r:
                    require(isinstance(r['prior_run_id'],str) and r['prior_run_id'].strip(),'前序运行编号无效')
            for k in ('entry','scope','language','browser','session','mode','model','agent','product','run_id','began'):
                require(isinstance(r[k],str) and r[k].strip(),'缺少 '+k)
            for k in ('product_version','agent_version','model_version'):
                require(r[k] is None or isinstance(r[k],str) and r[k].strip(),'无效版本 '+k)
            require(r['product'] in freeze['products'] and (axis!='product' or name==r['product']),'产品映射错误')
            require(datetime.fromisoformat(r['began'])>=datetime.fromisoformat(freeze['frozen_at']),'执行早于冻结')
            require(type(r['round']) is int and r['round']>0 and r['run_id'] not in ids,'轮次有误或运行重复')
            ids.add(r['run_id'])
            require(type(r['header']) is bool and type(r['budget']) is int and r['budget']>0,'缺少账户信号或预算')
            if t['access']=='public':
                require(r['budget']==suite['trial']['budget'] and r['queries']<=suite['trial']['searches'],'偏离公开题预算')
            require(all(type(r[k]) is int and r[k]>=0 for k in ('queries','actions','reads','backs','step_count')),'计数无效')
            require(r['queries']+r['backs']<=r['actions']<=r['budget'],'操作数异常')
            if r['stop']=='budget':require(r['actions']==r['budget'],'未达操作上限')
            if t['access']=='public' and r['stop']=='exhausted':
                require(r['queries']==suite['trial']['searches'] or r.get('search_note'),'缺少检索说明')
            computed=classify(r['refs'],r['step_count'],r['stop'],r.get('reason',''))
            require(r['state']==computed and r['observation'].strip(),'运行结论和判据不符')
            also=r.get('also',[[],[],[]])
            require(isinstance(also,list) and len(also)==3 and all(
                isinstance(row,list) and all(type(n) is int and 0<n<=r['step_count'] for n in row)
                and len(set(row))==len(row) and (not row or ref and abs(ref) not in row or ref is None and computed=='review')
                for row,ref in zip(also,r['refs'])),'辅助证据重复或越界')
            if computed=='not_applicable':require(t['lane']=='extension','核心题不能根据偏好移出分母')
            if r['step_count']==0:
                require(computed=='blocked' and r['actions']==r['reads']==0,'缺少操作证据')
                continue
            require(1+r['actions']+r['reads']==r['step_count'],'记录与步数不符')
            require(r['sha256'] not in seen and re.fullmatch('[a-f0-9]{64}',r['sha256']),'复用了录像或缺失摘要')
            seen.add(r['sha256'])
            require(r['record'].endswith('.json') and r['movie'].endswith('.mp4'),'缺少操作日志或录像索引')
            if media is not None:
                require(digest(file_under(media,r['movie']).read_bytes())==r['sha256'],'录像不匹配')
                rec=load_json(file_under(media,r['record']))
                if 'frames' in r or 'record_sha256' in r or 'routes_sha256' in freeze:
                    verify_frames(media,r,rec)
                require(rec['site']==r['product'] and rec['id']==key and rec['sha256']==r['sha256'] and
                    rec['recorded']==r['began'] and rec['suiteSha256']==r['suite'] and
                    rec['routeSha256']==r['route'] and len(rec['steps'])==r['step_count'],'日志不匹配')
                require(all(i==s['seq'] and s['result'] for i,s in enumerate(rec['steps'],1)),'日志中缺少操作结果')
                actions=[s for s in rec['steps'][1:] if s['kind'] not in ('read','focus')]
                require((len(actions),sum(s['kind']=='query' for s in actions),sum(s['kind']=='back' for s in actions))==
                    (r['actions'],r['queries'],r['backs']),'实际主动操作数不符')
                require(rec['metrics']['headerAccount']==r['header'],'入口信号不一致')
    if media and 'routes_sha256' in freeze:
        routes=load_json(file_under(media,'routes.json'))
        require(digest(content(routes).encode())==freeze['routes_sha256'],'冻结的路径不符')
        for key,group in groups.items():
            for r in group.values():
                require(digest(content(routes[key][r['product']]).encode())==r['route'],'单题路径摘要不符')
    return len(ids)


def main():
    parser=argparse.ArgumentParser(description='用冻结的题面复算同题结果，或导出不含答案的任务卡')
    parser.add_argument('--suite',type=Path,default=Path('suite.json'))
    parser.add_argument('--freeze',type=Path,default=Path('example/freeze.json'))
    parser.add_argument('--attempts',type=Path,default=Path('example/attempts.json'))
    intent=parser.add_mutually_exclusive_group()
    intent.add_argument('--prepare',type=Path,help='利用新产品映射生成独立冻结记录，不执行任务')
    parser.add_argument('--products',type=Path,help='核对本轮的公开入口文件')
    parser.add_argument('--arms',type=Path,help='预登记的实验组配置，与 --prepare 一起使用')
    parser.add_argument('--media',type=Path,help='可选的证据目录，核实录像摘要和对应操作日志')
    parser.add_argument('--axis',choices=('product','agent','model'),default='product')
    parser.add_argument('--only',nargs='+',help='比较的产品或实验组，至少两组')
    parser.add_argument('--strict',action='store_true')
    intent.add_argument('--card',help='只生成一道不含判据或答案的任务卡')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.arms and not args.prepare:parser.error('--arms 只在预登记时使用')
    if args.card:
        suite=load_json(args.suite)
        validate(suite)
        out=task_card(suite,args.card)
    elif args.prepare:
        out=make_freeze(args.suite,load_json(args.prepare),args.axis,load_json(args.arms) if args.arms else None)
    else:
        lock=load_json(args.freeze)
        if args.products or 'mapping_sha256' in lock:
            products=validate_products(load_json(args.products or args.freeze.with_name('products.json')),lock.get('axis','product'))
            require(list(products)==lock['products'] and lock.get('mapping_sha256',digest(content(products).encode()))==digest(content(products).encode()),'产品入口映射与冻结记录不符')
        suite=load_suite(args.suite,lock)
        groups=load_json(args.attempts)
        verify(suite,lock,groups,args.axis,args.media)
        assigned=lock['products'] if args.axis=='product' else list(lock.get('arms') or sorted({s for g in groups.values() for s in g}))
        names=args.only or assigned
        require(set(names)<=set(assigned),'没有对应的比较对象')
        out=summarize(suite,groups,names,args.axis,args.strict)
    raw=json.dumps(out,ensure_ascii=False,indent=2)
    if args.output:
        with args.output.open('x',encoding='utf8') as f:f.write(raw+'\n')
    else:print(raw)


if __name__=='__main__':
    main()
