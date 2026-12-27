"""Derive a minimal, cross-round timeline from public redacted receipt ledgers.

The last step of a dispatch is delivery. An invitation is never proof of membership.
"""
from datetime import datetime
import json
import re

from .protocol import require,content,digest,SECRETS

A='JB-20261220-Test-A'
NEXT='JB-20261220-R2-A'
CONTROL='JB-20261220-R2-B'
SPECS=[
    (1,'requesty','pair-alias-declined',A,'邀请被拒','已有账号的加号地址被判定为重复。未发邮件，未授予角色。',
     {'rejected':True,'duplicate':True,'emailsSent':0,'rolesGranted':0,'invite0':True,'noPending':True}),
    (1,'requesty','pair-direct-sent',A,'改用独立地址','向另一受控邮箱发出一封普通成员邀请。',
     {'successNotice':True,'confirmedRecipient':True,'matches':1,'member':True,'admin':False,'pending':True}),
    (1,'requesty','pair-member-roster',A,'成员在场','普通成员视图显示两人。未见邀请或角色编辑入口。',
     {'rows':2,'ownerAdmin':True,'memberRole':True,'self':True,'canInvite':False,'hasRoleControls':False}),
    (1,'requesty','pair-cleanup',A,'退出后核对','成员自行退出。管理员刷新确认剩一名管理员，待处理邀请为零。',
     {'memberCount':1,'pendingCount':0,'selfLeave':True,'reloaded':True,'ownerOnly':True}),
    (1,'infron','pair-sent',A,'发出邀请','以受控别名发出一次普通成员邀请。',
     {'matchingRecipient':True,'pendingCount':1,'one':True,'member':True,'invitedByOwner':True}),
    (1,'infron','pair-member-scope',A,'独立登录','核对普通成员身份和 A 团队。B 团队未出现在侧栏。',
     {'member':True,'separateIdentity':True,'approvedMemberVisible':True,'aActive':True,'bSidebar':False}),
    (1,'infron','pair-member-roster',A,'成员在场','名册显示所有者和普通成员。成员无编辑角色入口。',
     {'rows':2,'ownerRole':True,'memberRole':True,'canInvite':False,'canEditRole':False}),
    (1,'infron','pair-cleanup',A,'移除后核对','所有者移除成员，刷新确认只剩一名所有者，待处理邀请为零。',
     {'memberCount':1,'pendingCount':0,'memberRemoved':True,'revocationByOwner':True,'ownerOnly':True,'reloaded':True}),
    (2,'openrouter','members','Personal','个人工作区','本轮未邀请其他成员，未进入已有业务组织。未测试别名注册。',
     {'scope':'Personal','workspaceAInvites':0,'workspaceBInvite':False,'authorizedOrganization':False,
      'otherOrganizationOpened':False,'invited':False}),
    (2,'requesty','member-invite',NEXT,'核对范围','两轮主账号与成员分工互换。仅授权 A，使用完整邮箱。',
     {'role':'member','single':True,'noAlias':True,'scope':'A only','authorized':True}),
    (2,'requesty','member-sent',NEXT,'已发出','普通成员邀请共一封，未重发。',
     {'count':1,'matched':True,'ordinary':True,'admin':False,'resend':False}),
    (2,'requesty','member-inbox',NEXT,'邮件已到达','收件箱找到一封匹配邀请。送达本身不能证明已加入。',
     {'matches':1}),
    (2,'requesty','member-scope',NEXT,'独立登录后核对组织','成员的组织切换器中 A 已激活。本轮 A、B 两个组织里只列出 A。',
     {'identity':'member','confirmed':True,'active':'A','menu':'A','choices':1}),
    (2,'requesty','member-access',NEXT,'检查可见入口','可进入日志与密钥页。该视图未见 B、账单和管理员入口。未尝试越权访问。',
     {'identity':'member','A':True,'B':False,'admin':False,'billing':False,'logs':True,'keys':True}),
    (2,'requesty','member-logs',NEXT,'核对两次请求','普通成员可查到主账号发起的两条合成请求，共 425 个令牌。时间、用量和费用均匹配。',
     {'identity':'member','two':True,'noRows':False,'route':'/logs','canFilter':True}),
    (2,'requesty','member-G11-detail',NEXT,'查看流式详情','页面明确提示未记录消息。仍有首个令牌时延与用量，Manage logging 指向密钥页。',
     {'identity':'member','privacy':True,'hasFirstToken':True,'hasUsage':True,'loggingPath':True,'debug':False}),
    (2,'requesty','member-keys',NEXT,'检查日志设置入口','密钥列表为空，页面提供创建入口。没有创建密钥，未见全局调试或留存设置。',
     {'identity':'member','keyPage':True,'empty':True,'buttons':2,'disabled':0,'debug':False,'compliance':False}),
    (2,'requesty','member-roster',NEXT,'确认两人角色','管理员与普通成员各一人。当前身份标为普通成员，名册未见邀请或角色编辑控件。',
     {'identity':'member','members':[2],'primary':True,'member':True,'permissions':False}),
    (2,'requesty','member-left',NEXT,'确认主动退出','普通成员确认组织名称后退出。页面显示退出成功。此时尚未从管理员端复核。',
     {'identity':'member','explicit':True,'form':False}),
    (2,'requesty','member-before-refresh',NEXT,'刷新前仍有旧条目','切换器中仍列出 A，显示未激活。没有尝试重新进入，不能推断权限仍有效。',
     {'identity':'member','linked':True,'inactive':True,'active':False,'attemptedEntry':False}),
    (2,'requesty','member-exit',NEXT,'刷新后复查','同一成员会话刷新后，切换器中本轮的 A 和 B 均不可见。',
     {'identity':'member','refresh':True,'removed':True,'leftConfirmed':True,'ready':True,
      'listedBeforeReload':True,'absentA':True,'absentB':True,'choices':0}),
    (2,'requesty','pair-cleanup',NEXT,'管理员复查','主账号重新登录并刷新，名册只剩管理员一人，Invitations 数量为零，页面也明确列出没有邀请。',
     {'identity':'primary','reloaded':True,'memberCount':1,'pendingCount':0,'ownerOnly':True,
      'memberRemoved':True,'invitationsEmpty':True,'memberSessionSignedOut':True}),
    (2,'requesty','pair-admin-plan',NEXT,'确认账单标识','账单页显示 Standard、Prepaid，可用余额为零，未见交易记录。页面未直接写明 pay-as-you-go 或 Enterprise。',
     {'identity':'primary','standard':True,'prepaid':True,'zero':True,'noTransactions':True,
      'explicitPayg':False,'explicitEnterprise':False}),
    (2,'requesty','pair-logs-after',NEXT,'退出后核对模型日志','管理员仍可查到同样两条合成请求。时间、用量和费用与调用回执匹配。',
     {'identity':'primary','two':True,'route':'/logs','noRows':False}),
    (2,'requesty','pair-audit',NEXT,'查看组织审计','从 Compliance 进入 Audit logs。两条事件均对应主账号的临时密钥，一次创建、一次删除。',
     {'identity':'primary','two':True,'initialView':True,'route':True,'memberEvent':False}),
    (2,'requesty','pair-audit-window',NEXT,'确认审计时间窗','时间范围选中 7d。初始列表有两条事件，Org members 尚未勾选。',
     {'identity':'primary','week':True,'orgFilter':True,'checked':'false','table':2}),
    (2,'requesty','pair-audit-options',NEXT,'核对筛选范围','Filter → Type → Org members 只有四类更新，分别对应用户并发、限额、权限和角色。',
     {'identity':'primary','onlyFour':True,'allListed':True,'noRosterActions':True,
      'categories':['in flight rate limit','user limit','permissions','role']}),
    (2,'requesty','pair-audit-filter',NEXT,'筛选成员相关事件','选中该组全部四类，搜索框留空。页面显示 No audit logs found。这一筛选无法确认成员何时加入或退出。',
     {'identity':'primary','week':True,'allOrgMembers':True,'blankSearch':True,'listed':True,'route':True}),
    (2,'requesty','pair-audit-restored',NEXT,'复原审计视图','撤销成员类型筛选，两条密钥事件重新出现。时间范围保持 7 天。',
     {'identity':'primary','week':True,'twoEvents':True,'noFilter':True}),
    (2,'requesty','pair-admin-users',NEXT,'交叉核对用户清单','Admin Panel → Users 的总人数和表格均为一人，仅有主账号。',
     {'identity':'primary','users':True,'count':1,'total':True,'primary':True,'testMember':False,'emptySearch':True}),
    (2,'requesty','pair-services',NEXT,'检查独立凭据','Service accounts 列表为空。页面说明服务账号可持有独立于个人的密钥。未创建任何服务账号。',
     {'identity':'primary','here':True,'empty':True,'canCreate':True}),
    (2,'requesty','pair-B-roster',CONTROL,'核对对照组织','B 只有原管理员一人，待处理邀请为零，未见测试成员。',
     {'identity':'primary','ownerOnly':True,'memberCount':1,'pendingCount':0,'memberAbsent':True}),
    (2,'requesty','pair-B-verified',CONTROL,'核对对照记录','B 的密钥、服务账号与模型日志均为空。',
     {'identity':'primary','noKeys':True,'noServices':True,'noLogs':True}),
    (2,'requesty','pair-A-restored',NEXT,'恢复测试组织','已切回 A。管理员的切换器中仍可见 A 和 B。',
     {'identity':'primary','confirmed':True,'menu':'A','active':'A','choices':2}),
]


