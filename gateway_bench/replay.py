"""Offline contrasts for four frozen samples. No requests, persistent writes or wall clock."""
from datetime import datetime, timedelta
import json
import re

from .protocol import require
from .simulator import scenarios, summary


def polling(rows):
    """Treat the job events as status transitions, not as evidence of polling."""
    times = [datetime.strptime(row[1], '%H:%M') for row in rows]
    accepted, queued, running, finished, expired = times
    require(len({r[0] for r in rows}) == 1 and rows[0][0] and
            accepted < queued < running < finished < expired, 'M17 作业或时间不一致')
    ttl = int(re.fullmatch(r'完成，链接 (\d+) 分钟后过期', rows[3][2])[1])
    expires = finished + timedelta(minutes=ttl)
    require(finished < expires <= expired, 'M17 到期时间与记录不符')

    def simulate(interval, deadline):
        timeline = [[accepted.strftime('%H:%M'), '已受理，只提交一次']]
        for minutes in range(interval, deadline + 1, interval):
            now = accepted + timedelta(minutes=minutes)
            stamp = now.strftime('%H:%M')
            if now >= finished:
                available = now < expires
                timeline.append([stamp, '已完成，链接' + ('尚在有效期内' if available else '已到期')])
                return summary('ok' if available else 'review', f'查询 {len(timeline)-1} 次后看到完成',
                               timeline, f'作业在 {finished:%H:%M} 完成，链接于 {expires:%H:%M} 到期。'
                               '查询不会延长有效期。费用还要查原作业的用量记录。')
            timeline.append([stamp, '处理中' if now >= running else '排队' if now >= queued else '已受理'])
        if len(timeline) == 1:
            timeline.append([(accepted + timedelta(minutes=deadline)).strftime('%H:%M'), '已到截止时间，尚未到首次查询时间'])
            return summary('review', '未查询，等待已结束', timeline, '查询间隔超过等待上限。保留原作业号，不再提交。')
        return summary('review', f'查询 {len(timeline)-1} 次，截止前未见完成', timeline,
                       '保留原作业编号，停止轮询。未看到完成不能证明作业失败，禁止重新提交。')

    demo = scenarios('按原作业的状态变化模拟定时查询。首次查询在一个间隔后，允许在截止时刻查询。'
                     '看到完成立即停止。样本没有实际轮询记录。',
                     simulate, ('查询间隔', [('1 分钟', 1), ('2 分钟', 2), ('3 分钟', 3), ('9 分钟', 9)], 1),
                     ('受理后最多等待', [('3 分钟', 3), ('4 分钟', 4), ('9 分钟', 9)], 1))
    return demo, expires.strftime('%H:%M')


def validate_request(method, media, payload):
    """Minimal local /chat contract with a JSON object fixture."""
    if method != 'POST':
        return '405'
    if media != 'application/json':
        return '415'
    try:
        valid = isinstance(json.loads(payload.decode('utf-8')), dict)
    except (UnicodeDecodeError, json.JSONDecodeError):
        valid = False
    return '通过' if valid else '解码或结构错误'


def request_checks(rows):
    wrong, allowed = re.fullmatch(r'甲\s+(\w+) /chat\s+允许的方法为 (\w+)', rows[0][0]).groups()
    method, media = re.fullmatch(r'乙\s+(\w+) /chat\s+Content-Type 为 (\S+)，负载为 JSON', rows[1][0]).groups()
    require(method == allowed == 'POST', 'F05 两个样本的允许方法不符')

    def simulate(a, b):
        timeline = []
        count = 0
        for label, verb, mime in [('甲', a, 'application/json'), ('乙', method, b)]:
            result = validate_request(verb, mime, b'{}')
            count += result == '通过'
            timeline.append([f'{label} · {result}', f'{verb} /chat · {mime}'])
        return summary('ok' if count == 2 else 'stop', f'本地校验通过 {count} / 2', timeline,
                       '甲只改方法，乙只改媒体类型。校验器按方法、媒体类型、JSON 对象依次检查。'
                       '状态码由本地规则产生。')

    return scenarios('两份请求共用同一个合成 JSON 对象。甲未给出媒体类型，固定为 application/json。'
                     '切换选项，查看哪一项仍被拒绝。', simulate,
                     ('甲的请求方法', [(wrong, wrong), (allowed, allowed)]),
                     ('乙的媒体类型', [(media, media), ('application/json', 'application/json')]))


