"""Role-led discovery trials, independent of the request verification protocol."""
from datetime import datetime
import json
import re
from . import ROOT
from .protocol import SECRETS, content, digest, require

LIMITS=dict(minSeconds=60,maxSeconds=180,minPages=20,minClicks=20)
DURATION='连续探索 1–3 分钟，至少访问 20 个不同页面、完成 20 次有效点击。'
METHOD='自己选择入口和查找词。先尝试最可能的入口，再从另一处查证。记下找错的地方和改道原因，带着新线索回到原问题。'
STOP='到 3 分钟、遇到权限或费用边界就停止。提前找到答案后可以核实另一种解释。不能靠等待、刷新或无关点击补数。'

# A second question should change where a person looks, without naming a correct button.
FORKS={
 'first-value':('同事只给了入口，没有给接入步骤。','假如显示成功却没有可用结果，你会从哪里重新查起？'),
 'migration':('发布窗口只剩一次小改动的机会。','同一份配置在旧环境可用。如何排除新环境没有加载它？'),
 'selection':('采购要用你给的数字决定是否换模型。','同名型号换一家供应商，原来的报价和限制还成立吗？'),
 'stream':('客服正在等你决定何时把结果展示给客户。','网络开始传输后半途断了。界面上还有什么依据能判断是否已经交付？'),
 'rate':('高峰还有一小时，临时加钱不在选项里。','如果总量没超，短时间同时到来的请求会怎样？'),
 'trace':('下一班只收到一张截图和大概时间。','两次请求看起来一样。怎样用另一个字段重新找到同一笔？'),
 'resilience':('临时换线路必须遵守原来的合同。','如果首选不能用，备用方案还有哪些条件必须满足？'),
 'trust':('客户在等一份有出处的书面答复。','换到上游的说明再看一次，哪些承诺仍缺少实际证据？'),
 'access':('同一项目里开发和付款由不同的人负责。','假如对方能看到菜单，怎样核实他是否真的能执行操作？'),
 'growth':('两个团队共用模型，支出却要分开承担。','切换空间后，先前的筛选条件和费用归属还成立吗？'),
 'budget':('负责人只批准了固定额度，不希望月底出现意外。','如果还有余额却无法继续调用，该先查哪种限制？'),
 'books':('财务只接受能复算的凭证。','同一时段的消费与现金流水不相等。该核实哪个时间和范围？'),
 'advanced':('产品经理想把试点数字写入下月计划。','输入只变化一处，原来的输出约束或价格还能复现吗？'),
 'enterprise':('试点必须沿用企业原有的控制边界。','把外部身份或接收端移除后，哪里还能看到残留配置？'),
 'agent-terminal':('另一台电脑要复现这次命令行操作。','临时环境变量撤掉后，重新启动会读哪份设置？'),
 'agent-editor':('插件界面显示已连接，项目里却没有预期结果。','换到干净工作区再回来，哪个配置或授权发生了变化？'),
 'agent-flow':('用户只提交过一次工单。','从中间节点继续时，如何防止已经完成的步骤再次产生影响？'),
 'model-contract':('上游说调用成功，下游却不肯接收。','把同一输入交给另一条获准路径，哪个字段先发生变化？'),
 'model-search':('用户要看到结果和原始材料的对应关系。','如果打乱输入顺序或只替换一份材料，原来的引用还能对上吗？'),
 'model-media':('客户离开页面后回来取结果。','关闭或取消后，怎样查清已经生成的部分还能否交付、怎样计费？'),
 'fault-request':('失败后只允许修正一个条件。','从另一个入口找到同一错误的依据，再解释为什么其他参数不用改。'),
 'fault-resource':('线上不能制造额外故障。','从另一种资源还充足的情况入手，在隔离样本中检验判断。'),
 'fault-runtime':('客户的操作只应产生一次有效交付。','如果页面状态与实际结果相反，先用什么证据排除重复执行？'),
 'diagnostic-controls':('只能在获准范围内查明这一次故障。','排查结束后从普通使用者角度复查，哪些信息还留着？'),
 'diagnostic-index':('客户提供的第一条线索不完整。','若按原条件没有结果，换哪条线索能找回原始事件？'),
 'recovery-retry':('值班人员要在隔离环境解释下次重试的依据。','在等待或超时边界两侧分别观察，如何排除重复交付？'),
 'recovery-route':('备用线路也必须满足原业务约束。','发生第二次异常时，什么信号能证明系统已停止或安全回退？')
}

def missions(tasks):
    prompts=json.loads((ROOT/'intentions.json').read_text())
    from .scope import active, RETIRED
    if not any(t['id'] in RETIRED for t in tasks):
        prompts=active(prompts)
    require(set(prompts)=={t['id'] for t in tasks} and len(set(prompts.values()))==len(tasks)
            and set(FORKS)=={t['scene'] for t in tasks},'场景、问题或意图不完整')
    out={}
    for t in tasks:
        situation,follow=FORKS[t['scene']]
        out[t['id']]=dict(question=prompts[t['id']],situation=situation,followup=follow,
                          role=t['role'],limits=LIMITS,timing=DURATION,method=METHOD,stop=STOP)
    require(not SECRETS.search(content(out)),'任务含敏感信息')
    return out

