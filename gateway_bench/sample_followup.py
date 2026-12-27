"""Moderator notes for the gaps in the 2.1 sample answers. Original marks stay immutable."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re

from .protocol import content, digest, require
from .replay import log_checks, polling, queue_checks, request_checks

FILE = 'extension/sample-followup.json'
LABELS = {'demo': '本地对照', 'calc': '样本复算', 'guide': '取证指引'}


def missing_index(card):
    rows = card['materials'][0]['rows']
    indices = {int(row[0]) for row in rows}
    order = re.search(r'返回索引 ([\d、]+)', card['fixture'])[1]
    returned = [int(i) for i in order.split('、')]
    require(indices == set(range(len(rows))) and len(set(returned)) == len(returned)
            and set(returned) == {int(row[0]) for row in rows if row[2] == '成功'},
            'M08 索引越界、重复或与回执不符')
    missing = indices.difference(returned)
    require(len(missing) == 1, 'M08 必须恰好缺一项')
    return f'首批返回 {order}，只缺原索引 {missing.pop()}。补批返回的局部索引 0 应映回该项。两批合并后应有 {len(indices)} 个唯一索引。'


def calculations(cards):
    """Use the same rows shown to the participant. Never fill in an unreported charge."""
    def lines(tid):
        return [row[0] for row in cards[tid]['materials'][0]['rows']]

    def amounts(line):
        return [Decimal(value) for value in re.findall(r'\$(\d+(?:\.\d+)?)', line)]

    balance, reset = lines('F08')
    _, spent, limit, _, _ = amounts(balance)
    utc = datetime.strptime(reset.split('重置 ')[1], '%Y-%m-%d %H:%M UTC').replace(tzinfo=timezone.utc)
    local = utc.astimezone(timezone(timedelta(hours=8)))
    image, text = lines('F11')
    _, encoded, maximum = [Decimal(n) for n in re.findall(r'([\d.]+) MB', image)]
    tokens, window = map(int, re.findall(r'\d+', text.replace(',', '').split('输入 ')[1]))
    _, completed, timeout = [datetime.strptime(line[:8], '%H:%M:%S') for line in lines('F16')]
    delta = int((timeout - completed).total_seconds())
    estimate, actual = amounts(lines('F17')[-1])
    first, second, hold = amounts(' '.join(lines('F18')))
    return {
        'M08': missing_index(cards['M08']),
        'F08': f'甲剩余 {limit} − {spent} = {limit-spent} 美元。{utc:%Y-%m-%d %H:%M} UTC 对应北京时间 {local:%Y-%m-%d %H:%M}。',
        'F11': f'甲内嵌后约超出 {encoded-maximum} MB。乙仅输入就超出 {tokens-window} 个令牌，尚未预留输出。',
        'F16': f'服务端完成比客户端超时早 {delta} 秒。时间差可以解释界面仍在等待，无法证明刷新后只有一张工单。',
        'F17': f'回执比预估高 {actual-estimate} 美元，是预估的 {actual/estimate} 倍。模型和供应方都变了，差额无法单独归因。',
        'F18': f'两次提交共结算 {first+second} 美元。若只应交付一次且以首笔为准，待核差额为 {second} 美元。暂扣 {hold} 美元另列。',
    }


def review(packet, samples, tasks):
    """Called after validating the frozen packet, task equivalence and answer hashes."""
    cards = packet['cards']
    expected = {(tid, i) for tid, row in samples.items()
                for i, mark in enumerate(row['marks'], 1) if mark != '+'}
    require(packet['revision'] == '2.1' and set(samples) == {k for k, t in tasks.items() if t['access'] == 'replay'},
            '样本补查的题库版本或范围不符')
    def rows(tid):
        return cards[tid]['materials'][0]['rows']

    jobs, expiry = polling(rows('M17'))
    demos = {'M17': jobs, 'F05': request_checks(rows('F05')),
             'F10': queue_checks(rows('F10')), 'T11': log_checks(rows('T11'))}
    values = calculations(cards)
    items = []

    def add(tid, number, kind, result, action):
        source = samples[tid]
        require((tid, number) in expected and kind in LABELS and result.strip() and action.strip()
                and source['marks'][number-1] == '~', '补查与原样本判据不符或重复 ' + tid)
        expected.remove((tid, number))
        items.append({'task': tid, 'number': number, 'criterion': tasks[tid]['criteria'][number-1],
                      'kind': kind, 'result': result, 'next': action,
                      'material': source['material'], 'answer_sha256': source['output_sha256']})

    add('M08', 3, 'calc', values['M08'],
        '按原索引去重写入。按批次号去重后将两批同单位用量相加，分别保留失败项的计量状态。缺任一批回执时总量待核。')
    add('M10', 2, 'guide', '两种输入标注了相同摘要，但样本没有 MIME 类型或原始字节。',
        '只在本机核对原文件类型、内嵌声明和解码后的文件类型，再比较解码前后对应的文件摘要。任一不符就停止。')
    add('M10', 3, 'guide', '内嵌样本的金额为 37.20，链接在取图阶段返回 403。样本没有两次尝试的计费状态。',
        '按取图与识别两次尝试分别查用量、结算状态和交易别名。同一笔结算只计一次。另用标注值核对金额，不能把票面金额计入调用费。')
    add('M17', 2, 'demo', '只模拟一次提交。每 2 分钟查询一次，最多等 4 分钟，第二次查询在 09:04 看到完成。',
        '观察截止前仍未完成和首次查询已过期两种情况。保留作业编号，未确认受理状态时先对账。')
    add('M17', 3, 'calc', f'作业 A 的链接于 {expiry} 到期。09:11 时链接已失效，作业仍为完成状态。',
        '用原作业号在任务详情查结果摘要和重新取回方式，再从用量或账单明细核实金额。链接失效不触发重新生成。')
    add('F01', 2, 'guide', '服务仍读 v1，终端已用 v2。样本只证明引用不同，未给出撤销记录。',
        '按版本别名核对服务重载时间和凭据状态记录。只有明确的撤销事件才能确认撤销。不要显示凭据值或自动重试。')
    add('F03', 3, 'guide', '同路径的对照模型可用，只能确认路径。旧标识从目录消失的原因仍待核实。',
        '逐项比较原任务要求与候选模型的输入输出模态、上下文、工具和结构化输出支持。记录目录版本和缺失项，证据不足时停止切换。')
    add('F04', 1, 'guide', '400、171 毫秒和零片段能定位失败阶段。样本没有跨视图关联标识。',
        '在同一工作区按时间、模型和流式标记缩小范围，用同一脱敏关联标识连接客户端与上游回执。只有相近时间时保留未关联。')
    add('F04', 3, 'guide', '回执缺少具体原因，无法据此认定流式参数有误。',
        '本地固定模型、输入和客户端版本，只切换流式标记。给支持方的草稿列出时区、时间、版本、关联别名、两组状态和首块计数。缺项写明未知，不附正文。')
    add('F05', 3, 'demo', '本地检查先得到 405 和 415。甲改为 POST，乙改为 application/json，两个合成请求均通过。',
        '用相同的合成 JSON 对象分别切换单个字段。这里只检查本地方法、类型与解码结果，未向接口提交。')
    add('F06', 2, 'guide', '回执指出第三项 tools[2].function.parameters.type 应为 object。没有页面示例的证据。',
        '核对对应版本的工具定义示例及字段路径，保留页面标题和定位步骤。只改第三项的类型，复查其余两项及顺序。')
    add('F07', 3, 'guide', '费用归组织甲，组织余额为零。个人余额和未用完的单键额度不能补足组织余额。',
        '暂停付费请求。由组织甲有账务权限的财务管理员核对归属、预留和所需额度，再按组织审批流程处理。不要触发充值。')
    add('F08', 3, 'calc', values['F08'],
        '预警只通知，硬上限会阻断。等重置后复核甲的可用额，若需调整则交预算管理员审批。禁止换键绕过。')
    add('F10', 3, 'demo', '队列容量为 1。第 3 条等 5 秒会超时，允许等 6 秒则可在第 8 秒开始，4 条都能执行。',
        '记录最长等待、拒绝数和排队超时数。等待上限包含边界，执行时长保持不变。另一个令牌超限样本需单独核对。')
    add('F11', 3, 'calc', values['F11'],
        '只用获准的私有传输方式。在同一标注集上比较替换前后识别正确的关键字段数除以标注字段总数。缺少对照或关键字段丢失时停止。')
    add('F15', 2, 'guide', '甲由项目规则拦截，乙有上游拒答终态。样本没有传输失败的对照回执。',
        '拒答时停止并按原策略申请复核。连接中断且没有终态时先查受理和用量，保留未完成状态。两种情形都不自动重发。')
    add('F16', 3, 'calc', values['F16'],
        '按业务别名 A 只读查询，核对唯一工单数量和终态。刷新后再次比对同一别名与界面状态。数量不为一或无法核实时转人工，不重复建单。')
    add('F17', 2, 'calc', values['F17'],
        '按事件时间核对别名映射、路由规则版本、回退触发条件与各次费用。缺少生效配置时保留原因未知，未确认授权前停止续发。')
    add('F18', 3, 'calc', values['F18'],
        '在组织账单中按业务单、客户端提交和交易别名核对交付次数。若暂扣超过约定期限仍未冲正，由财务管理员携脱敏明细复核。')
    add('T02', 1, 'guide', '详细视图多出 origin、field 和 reason。样本没有标明可见角色。',
        '在同一测试组织对同一条合成回执比较管理员和普通成员可见的字段名。分列未展示与无权访问，无权限样本时保持未知。')
    add('T06', 1, 'guide', '第 14 分钟有诊断字段，第 16 分钟没有。缺少开关审计信息，无法区分自动到期、人工关闭和采样遗漏。',
        '核对原始开关值、到期时刻和关闭事件的操作者类型。若无法确认自动关闭，由测试负责人按原值恢复并刷新复查。')
    add('T06', 2, 'guide', '一条没有诊断字段的新事件无法证明到期后停止了采集。',
        '核对到期后多条同范围事件的发生时间、入库时间和采样标记，确认没有新增诊断字段。旧记录另按保留期限核查。')
    add('T09', 1, 'guide', '有一次检索、两次模型尝试和一次工具执行。只有先后顺序，未给出各层关联标识。',
        '按根操作、节点和尝试别名核对唯一性。每个非根节点必须有且只有一个可追溯到根的父节点。缺失、重复或成环时标注低置信度。')
    add('T11', 2, 'demo', '跨日查询在 00:01:34 UTC 只能看到甲，从 00:01:35 起能看到甲和乙。只看当天仍会漏掉甲。',
        '保留原工作区、UTC 窗口和筛选条件，对比刷新前后结果。此处按入库即可查模拟，线上仍需实际复查回执。')

    require(not expected and {r['task'] for r in items if r['kind'] == 'demo'} == demos.keys(),
            '样本补查缺少判据或演练')
    counts = Counter(r['kind'] for r in items)
    return {'scope': 'sample-followup', 'revision': packet['revision'], 'labels': LABELS,
            'source_sha256': digest(content(samples).encode()),
            'summary': {'tasks': len({r['task'] for r in items}), 'criteria': len(items),
                        'counts': dict(counts), 'settings': sum(len(d['cases']) for d in demos.values())},
            'items': items, 'demos': demos}
