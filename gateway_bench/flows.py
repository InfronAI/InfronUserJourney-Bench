"""End-to-end paths. A named feature, a trace join and a rerun oracle for each scene."""

# The names describe product surfaces. No assertion of live execution comes from this table.
PATHS = {
'first-value':('首页与首次接入','API Keys → Logs → Activity','项目、密钥归属、模型、工单日期','按请求编号复查首单，再按标签核对成功笔数与实付','移除凭据引用必须在发送前失败，恢复后只有一条有效工单'),
'migration':('连接迁移与鉴权','API Keys → Logs','接口路径、协议、环境变量名、密钥作用域','比较原连接与新连接的状态、模型及输出位置','回滚服务地址和变量，逐项校验原文件摘要与失败期间的计费'),
'selection':('模型目录与报价','Models → Logs → Cost Breakdown','模型版本、上下文、输入输出单价','按实际用量重算报价，对账时分别列缓存、折扣和币种','切回可用型号，再按同一口径重算并排除过期报价'),
'stream':('流式交付','Logs → Activity','业务单号、首事件、首段正文、结束标记','区分首字节与首段文字，核对结束原因和断流前计量','对照完整答案，检查断点恢复没有拼出重复片段'),
'rate':('流量与并发','Logs → Activity → 限额设置','限流主体、并发、时间桶、等待头','分开统计上游限流、网关拒绝与已到达的请求','在本地推进到窗口边界，检查等待时长与恢复笔数，禁止线上压测'),
'trace':('请求追踪','Logs → Details → Activity','业务单号、请求编号、时区、标签','用请求编号和标签分别查询，比较返回条数和耗时区间','清空筛选换时区后重查，确认能回到同一条详情'),
'resilience':('路由与回退','Presets → Logs → Details','候选供应商、允许列表、路由顺序、重试上限','比较请求约束与实际供应商，按尝试序号合并日志','在副本禁用备选线路，核实越界目标零命中后恢复原顺序'),
'trust':('数据留存与退出','Team Settings → Logs → Cost Breakdown','数据类型、处理区域、保留期限、导出权限','核对可见日志字段与导出范围，分列网关和上游的责任','移除临时材料后复查本地残留，远端删除必须另有凭证'),
'access':('角色与授权','Members → API Keys → Billing','管理员、测试成员、工作区与角色','用两个独立会话对照可见菜单与允许操作，记录授权变更','重新登录核对撤权结果，未经授权不发邀请、不修改成员'),
'growth':('团队与项目归属','Team Settings → API Keys → Activity','空间、项目、测试标签、费用承担者','分组汇总后与逐笔日志交叉核对，区分标签与真实权限隔离','切回原空间并重查成员、密钥、预算与跨组重复项'),
'budget':('预算与告警','Billing → Budgets → Activity','月预算、重置日、提醒阈值、已用金额','区分余额、提醒和硬限制，检查费用归属与有效周期','刷新核对保存值，再用本地边界样本覆盖阈值前后与跨月'),
'books':('账单与财务对账','Logs → Cost Breakdown → Billing','账期、时区、交易类型、币种、请求编号','把逐笔消费、优惠、充值和付款凭证分表，按账期对齐','重新导入相同明细并按编号去重，复算期初与期末差额'),
'advanced':('结构、缓存与计量','Models → Logs → Usage Breakdown','输出契约、模态、缓存前缀与计量单位','核对原始输入量、命中量、有效产物和分项成本','保留相同输入仅变更一项参数，检查用量与输出差异'),
'enterprise':('企业接入与观测','Team Settings → 成员管理 → Logs','身份源、外部凭据归属、导出目标、审计角色','逐项核对开通范围、账单承担方、日志交付及权限限制','撤回测试配置副本并核对残余授权，未开通的能力单列'),
'agent-terminal':('终端客户端','API Keys → Logs → Details','客户端版本、隔离目录、协议、模型别名','按轮次对应请求和工具回填，核对别名解析及实际模型','重新启动干净会话并复查配置文件与缓存，原工作区不变'),
'agent-editor':('编辑器与插件','模型设置 → Logs → Details','工作区、插件版本、模式、实际选中模型','比较界面选择、插件实际发包与服务端路由，逐轮标出差异','切回初始配置重新加载窗口，确认工具结果与文件状态'),
'agent-flow':('编排、工具与知识库','Logs → Details → Activity','节点编号、检查点、工具授权、消息关联号','将调用串回节点轨迹，检查重复副作用、记账和文档来源','从最近成功节点续跑，检查已完成的写入没有重复执行'),
'model-contract':('模型协议与工具','Models → Logs → Details','协议、参数约束、输出上限、工具调用标识','对照实际模型、结束原因、推理用量与可见答案','修正一项参数重放同一输入，按结构和业务内容分别验收'),
'model-search':('检索与多模态理解','Models → Logs → Usage Breakdown','源文档索引、维度、页码、时间戳与输入格式','按源索引回填并核对计费单位，区分命中内容和模型推断','替换一个输入或顺序再查原文，失败项不能覆盖已交付结果'),
'model-media':('媒体与异步作业','作业状态 → Logs → Billing','作业编号、产物清单、时长、数量、取消点','按作业编号核对终态、可播放或下载的产物及收费单位','重新查询原任务，检查取消后不重复生成，未结算单列'),
'fault-request':('请求错误诊断','API Keys → Logs → Details','方法、状态码、协议、错误字段与鉴权范围','判断失败发生在调用前、网关或上游，检查日志和扣费','只修正一个输入再比较结果，永久错误禁止循环重试'),
'fault-resource':('资源与容量故障','Logs → Activity → Budgets','余额、预算、请求大小、限额窗口、供应商状态','按原因分离资源上限与上游不可用，复核重试次数与收费','在隔离环境恢复一个约束，检查等待和剩余次数后停止'),
'fault-runtime':('交付与计费异常','Logs → Details → Cost Breakdown','业务编号、事件顺序、工具状态、费用行','关联全部尝试，区分传输成功、内容可用与最终扣款','按业务编号去重后恢复一次，检查交付和副作用各自的次数'),
'diagnostic-controls':('诊断开关与采样','Team Settings → Presets → Logs','生效范围、角色、采样规则、过期时间','核对日志字段可见性与缺失率，敏感正文始终不写入材料','回到初始开关再查最小权限，过期后不得继续采集'),
'diagnostic-index':('检索与故障复现','Logs → Details → Activity','请求编号、筛选项、时间范围与首次可见时间','对比客户端与后台时间线，区分延迟入库、筛选遗漏和重复调用','清空条件再按原始编号复查，交付可复算的脱敏样本'),
'recovery-retry':('重试与断点恢复','本地调用日志 → 重试队列 → 交付台账','截止时间、可重试状态、幂等标识、已交付片段','核对每次尝试的间隔、是否到达、累计次数和最终状态','推进虚拟时钟至截止时间后，确认无悬挂请求或重复交付'),
'recovery-route':('故障切换与回切','本地策略快照 → 路由日志 → 交付台账','允许目标、隐私约束、健康信号与回滚版本','按尝试还原实际目标、权限和计费边界，标记被拒绝的分支','恢复初始策略并重放健康信号，复查误路由和重复交付'),
}

