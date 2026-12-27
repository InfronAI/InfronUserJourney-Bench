"""Comparable jobs, independent of the product and the execution adapter."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from pathlib import Path
from urllib.parse import urlsplit


FINAL = {'done','partial','miss'}
STATES = (*sorted(FINAL),'blocked','unsupported','review','pending')

CONTROL = ('device','entry','access','fixture','scope','language','budget','mode','browser','header')
ORDER_MISMATCH = '首次执行顺序偏离预登记'
BRANDS = re.compile(r'(?i)(?<![a-z])(?:infron|requesty|openrouter|prism|fast|flex|gemini|gpt|claude|qwen|glm|bedrock|vertex|deepseek|amazon|google|anthropic|openai|mistral)(?![a-z])|https?://|/dashboard/|5\.2|折扣专题')
SECRETS = re.compile(r'[\w.+-]+@[\w.-]+\.\w+|\bsk-[\w-]{12,}|\b(?:user|org|sess|ws|gen|req)[_-][\w-]{12,}|(?:secret|authorization|token|password|api_key|credential|invite|session_id)=\S+|/Users/|/var/folders/',re.I)

def require(ok,reason):
    if not ok:raise ValueError(reason)

def load(path):
    return Path(path).read_text(encoding='utf-8')

def content(data):
    return json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False)

def digest(data):
    return sha256(data).hexdigest()

def unique(items):
    require(isinstance(items,list) and items,'空列表')
    out={}
    for item in items:
        key=item['id']
        require(isinstance(key,str) and re.fullmatch('[A-Za-z0-9-]{1,48}',key) and key not in out,'编号重复或无效')
        out[key]=item
    return out

def validate(suite):
    require(suite['format']=='gateway-journeys-1' and suite['revision'],'题库版本错误')
    require(not BRANDS.search(content(suite)) and not SECRETS.search(content(suite)),'通用题面含品牌、专有型号、凭据或网址')
    exposure=suite['trial']['exposure']
    require(exposure in ('rehearsed','unassisted'),'需要区分路径复查与自由探索')
    tasks=unique(suite['tasks'])
    roles=unique(suite['roles'])
    scenes=unique(suite['scenes'])
    require(Counter(t for s in scenes.values() for t in s['tasks'])==Counter(tasks.keys()),'每道题必须恰好属于一个场景')
    for s in scenes.values():
        require(s['track'] in suite['tracks'] and s['story'].strip() and s['name'].strip(),'场景无效')
    for r in roles.values():
        require(all(r[k].strip() for k in ('job','context','style','boundary')),'岗位缺少动机或权限边界')
    for i,t in tasks.items():
        require(re.fullmatch('[GX][0-9]{2}',i) and t['role'] in roles and i in scenes[t['scene']]['tasks'],'场景或角色错配')
        require(set(t)<=set('id scene role phase lane device entry access fixture title goal criteria alternative bar search prior'.split()),'任务含站点数据或答案')
        for f in ['phase','lane','device','entry','access','fixture']:
            require(t[f] in suite[{'entry':'entries','access':'access'}.get(f,f+'s')],f+' 无效')
        require(len(t['criteria'])==len(set(t['criteria']))==3 and all(c.strip() for c in t['criteria']),'三项条件须独立')
        require(all(t[k].strip() for k in ('goal','title','bar','alternative')),i+' 缺少可接受的替代路径或进阶标准')
        extra=t['lane']=='extension'
        require((i.startswith('X')==extra==(scenes[t['scene']]['track']=='extra')),'专项与核心混用')
        if exposure=='unassisted':
            require('search' not in t,i+' 自由探索不能预置检索词')
        if t['access']=='public':
            require(t['lane'] in ('public','extension') and t['entry'] in ('home','docs','catalog'),i+' 公开条件错误')
            if exposure=='rehearsed':
                require(isinstance(t.get('search'),list) and len(t['search'])==suite['trial']['searches']
                        and len(set(t['search']))==len(t['search']) and all(isinstance(v,str) and v.strip() for v in t['search']),
                        i+' 复查题缺少有序查找词')
        else:
            require(t['lane'] not in ('public',) and (extra or (t['access']=='call')==(t['lane']=='live')),'行动边界错误')
        p=t.get('prior')
        if p:require(p in tasks and p<i and tasks[p]['role']==t['role'],i+' 前序任务跨角色或顺序错误')
    if 'practice' in suite:
        data=suite['practice']
        require(data['format']=='gateway-practice-1' and data['notice'].strip(),'演练材料版本错误')
        require(set(data['use'])=={i for i,t in tasks.items() if t['lane']!='public'},'演练材料与题目不匹配')
        require({b for refs in data['use'].values() for b in refs}==set(data['blocks']),'存在孤立或缺失的材料')
        for refs in data['use'].values():
            require(type(refs) is list and len(refs)>0 and len(refs)==len(set(refs)),'材料引用缺失或重复')
        for b in data['blocks'].values():
            columns=b['columns']
            require(b['name'].strip() and type(columns) is list and len(columns)==len(set(columns))>0
                and b['rows'] and all(type(row) is list and len(row)==len(columns)
                and all(isinstance(v,str) and v.strip() for v in row) for row in b['rows']),'演练记录的表格有误')
    return tasks


def practice_suite(suite,materials):
    """The prospective package gets its own revision. Never rewrite a frozen study."""
    require(suite['revision']=='1.0.0' and 'practice' not in suite,'只从 1.0.0 题面创建演练版')
    out=deepcopy(suite)
    out['revision']='1.2.0-practice'
    out['trial']['exposure']='unassisted'
    for t in out['tasks']:
        t.pop('search',None)
    out['controls']['budget']=(
        f"公开题最多 {out['trial']['budget']} 次主动操作，含导航、返回、展开、切换和查询提交。阅读与滚动另计。"
        f"最多 {out['trial']['searches']} 次站内查找，自己选择用词。能说明答案和出处、遇到明确限制、"
        "尝试完相关入口和查找或达到上限时停止。找不到也请留下最后一步。")
    out['controls']['route']=(
        "同题使用相同类型的起点、信息、设备与操作预算。请按自己的习惯使用站内导航、查找和官方链接。"
        "不要使用站外搜索、直接输入答案地址或查看参考路径。记录尝试和返回。")
    out['controls']['sampling']=(
        "执行者只获得任务单和指定入口。主持人不提示查找词、按钮位置或参考答案。"
        "初访使用独立环境，复访需有可追溯的上次记录或统一交接材料。"
        "保留第一段技术合格的尝试，技术中断须记录，不根据结果选择录像。")
    out['practice']=deepcopy(materials)
    out['fixtures']['image']='合成工单图片的输入规格及期望文字。仅查公开计费信息，不上传文件。'
    unique(out['tasks'])['X02']['fixture']='image'
    validate(out)
    return out

def rotate(sites,keys):
    """Counterbalance order within complete blocks, with reversed blocks for carryover."""
    n=len(sites)
    require(n>=2 and len(set(sites))==n,'请提供不同的待评站点')
    orders={}
    for index,key in enumerate(keys):
        block,offset=divmod(index,n)
        seq=list(sites)
        if block%2:seq.reverse()
        orders[key]=seq[offset:]+seq[:offset]
    return orders


def validate_products(products,axis='product'):
    require(axis in ('product','agent','model'),'比较维度无效')
    require(isinstance(products,dict) and (len(products)>=2 if axis=='product' else len(products)==1),
            '产品比较至少需要两个产品。比较 Agent 或模型时只登记一个固定产品')
    seen=set()
    for key,p in products.items():
        require(re.fullmatch('[a-z][a-z0-9-]{0,40}',key) and set(p)=={'name','home','catalog','docs','origins'},'站点只能定义产品名称、入口与来源')
        require(isinstance(p['name'],str) and p['name'].strip() and not SECRETS.search(p['name']),'站点名称格式错误')
        require(isinstance(p['origins'],list) and p['origins'],'需要授权公开域')
        for origin in p['origins']:
            url=urlsplit(origin)
            require(url.scheme=='https' and url.hostname and origin=='https://'+url.hostname and not url.username and not url.password and not url.port,'只允许无路径的 HTTPS 来源')
        for k in ('home','catalog','docs'):
            u=urlsplit(p[k])
            require('https://'+u.netloc in p['origins'] and u.scheme=='https' and not u.query and not u.fragment
                    and not SECRETS.search(p[k]) and '..' not in u.path.split('/'),'入口有非公开参数或不属于受测域')
        home=urlsplit(p['home']).hostname
        require(home not in seen,'两个产品不得复用同一入口域')
        seen.add(home)
    return products


def cohort(sites,axis,arms):
    """An arm is a registered combination, never a product name alias."""
    require(axis in ('product','agent','model') and len(sites)==len(set(sites)),'比较维度或产品有误')
    if axis=='product':
        require(len(sites)>=2,'产品比较至少需要两个产品')
        if arms is None:return sites
        require(isinstance(arms,dict) and list(arms)==sites,'产品实验组需与登记站点一一对应')
    else:
        require(len(sites)==1,'比较 Agent 或模型时固定一个产品')
    require(isinstance(arms,dict) and len(arms)>=2 and not SECRETS.search(content(arms)),
            '需提供至少两个不含敏感信息的实验组')
    axes=['product','agent','model']
    fields=set(axes)|{k+'_version' for k in axes}
    for name,r in arms.items():
        require(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}',name) and isinstance(r,dict)
                and set(r)==fields,'实验组只记录产品、Agent、模型及版本')
        require(r['product'] in sites and (axis!='product' or name==r['product']),'实验组未对应登记产品')
        for k in axes:
            version=r[k+'_version']
            require(isinstance(r[k],str) and r[k].strip() and
                    (version is None or isinstance(version,str) and version.strip()),'实验对象或版本无效')
    for k in axes:
        identities={(r[k],r[k+'_version']) for r in arms.values()}
        if k==axis:
            require(len(identities)==len(arms),'实验组没有独立的比较对象')
            counts=Counter(label for label,_ in identities)
            require(all(v or counts[n]==1 for n,v in identities),'同名对象须逐组核实变动版本')
        else:
            require(len(identities)==1,'同一轮只可改变一个维度 · '+k)
    return list(arms)


def scene_schedule(suite,groups):
    # Keep follow-up tasks with the role's first encounter. Rotate whole scenarios.
    order=rotate(groups,[s['id'] for s in suite['scenes']])
    return {t['id']:order[t['scene']].copy() for t in suite['tasks']}


def make_freeze(path,products,axis='product',arms=None):
    raw=Path(path).read_bytes()
    suite=json.loads(raw)
    tasks=validate(suite)
    sites=list(validate_products(products,axis))
    require(not any(re.search(r'(?i)(?<![a-z])'+re.escape(p['name'])+r'(?![a-z])',content(suite)) for p in products.values()),'题面出现待评产品名')
    groups=cohort(sites,axis,arms)
    schedule=scene_schedule(suite,groups)
    orders={i:schedule[i] for i,t in tasks.items() if t['lane']=='public'}
    return {'revision':suite['revision'],'sha256':digest(raw),'frozen_at':datetime.now(timezone.utc).isoformat(),
            'products':sites,'first':groups[0],'orders':orders,'mapping_sha256':digest(content(products).encode()),
            'design':'balanced-scenes-1','axis':axis,'arms':arms,'schedule':schedule}


def load_suite(path,freeze):
    raw=Path(path).read_bytes()
    require(digest(raw)==freeze['sha256'],'题面摘要与冻结记录不符，需分批或升版')
    suite=json.loads(raw)
    tasks=validate(suite)
    require(suite['revision']==freeze['revision'],'版本号与冻结记录不符')
    require(set(freeze['orders'])=={i for i,t in tasks.items() if t['lane']=='public'},'公开题次序不完整')
    sites=freeze['products']
    if 'design' in freeze:
        require(freeze['design']=='balanced-scenes-1','未知实验设计')
        sites=cohort(sites,freeze['axis'],freeze['arms'])
        plan=scene_schedule(suite,sites)
        require(freeze['schedule']==plan and freeze['first']==sites[0] and
                all(order==plan[k] for k,order in freeze['orders'].items()),'实验组或轮换计划被更改')
    else:
        require(not set(freeze).intersection({'schedule','arms','axis'}),'登记记录缺少实验设计')
    require(len(sites)>=2 and len(sites)==len(set(sites)),'站点名单不完整')
    require(datetime.fromisoformat(freeze['frozen_at']).utcoffset() is not None,'缺少冻结时区')
    for order in freeze['orders'].values():require(Counter(order)==Counter(sites),'站点次序有重复或遗漏')
    for i in range(len(sites)):
        counts=Counter(row[i] for row in freeze['orders'].values())
        require(max(counts[s] for s in sites)-min(counts[s] for s in sites)<=1,'站点执行位置失衡')
    return suite


def execution_order(freeze,key,group):
    """Audit *first* attempts. Technical retakes keep their original position."""
    plan=freeze['orders'][key]
    require(set(group)==set(plan),'缺少站点的首次执行记录')
    first={}
    for site,run in group.items():
        takes=run.get('starts')
        require(isinstance(takes,list) and takes,'缺少采集顺序')
        for idx,item in enumerate(takes):
            require(item['source'] in ('first_file','directory','capture')
                    and item['kind'] in ('gap','interrupted','released')
                    and (idx==len(takes)-1)==(item['kind']=='released'),'采样状态有误')
        timestamps=[datetime.fromisoformat(t['at']) for t in takes]
        require(min(timestamps)>=datetime.fromisoformat(freeze['frozen_at']) and
                timestamps==sorted(set(timestamps)) and takes[-1]['at']==run['began'],'时间顺序有误')
        require(len(takes)==1 or run.get('retake','').strip(),'缺少复录原因')
        first[site]=timestamps[0]
    require(len(set(first.values()))==len(first),'执行顺序不明确')
    return sorted(plan,key=first.get)

def task_card(suite,tid,participant=True):
    t=unique(suite['tasks'])[tid].copy()
    s=unique(suite['scenes'])[t['scene']]
    who=unique(suite['roles'])[t['role']]
    if participant:
        for f in ('criteria','alternative','bar','search'):t.pop(f,None)
    trial=suite['trial']
    budget=suite['controls']['budget'] if t['access']=='public' else None
    if participant and budget and trial['exposure']=='rehearsed':
        budget=budget.replace('按题卡的关键词顺序','决定查找后向主持人索取本次指定用词')
    card={'revision':suite['revision'],'scenario':s['story'],'role':who,'task':t,
        'scenario_name':s['name'],'fixture':suite['fixtures'][t['fixture']],
        'access':suite['access'][t['access']],'start':suite['entries'][t['entry']],
        'device':suite['devices'][t['device']],'phase':suite['phases'][t['phase']],
        'exposure':trial['exposure'],'route':suite['controls']['route'] if budget else None,
        'stop':suite['controls']['stop'],'budget':budget}
    if t['fixture']=='text' and t['access']=='public':card['selection']=suite['controls']['selection']
    if 'practice' in suite and tid in suite['practice']['use']:
        data=suite['practice']
        card['notice']=data['notice']
        card['materials']=[data['blocks'][k] for k in data['use'][tid]]
    return card

def classify(refs,n,stop,reason=''):
    require(type(n) is int and n>=0,'步骤总数无效')
    require(type(refs) is list and len(refs)==3 and all(r is None or type(r) is int and 0<abs(r)<=n for r in refs),'证据步骤越界')
    if stop in ('external','conflict','unsupported','not_applicable'):
        require(isinstance(reason,str) and reason.strip(),'缺少不计分原因')
        if stop in ('unsupported','conflict'):require(n>0 and any(refs),'缺少正式说明或争议证据')
        return dict(external='blocked',conflict='review').get(stop,stop)
    require(stop in ('complete','documented','exhausted','budget') and all(refs),'须完成三项核对并记录停止原因')
    count=sum(r>0 for r in refs)
    require((stop=='complete')==(count==3),'停止原因与判据不符')
    return ('miss','partial','partial','done')[count]

def pairing_reasons(group,extra=False,axis='product',strict=False):
    """List simultaneous reasons, keeping a stable primary reason for counts."""
    require(axis in ('product','agent','model') and len(group)>=2,'比较维度无效')
    if extra:return ['专项验证单列']
    if any(not r or r['state']=='pending' for r in group):return ['缺少同批实测']
    reasons=[]
    if any(r['state']=='review' for r in group):reasons.append('存在待复核的依据')
    if any(r['state']=='blocked' for r in group):reasons.append('执行前提受限')
    if any(r['state'] not in FINAL|{'review','blocked'} for r in group):reasons.append('有能力缺口或不适用项')
    reasons.extend(r['exclude'] for r in group if r.get('exclude'))
    for k in ['task','suite','role','phase','round',*CONTROL]:
        if any(k not in r for r in group):
            reasons.append('缺少控制条件 '+k)
            continue
        if len({r[k] for r in group})!=1:
            reasons.append({'header':'入口的账户导航状态不同','device':'设备或输入方式不同','entry':'实际起点不同',
                    'fixture':'工作量不同','access':'权限或准备状态不同','scope':'评测范围不同'}.get(k,'控制条件不同 · '+k))
    if len({r['run_id'] for r in group})!=len(group):reasons.append('重复引用同一次运行')
    if all(r.get('access') and r['access']!='public' for r in group):
        for condition,reason in [('access_scope','实际权限范围'),('baseline','初始状态'),
                ('inputs','输入样本'),('limits','额度与计量条件')]:
            values=[r.get('conditions',{}).get(condition) for r in group]
            if not all(isinstance(v,str) and v.strip() for v in values):reasons.append('未核实'+reason)
            elif len(set(values))!=1:reasons.append(reason+'不同')
    for k in ('product','agent','model'):
        identities={(r[k],r[k+'_version']) for r in group}
        if k==axis:
            if len(identities)!=len(group):reasons.append('没有独立的比较对象')
            elif len({r[k] for r in group})<len(group) and any(v is None for _,v in identities):reasons.append('未核实变动的版本')
        elif len(identities)!=1:reasons.append('固定维度不一致 · '+k)
        elif any(not v for _,v in identities) and (strict or len({r['session'] for r in group})>1 or not group[0]['session']):
            reasons.append('无法核实固定版本 · '+k)
    return list(dict.fromkeys(reasons))


def pairing(group,extra=False,axis='product',strict=False):
    """The first reason is sufficient to exclude a row. All reasons appear in the report."""
    reasons=pairing_reasons(group,extra,axis,strict)
    return reasons[0] if reasons else ''


def prior_reason(task,groups,sites):
    """Do not pool an observed return and a supplied handoff.

    An assessor may seed an equivalent handoff for every arm. Otherwise
    link to each arm's earlier run, without sharing a user identifier.
    """
    if not task.get('prior'):return ''
    rows=[groups[task['id']][site] for site in sites]
    handoffs=[r.get('conditions',{}).get('handoff') for r in rows]
    if any(handoffs):
        if any(r.get('prior_run_id') for r in rows):return '前序实测和预置交接混用'
        return '' if all(handoffs) and len(set(handoffs))==1 else '缺少同等交接材料'
    for site,r in zip(sites,rows,strict=True):
        prior=groups.get(task['prior'],{}).get(site)
        if not prior or prior.get('run_id')!=r.get('prior_run_id'):
            return '前序任务缺少可核对的运行'
        if prior['state']!='done' or prior.get('exclude'):
            return '前序任务未完成或已排除'
        start=r['starts'][0]['at'] if r.get('starts') else r['began']
        continuity=('product','role','suite','round','agent','model','mode',
                    'product_version','agent_version','model_version')
        if (any(prior[k]!=r[k] for k in continuity) or
            datetime.fromisoformat(prior['began'])>=datetime.fromisoformat(start)):
            return '前序任务的执行条件或顺序不符'
    return ''


def summarize(suite,groups,sites,axis='product',strict=False):
    """Report observed coverage next to the full denominator. No aggregate score."""
    tasks=validate(suite)
    require(2<=len(sites)==len(set(sites)),'需选择两个或更多不同对象')
    rows=[]
    for key,t in tasks.items():
        pair=[groups.get(key,{}).get(s) for s in sites]
        reasons=pairing_reasons(pair,t['lane']=='extension',axis,strict)
        if t.get('prior') and all(r and r['state']!='pending' for r in pair):
            prior=prior_reason(t,groups,sites)
            if prior:reasons.append(prior)
        if axis=='product':
            require(all(not r or r['product']==s for r,s in zip(pair,sites)),'运行归属错配')
        require(all(not r or r['task']==key and r['role']==t['role'] for r in pair),'题目或角色错配')
        rows.append({'id':key,'lane':t['lane'],'states':[r['state'] if r else 'pending' for r in pair],
                     'reason':reasons[0] if reasons else '','reasons':reasons,'include':not reasons})
    core=[r for r in rows if r['lane']!='extension']
    pairs=[r for r in rows if r['include']]
    def counts(data,i):
        c=Counter(r['states'][i] for r in data)
        return {k:c[k] for k in STATES}
    efforts={s:{metric:sum(groups[r['id']][s][metric] for r in pairs)
                for metric in ('actions','queries','reads','backs')} for s in sites}
    return {'axis':axis,'sites':sites,'strict':strict,'core':len(core),'eligible':len(pairs),
        'paired_effort':efforts if pairs else None,
        'counts':{p:{'all':counts(core,i),'paired':counts(pairs,i)} for i,p in enumerate(sites)},'rows':rows}