def projection(first,second):
    history=[]
    for number,site,tag,workspace,stage,note,expected in SPECS:
        key=f'workspaces/{site}-{tag}.json'
        source=(first if number==1 else second).get(key,{})
        values=source.get('fields',{})
        require(source.get('name')==key and
                all(type(values.get(k)) is type(v) and values[k]==v for k,v in expected.items()),
                '成员证据状态不符 '+key)
        if workspace!='Personal':
            require(values['space' if number==1 else 'workspace']==workspace,'成员工作区不符')
        if tag=='pair-alias-declined':
            require('subaddresses belonging to an existing account' in values['rule'],'邮箱拒绝原因不一致')
        if number==2 and tag=='member-scope':
            info=second.get('workspaces/requesty-member-identity.json',{}).get('fields',{})
            require(info.get('identity')==info.get('role')=='member' and info.get('matched') is True and
                    info['at']<values['at'],'未独立核对成员身份')
        if number==2 and tag in ('member-logs','pair-logs-after'):
            rows=values.get('rows',[])
            require(len(rows)==2 and {r.get('task') for r in rows}=={'G03','G11'} and
                    all(r.get('counts')==[21,189 if r['task']=='G03' else 194] and
                        all(r.get(k) is True for k in ('sameClock','sameUsage','sameCharge','testKey','zero','success'))
                        for r in rows),'成员端请求与原始合成回执不匹配')
        if number==2 and tag=='pair-audit':
            rows=values.get('rows',[])
            require(len(rows)==2 and all(r.get('primary') is True and r.get('matches') is True for r in rows)
                    and {(r.get('created'),r.get('deleted')) for r in rows}=={(True,False),(False,True)},
                    '密钥审计记录不完整')
        if number==2 and tag=='pair-cleanup':
            for suffix,k,value in [('primary-return-identity','matched',True),('pair-owner-reload','active','A'),
                                   ('pair-A-invites','invitations',0),('member-out','signedOut',True)]:
                fields=second.get('workspaces/requesty-'+suffix+'.json',{}).get('fields',{})
                require(type(fields.get(k)) is type(value) and fields[k]==value and fields['at']<values['at'],
                        '管理员复核准备条件缺失')
        if number==2 and tag=='member-roster':
            for role,flags in [('primaryRow',(False,True,False)),('memberRow',(True,False,True))]:
                row=values.get(role,{})
                require(all(row.get(k) is v for k,v in zip(('self','admin','member'),flags,strict=True))
                        and row.get('other') is False,'成员身份与角色不匹配')
        if tag=='member-inbox':
            require(values['verified'].keys()=={'role','host','scope','mail','time'} and
                    all(values['verified'].values()),'收件人或邀请邮件未核实')
        history.append({'round':number,'site':site,'workspace':workspace,'stage':stage,'note':note,
                        'receipt':key,'sha256':source['sha256'],'at':values['at']})
    return validate(history)