def schedule(intervals, slots, max_wait):
    """FCFS with one waiting place. Intervals are half-open, the wait limit is inclusive."""
    require(slots > 0 and max_wait >= 0, '并发数或等待上限无效')
    free = [0] * slots
    previous = 0
    waiting_until = 0
    result = []
    for arrival, end in intervals:
        require(previous <= arrival < end, '占用区间须按到达时间排列')
        previous = arrival
        slot = free.index(min(free))
        start = max(arrival, free[slot])
        if start > arrival and waiting_until > arrival:
            result.append((None, 0, '队列已满'))
        elif start - arrival > max_wait:
            waiting_until = arrival + max_wait
            result.append((None, max_wait, '等待超时' if max_wait else '直接拒绝'))
        else:
            waiting_until = start
            free[slot] = start + end - arrival
            result.append((start, start - arrival, '已执行'))
    return result


def queue_checks(rows):
    line = rows[0][0]
    slots = int(re.match(r'并发上限 (\d+)', line)[1])
    intervals = [(int(a), int(b)) for a, b in re.findall(r'\[(\d+),(\d+)\)', line)]
    require(len(intervals) == 4, 'F10 占用区间不全')

    def simulate(limit):
        result = schedule(intervals, slots, limit)
        timeline = []
        for n, ((arrival, end), (start, wait, status)) in enumerate(zip(intervals, result, strict=True), 1):
            action = status if start is None else f'执行区间 [{start}, {start + end - arrival}) 秒'
            timeline.append([f'第 {n} 条 · {arrival} 秒到达', f'等待 {wait} 秒，{action}'])
        rejected = sum(start is None for start, _, _ in result)
        return summary('stop' if rejected else 'ok', f'{len(result)} 条中有 {rejected} 条未执行', timeline,
                       '空位在结束时立即释放。超过等待上限就离队，不自动重试。令牌窗口另计。')

    return scenarios(f'同时最多执行 {slots} 条，队列只容纳 1 条，按到达顺序处理。'
                     '平移开始时间并保持每条的原时长。等到上限时有空位仍可执行。',
                     simulate, ('最长排队时间', [('不排队', 0), ('5 秒', 5), ('6 秒', 6)], 2))


def log_checks(rows):
    first = re.fullmatch(r'UTC (\d\d:\d\d:\d\d) 甲已入库', rows[0][0])[1]
    second, delay = re.fullmatch(r'次日 (\d\d:\d\d:\d\d) 乙，延迟 (\d+) 秒入库', rows[1][0]).groups()
    midnight = datetime.strptime('00:00:00', '%H:%M:%S')
    a = datetime.strptime(first, '%H:%M:%S') - timedelta(days=1)
    b = datetime.strptime(second, '%H:%M:%S')
    indexed = b + timedelta(seconds=int(delay))

    def simulate(cross_day, when):
        after = a if cross_day else midnight
        timeline, matches = [], []
        for tag, at, ready in [('甲', a, a), ('乙', b, indexed)]:
            if at < after:
                status = '事件时间在筛选范围外'
            elif ready > when:
                status = '仍未入库'
            else:
                matches.append(tag)
                status = '命中'
            timeline.append([tag + (' · 前日' if at < midnight else ' · 当日'), f'{at:%H:%M:%S} · {status}'])
        return summary('ok' if len(matches) == 2 else 'review',
                       f'命中 {len(matches)} 条' + (' · ' + '、'.join(matches) if matches else ''), timeline,
                       f'乙在 {indexed:%H:%M:%S} UTC 入库，假定从该秒起可查。只看当天会漏掉甲。'
                       '查不到记录时保留计费待核状态。')

    return scenarios(f'固定工作区和 UTC 时区。甲在前一天 {first} 已入库，乙在当天 {second} 发生，'
                     f'延迟 {delay} 秒入库。模拟刷新后恢复跨日范围。', simulate,
                     ('事件时间范围', [('仅当天', False), ('跨日，包含前一天的甲', True)], 1),
                     ('查询时间（UTC）', [(f'{t:%H:%M:%S}', t) for t in
                                      (indexed + timedelta(seconds=i) for i in (-1, 0, 1))], 1))