def task_flow(t,c,s):
    feature,path,fields,trace,reset=PATHS[t['scene']]
    local=t['id'].startswith('R') or t['id']=='T04'
    route='本地采样策略 → 索引 → 归档' if t['id']=='T04' else path
    entry='在隔离环境载入场景与初始状态' if local else '核对测试身份、工作区及可操作范围，记录开始时间'
    logging='后台按本轮编号查询，记录命中与漏项，保留脱敏明细'
    if not local:
        logging='用本轮请求编号或配置对象和时段复查。查不到时记录空结果与筛选条件'
    return dict(feature=feature,console=route,join=fields,sequence=[
        [entry,s['setup'],'记录基线，包含'+fields+'。'],
        [c['normal'],'记录前端可见结果、时间及关联编号，区分已提交和已交付。'],
        [c['variant'],'保留对照条件与实际差异，标明样本、模拟或现场来源。'],
        [('进入隔离后台 · ' if local else '进入 Dashboard · ')+route,logging,c['check'],trace+'。'],
        [c['retest'],reset+'。'],
        [c['target'],'核对同一对象和时段的前后台结果，缺少一侧时标为待核。'],
        [s['proof'],'保存步骤、来源、复测差异与修复建议。核对临时文件和权限已清理。']
    ])

def project(suite,extra,design):
    """Upgrade the delivered catalog without changing the historical frozen task files."""
    from copy import deepcopy
    base,ext=deepcopy(suite),deepcopy(extra)
    base['lanes']['public']='公开入口与后台复查'
    roles={
        'backend':'使用隔离副本和合成数据。授权请求逐笔核账，故障只在本地重放。',
        'oncall':'可只读核对授权日志。禁止制造线上限流、触发真实故障或提交扩容。',
        'platform':'核对授权后台及配置副本，未获授权不发布新策略。',
        'cto':'核对公开说明和测试空间设置，证据不足时不作合规承诺。',
        'fp':'查看授权用量与预算，未经许可不充值、不绑卡、不保存限额。'}
    for role in base['roles']:
        if role['id'] in roles:role['boundary']=roles[role['id']]
    base['access'].update(public='从公开入口开始，接续授权请求或配置检查与后台核验',
        replay='复核脱敏材料和对应后台明细，样本与现场分开记录',isolated='隔离环境执行，核对服务端日志及恢复状态')
    base['controls'].update(budget='按授权范围完成前台、对照、后台、复测。只读限制、超出预算或缺少权限时保留缺口。',
        grading='三项业务条件与后台核验分开判定。缺少对应后台证据或恢复记录时，整项不得标为完成。')
    for t in base['tasks']+ext['tasks']:
        p=design[t['id']]
        if t['access']=='public':
            t['goal']=t['goal'].replace('，暂时不运行','')+'在后台核对'+p['area']+'，保留可追溯的前后结果。'
        if t['id']=='G01':t['title']='从官网示例到首笔调用与对账'
    return base,ext
