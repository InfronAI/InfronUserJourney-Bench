"""Only a measured assertion for every criterion can replace the published result."""
from datetime import datetime
import re

from .protocol import require

PASS = '没问题'
FAIL = '有问题'


def evaluate(criteria, observations):
    """Bind each measured result to the original wording in the test plan."""
    require(len(criteria) == len(observations) == 3, '三条验收条件必须逐一取证')
    return [dict(expected=expected, actual=actual, met=met, proof=proof)
            for expected, (met, actual, proof) in zip(criteria, observations, strict=True)]


def verdict(assertions):
    require(len(assertions) == 3 and all(type(c.get('met')) is bool for c in assertions),
            '缺少验收结论')
    return PASS if all(c['met'] for c in assertions) else FAIL


def validate(row, question):
    key = row['id']
    tests = row['assertions']
    require(key == question['id'] and row['status'] == verdict(tests)
            and [c['expected'] for c in tests] == question['criteria'],
            '结论与当前验收条件不一致 '+key)
    require(len({c['actual'] for c in tests}) == 3 and
            all(isinstance(c[k], str) and c[k].strip() and c[k] != c['expected']
                for c in tests for k in ('actual', 'proof'))
            and row['scope'].strip() and row['next'].strip()
            and datetime.fromisoformat(row['reviewedAt']).tzinfo, '缺少实测值、来源或处理建议 '+key)
    film = row['recording']
    require(film['movie'].endswith('.mp4') and film['record'].endswith('.json')
            and 60000 <= film['durationMs'] <= 180000
            and re.fullmatch('[a-f0-9]{64}', film['sha256'])
            and min(film['pages'], film['clicks'], len(film['steps'])) >= 20
            and all(s['seq'] == i and s['label'].strip() and 0 <= s['ms'] <= s['still'] < film['durationMs']
                    for i, s in enumerate(film['steps'], 1)), '缺少完整实验录像或时间轴 '+key)
    for s in tests:
        require(not re.search('部分核验|仅隔离|待验证|未实测|尚未核实', s['actual']), '不完整的验收记录 '+key)
    require(row.get('calls') or row.get('receipts') or row.get('samples') or row.get('observations')
            or row.get('presetReview') or row.get('directory'), '缺少实测证据 '+key)
    return row