def validate(history):
    require(isinstance(history,list) and len(history)==len(SPECS) and not SECRETS.search(content(history)),
            '成员时间线范围有误')
    last={}
    for row,(number,site,tag,workspace,stage,note,_) in zip(history,SPECS,strict=True):
        key=f'workspaces/{site}-{tag}.json'
        require(set(row)=={'round','site','workspace','stage','note','receipt','sha256','at'} and
                type(row['round']) is int and row['round']==number and row['site']==site
                and row['workspace']==workspace and row['stage']==stage and row['note']==note
                and row['receipt']==key and re.fullmatch(r'[a-f0-9]{64}',row['sha256']),
                '成员回执范围有误')
        at=datetime.fromisoformat(row['at'])
        require(at.utcoffset() is not None and (site not in last or at>last[site]),'成员时间线顺序不符')
        last[site]=at
    return history


def from_archives(folders):
    ledgers=[]
    for folder,rel in zip(folders,['audit/scopes.json','receipts.json'],strict=True):
        p=folder/rel
        require(p.is_file() and not p.is_symlink(),'未找到成员回执清单')
        raw=p.read_bytes()
        match=[l for l in (folder/'manifest.sha256').read_text().splitlines() if l.endswith('  '+rel)]
        require(match==[digest(raw)+'  '+rel],'成员回执与原清单不一致')
        ledgers.append(json.loads(raw))
    first,second=ledgers
    by_name={row['name']:row for row in first}
    require(len(by_name)==len(first),'首轮成员证据重复')
    return projection(by_name,second['events'])
