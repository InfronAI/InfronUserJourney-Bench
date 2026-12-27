"""Bracket a provider switch from like-for-like calls, without assuming monotonic routing."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
import json
import time

STREAK = 5
MAX_SAMPLES = 32
PERIOD = 1.0
LIMIT = Decimal('0.005')


def window(rows, target, start):
    """Use dispatch timestamps. A first hit alone is insufficient to declare stability."""
    if target not in ('openai','azure') or not rows:
        raise ValueError('invalid target or missing samples')
    offsets = []
    seen = set()
    for row in rows:
        stamp = datetime.fromisoformat(row['at'])
        delay = round((stamp-datetime.fromisoformat(start)).total_seconds()*1000)
        if (delay<0 or (offsets and delay<=offsets[-1]) or row['ref'] in seen or
                row['http']!=200 or not row['billMatched'] or row['providerSeen'] not in ('openai','azure') or
                not all(row['checks'].get(k) for k in ('输出','模型','服务等级'))):
            raise ValueError('invalid timing sample')
        offsets.append(delay)
        seen.add(row['ref'])
    first = next((i for i,row in enumerate(rows) if row['providerSeen']==target),None)
    old = [i for i,row in enumerate(rows) if row['providerSeen']!=target]
    after = old[-1]+1 if old else 0
    tail = len(rows)-after
    return dict(target=target,zero=start,offsets=offsets,oldCount=len(old),tail=tail,
                firstMs=offsets[first] if first is not None else None,
                lastOldMs=offsets[old[-1]] if old else None,
                stableMs=offsets[after] if tail>=STREAK else None,
                reverted=first is not None and any(i>first for i in old),
                ids=[row['id'] for row in rows])


def check_budget(folder, reserve):
    # Reserve each in-flight call at its upper bound until its own bill is known.
    spent = Decimal(0)
    for file in (folder/'events').glob('*.json'):
        event = json.loads(file.read_text())
        amount = Decimal(event['meteredUsd']) if event.get('billMatched') else reserve
        if not 0<=amount<=reserve:
            raise ValueError('invalid charge')
        spent+=amount
    if spent+reserve>LIMIT:
        raise ValueError('timing budget')


def sample(folder, index, send, reserve):
    """One dispatch per second at most, including PS7/PS9. Do not retry transport errors."""
    target = {7:'openai',9:'azure'}[index]
    rows, pending = [], []
    with ThreadPoolExecutor(max_workers=4) as pool:
        last=None
        for n in range(MAX_SAMPLES):
            if last is not None:
                time.sleep(max(0, last+PERIOD-time.monotonic()))
            while pending and (pending[0].done() or len(pending)==4):
                rows.append(pending.pop(0).result())
            if len(rows)>=STREAK and all(r['providerSeen']==target for r in rows[-STREAK:]):
                rows.extend(job.result() for job in pending)
                pending.clear()
                if all(r['providerSeen']==target for r in rows[-STREAK:]):
                    break
            # Every submitted job reserves a file synchronously before any network activity.
            check_budget(folder,reserve)
            code = f'PS{index}' if not n else f'PT{index}-{n:02d}'
            with (folder/'events'/(code+'.json')).open('x') as file:
                json.dump(dict(reserved=str(reserve)),file)
            last=time.monotonic()
            pending.append(pool.submit(send,code))
        rows.extend(job.result() for job in pending)
    return rows
