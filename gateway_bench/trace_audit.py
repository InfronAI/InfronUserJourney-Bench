"""Local readback of a single run's sanitized evidence. No provider access or writes."""
import hashlib
import json
import sqlite3
from collections import Counter
from datetime import datetime
from decimal import Decimal
from contextlib import closing
from .protocol import require, content


def check_call(event, log):
    require(event['ref'] == log['ref'] and event['id'] == log['id'] and log['http'] == 200,
            '回执与计费日志不对应')
    cost = Decimal(log['real_cost_usd'])
    require(cost == Decimal(log['costUsd']) == Decimal(event.get('costUsd',cost))
            and 0 <= cost <= Decimal(event['reserved']), '计费金额不匹配')
    inp = event.get('prompt_tokens',event.get('input_tokens'))
    out = event.get('completion_tokens',event.get('output_tokens'))
    require(inp is None or inp + event.get('cache_read_input_tokens',0) == log['prompt_tokens'],
            '输入用量不匹配')
    require(out is None or out == log['completion_tokens'],'输出用量不匹配')
    require(event['http'] != 200 or event.get('checks') and
            all(event['checks'].values()) == event['pass'], '成功响应缺少业务断言')
    return dict(matched=True,checkedAt=log['at'],input=log['prompt_tokens'],
                output=log['completion_tokens'],meteredUsd=format(cost,'.6f'))


def indexed_readback(case, documents, prefix):
    """Index two scopes, add a collision on the local alias, replay the writes and verify isolation."""
    require(documents and all(documents.values()), '没有本轮材料')
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('create table log (owner text, ref text, body text, primary key(owner,ref))')
        rows=[(case,ref,content(body)) for ref,body in documents.items()]
        db.execute('insert into log values (?,?,?)',('control',rows[0][1],'{}'))
        db.executemany('insert into log values (?,?,?)',rows)
        db.commit()
        def by(owner,key):
            return db.execute('select body from log where owner=? and ref=?',(owner,key)).fetchone()
        require(not by(case,'missing'),'未命中查询返回了其他记录')
        require(by('control',rows[0][1]) != by(case,rows[0][1]),'范围隔离不符')
        count = db.total_changes
        db.executemany('insert or ignore into log values (?,?,?)',rows)
        require(db.total_changes == count, '重复导入产生额外记录')
        db.commit()
        recovered={ref:json.loads(by(case,ref)[0]) for ref in reversed(documents)}
        require(recovered==documents, '复查结果与输入不一致')
        db.execute('begin')
        db.execute('delete from log where owner=?',(case,))
        require(not by(case,rows[0][1]),'事务内清理失败')
        db.rollback()
        require(all(by(case,ref)==(body,) for _,ref,body in rows),'回滚后校验失败')
        return dict(scope=prefix,matched=len(rows),negativeHits=0,duplicateWrites=0,
                    restored=len(rows),sha256=hashlib.sha256(content(recovered).encode()).hexdigest())


def reconcile(live, study, runs):
    """Match ledger windows separately from the total movement on the shared account."""
    rows=live['rows']
    budget=live['budget']
    require(len({r['ref'] for r in rows})==len({r['id'] for r in rows})==len(rows),'重复的请求标识')
    require(all(r['billing']['matched'] and Decimal(r['billing']['meteredUsd'])==Decimal(r['costUsd'])
                and (r['responseUsd'] is None or Decimal(r['responseUsd'])==Decimal(r['costUsd']))
                and 0<=Decimal(r['costUsd'])<=Decimal(r['reserved']) for r in rows),
            '逐笔费用与回执或预留额度不符')
    offset=0
    end=None
    for window in budget['windows']:
        sample=rows[offset:offset+window['count']]
        left,right=(datetime.fromisoformat(window[k]) for k in ('beforeAt','afterAt'))
        require((end is None or left==end) and all(left<=datetime.fromisoformat(r['at'])<=right for r in sample),
                '请求不在指定的对账时间窗')
        end=right
        require(sample and len(sample)==window['count'] and
                (sample[0]['id'],sample[-1]['id'])==(window['firstCall'],window['lastCall']),
                '对账窗口与请求编号不匹配')
        charges=sum(Decimal(r['costUsd']) for r in sample)
        require(charges==Decimal(window['meteredUsd']) and
                charges+Decimal(window['unattributedUsd'])==Decimal(window['balanceChangeUsd']),
                '窗口账单与余额差异未说明')
        offset+=len(sample)
    cost=sum(Decimal(r['costUsd']) for r in rows)
    require(offset==len(rows) and cost==Decimal(budget['spentUsd']) and
            cost+Decimal(budget['unattributedUsd'])==Decimal(budget['balanceChangeUsd'])==
            sum(Decimal(w['balanceChangeUsd']) for w in budget['windows']) and
            cost+Decimal(budget['previousMeteredUsd'])==Decimal(budget['cumulativeMeteredUsd'])
            <=Decimal(budget['limitUsd']), '累计测试预算或余额差额不符')
    coverage=study['coverage']
    clips=[group[live['subjectId']] for group in runs.values() if live['subjectId'] in group]
    require(len(study['rows'])==coverage['planned']==coverage['attempted'] and len(clips)==coverage['recorded'] and
            len(rows)==budget['matchedLogs']==coverage['calls'] and
            sum(len(x['steps']) for x in clips)==coverage['steps'] and
            sum(x['backend']['kind']=='isolated' for x in clips)==coverage['isolatedOnly'] and
            sum(x['state']=='done' for x in clips)==coverage['complete'] and
            sum(bool(x['measurements']) for x in clips)==coverage['productEvidence'] and
            all((x['backend']['kind']=='isolated') == (not x['measurements']) for x in clips),
            '实测来源与覆盖清单不一致')
    for clip in clips:
        require(any(s['source']!='public' for s in clip['segments']) and
                (clip['state']!='done' or (clip['measurements'] and all(
                    s['source'] not in ('部分','受限') for s in clip['verification']['steps']))),
                '纯前台片段或证据不足的完成判定 '+clip['task'])


def verify_features(study,live,plans):
    from .branch_checks import evaluate
    index=study['featureIndex']
    rows=index['rows']
    require(len(set(x['url'] for x in rows))==len(rows) and
            Counter(x['source'] for x in rows)==index['counts'],'重复的文档或证据来源计数错误')
    calls={r['id']:r for r in live['rows']}
    for i,row in enumerate(rows,1):
        t=row['task']
        require(row['number']==i and row['url'].startswith('https://infronai.gitbook.io/docs/')
                and row['scope'] and (t in plans if row['source'] not in ('已归档','目录说明','范围外') else t is None),
                '文档与用例映射缺失')
        require((row['source']=='真实调用')==bool(row['calls']) and
                all(k in calls and t in calls[k]['tasks'] for k in row['calls']),'功能缺少直接关联的请求')
    branches={k for k,v in plans.items() if v.get('branch')}
    require(len(branches)==study['coverage']['fixedBranches'] and set(study['extraChecks'])<=branches
            and evaluate(live,study)==study['extraChecks'],'补充核验与实测材料不匹配')