def validate_visit(data,mission):
    """Only count a click when it led to a different page or selected a distinct tab."""
    steps=data['steps']
    start,end=(data['clock'][k] for k in ('start','end'))
    duration=data['video']['duration_ms']
    require(data['missionHash']==digest(content(mission).encode()),'探索问题已变化，需重新核对录像')
    require(abs(end-start-duration)<=22 and abs(datetime.fromisoformat(data['began']).timestamp()*1000-start)<2
            and LIMITS['minSeconds']*1000<=duration<=LIMITS['maxSeconds']*1000,
            '连续录像与现场时长不一致或超出时间范围')
    require(len(data['segments'])==1 and data['segments'][0]==dict(start=0,began=data['began'],
            source_ms=end-start,updates=data['clock']['frames']) and data['clock']['frames']>=len(steps)
            and data['redaction']=='personal-masked','探索记录必须连续并脱敏')
    routes=set()
    tabs={}
    history={}
    switches=data['clock']['switches']
    switch_index=0
    previous=None
    returns=0
    for i,s in enumerate(steps):
        url=s['page']
        next_ms=steps[i+1]['ms'] if i+1<len(steps) else duration
        require(s['seq']==i+1 and 0<=s['ms']<=s['clickAt']<s['ready']<=s['still']<next_ms
                and s['label'] and s['result'] and s['screen'],'探索操作缺少时间或结果')
        require(re.fullmatch(r'/(?:dashboard|docs|models)(?:/[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*)*',url)
                and (re.fullmatch(r'/[a-zA-Z0-9_-]+(?:[./][a-zA-Z0-9_-]+)*',s['from'])
                     or i==0 and s['from']=='/'),'不允许记录私有参数或外部地址')
        surface=url.split('/')[1]
        require((s['from']=='/' or s['from'].split('/')[1]==surface)
                and s['from']==history.get(surface,s['from']),'当前页面和前一次离开位置不一致')
        require(s['switched']==(previous is not None and previous!=surface),'标签切换与实际路径不一致')
        if s['switched']:
            require(switch_index<len(switches) and s['ms']<=switches[switch_index]<=s['clickAt'],
                    '缺少对应的标签切换时间')
            switch_index+=1
        if s.get('tab'):
            require(s['kind']=='press' and s['from']==url and s['tab']!=tabs.get(url),'重复的页内点击')
            tabs[url]=s['tab']
        else:
            require(s['kind']=='link' and s['from']!=url,'刷新和重复点击不计为新页面')
            returns+=url in routes
            routes.add(url)
        history[surface]=url
        previous=surface
    console=sum(u.startswith('/dashboard') for u in routes)
    marketplace=sum(u.startswith('/models') for u in routes)
    require(len(routes)>=LIMITS['minPages'] and len(steps)>=LIMITS['minClicks'] and
            console and console<len(routes) and returns and switch_index==len(switches)>0,
            '探索缺少跨页面查证、回访或足够的有效操作')
    require(data['landmarks'] and all(1<=v<=len(steps) for v in data['landmarks'].values())
            and data['friction'] and all(1<=x['step']<=len(steps) and x['detail'] and x['fix'] for x in data['friction']),
            '缺少定位点或具体改进建议')
    return dict(pages=len(routes),dashboard=console,marketplace=marketplace,docs=len(routes)-console-marketplace,
                searches=sum(bool(s.get('query')) for s in steps),clicks=len(steps),
                revisits=returns,tabs=sum(bool(s.get('tab')) for s in steps),switches=switch_index)


def publish_visits(data,assets):
    folder=ROOT.parent/'studies/gateway-infron/explorations'
    tasks=data['suite']['tasks']+data['extension']['tasks']
    data['missions']=missions(tasks)
    # A new visit may exist even when an earlier run could not enter the client.
    # Its identity, files and timestamps must be independent of the older run.
    visits=data['explorations']={}
    for d in sorted(folder.iterdir()) if folder.is_dir() else []:
        if not d.is_dir():continue
        k=d.name
        require(not d.is_symlink() and k in data['missions'],'探索记录没有对应测试项')
        prefix='explore/infron/'+k+'/'
        def add(name,expected=None):
            path=d/name
            require(path.is_file() and not path.is_symlink() and path.resolve().parent==d.resolve(),
                    '缺少有效的探索记录文件')
            if expected:require(digest(path.read_bytes())==expected,'探索记录摘要不一致')
            assets[prefix+name]=path
            return prefix+name
        file=add(k+'.json')
        raw=assets[file].read_bytes()
        rec=json.loads(raw)
        require(rec['id']==k and rec['site']=='infron' and not SECRETS.search(content(rec)),'录像归属或脱敏错误')
        metrics=validate_visit(rec,data['missions'][k])
        index=[]
        for s in rec['steps']:
            h=s['frame']
            require(re.fullmatch('[0-9a-f]{64}',h),'无效原帧编号')
            add(h+'.jpg',h)
            index.append(dict(id=s['seq'],frame_ms=s['still'],sha256=h))
        poster=add(k+'.jpg')
        frames=add('steps.json')
        require(json.loads(assets[frames].read_text())==index and digest(assets[poster].read_bytes()) in
                {s['frame'] for s in rec['steps']},'探索录像时间轴或封面错误')
        batch=rec.get('batch','infron-explore-'+rec['began'][:10].replace('-',''))
        require(re.fullmatch('infron-(?:explore-[0-9]{8}|qa-[0-9]{8}-[0-9]{4})',batch),'探索批次无效')
        visit=dict(task=k,product='infron',movie=add(k+'.mp4',rec['sha256']),record=file,
            mediaDir=prefix,poster=poster,frames=frames,record_sha256=digest(raw),
            actions=metrics['clicks'],duration=rec['video']['duration_ms'],metrics=metrics,
            link=f'#records/explore/all/{k}/{batch}/infron',
            actor=dict(id=batch,agent='Codex',browser='Ego Browser'),label='连续探索',mode='只读走查',
            **{key:rec[key] for key in ['observation','limit','steps','landmarks','friction','began','sha256']})
        visits[k]=visit
    assets['explorations.json']=json.dumps(visits,ensure_ascii=False,indent=2)+'\n'
    assets['missions.json']=json.dumps(data['missions'],ensure_ascii=False,indent=2)+'\n'
