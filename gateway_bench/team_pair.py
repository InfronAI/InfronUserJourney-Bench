"""Temporary team credentials. Only an operator who verified the dashboard may open a round."""
import json
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from .billing_scope import TEAM, SERVICE, MANAGEMENT, team_key
from .connection_tests import InvalidSettings, provider_request
from .local_vault import Keychain, _security

ANALYTICS = 'https://llm.onerouter.pro/v1/analytics/query'
FILE = 'team-finish/private/key-info.json'


def validate(pair):
    if not (pair['team'] == TEAM and pair['role']=='gettrust' and pair['admin'] is True
            and re.fullmatch(r'JB QA [a-f0-9]{12}',pair['name'])
            and pair['management']=='JB MG '+pair['name'][6:]):
        raise InvalidSettings('测试批次或团队不匹配')


def usage(work,vault,request=provider_request):
    pair=json.loads((Path(work)/FILE).read_text())
    validate(pair)
    api,session=team_key(work,vault,with_session=True)
    mg=vault.read(MANAGEMENT,pair['management'])
    if not mg or secrets.compare_digest(mg,api):
        raise InvalidSettings('缺少独立管理密钥')
    def iso(t):
        return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
    # Session identifiers are client labels. A key's display name and dashboard ID
    # were both rejected by the public API. Never put the credential in a filter.
    if session!='jb-'+pair['name'][6:]:
        raise InvalidSettings('测试批次已变化')
    lo=iso(pair['created']/1000)
    hi=iso(time.time())
    if lo>=hi:
        raise InvalidSettings('尚无查询窗口')
    payload=dict(metrics=['usage_cost','total_tokens'],dimensions=['session_id'],
                 filters=[dict(field='session_id',operator='eq',value=session)],
                 time_range=dict(start=lo,end=hi),limit=2)
    code,data=request(ANALYTICS,mg,'chat/completions',payload)
    result=data.get('data') or {}
    rows=result.get('data')
    meta=result.get('metadata',{})
    valid=code==200 and isinstance(rows,list) and meta.get('row_count')==len(rows) and meta.get('truncated') is False
    if valid and any(row.get('session_id')!=session for row in rows):
        raise InvalidSettings('返回范围与本轮不符')
    answer=dict(http=code,validated=valid,rows=len(rows) if valid else None)
    if valid and len(rows)==1:
        from decimal import Decimal
        amount=Decimal(str(rows[0]['usage_cost']))
        tokens=int(rows[0]['total_tokens'])
        if not amount.is_finite() or amount<0 or tokens<0:
            raise InvalidSettings('无效的计费结果')
        answer.update(usd=format(amount,'f'),tokens=tokens)
    return answer


def run(work,action,vault):
    path=work/FILE
    pair=json.loads(path.read_text()) if path.exists() else {}
    def save():
        tmp=path.with_suffix('.new')
        tmp.write_text(json.dumps(pair,ensure_ascii=False))
        tmp.replace(path)
    if action=='begin':
        if pair and pair.get('stage')!='revoked':
            raise InvalidSettings('已有未清理批次')
        if json.loads((work/'private-mail/defaults.json').read_text())['roles']['test']!='gettrust':
            raise InvalidSettings('身份不匹配')
        tag=secrets.token_hex(6)
        pair=dict(role='gettrust',admin=True,team=TEAM,name='JB QA '+tag,management='JB MG '+tag,
                  created=int(time.time()*1000),stage='preparing',saved=[])
        path.parent.mkdir(parents=True,exist_ok=True)
        save()
        return {'prepared':True}
    validate(pair)
    slots=dict(api=(SERVICE,pair['name']),management=(MANAGEMENT,pair['management']))
    if action=='clear-after-revocation' and pair['stage'] in ('preparing','created','revoked'):
        pair.update(stage='revoked',revoked=int(time.time()*1000))
        save()
        for service,name in slots.values():
            if vault.exists(service,name):
                subprocess.run(['/usr/bin/security','delete-generic-password','-s',service,'-a',name],
                               capture_output=True,check=True)
        return dict(cleared=not any(vault.exists(*s) for s in slots.values()))
    if action in slots and pair['stage']=='preparing' and action not in pair['saved']:
        value=sys.stdin.readline().strip()
        if not re.fullmatch(r'[A-Za-z0-9_./=+-]{26,256}',value) or vault.exists(*slots[action]):
            raise InvalidSettings('临时凭据不可用')
        for other in pair['saved']:
            if secrets.compare_digest(value,vault.read(*slots[other])):
                raise InvalidSettings('必须使用两把独立凭据')
        vault.save(*slots[action],value)
        if not secrets.compare_digest(vault.read(*slots[action]),value):
            raise InvalidSettings('未能保存本轮凭据')
        pair['saved'].append(action)
        if set(pair['saved'])==set(slots):
            pair['stage']='created'
        save()
        return {'stored':action}
    if action=='test':
        team_key(work,vault,check_account=True)
        return dict(apiAccountMatched=True,management=usage(work,vault))
    raise InvalidSettings('指令与批次不匹配')


if __name__=='__main__':
    import os
    os.umask(0o077)
    _security()[0].SecKeychainSetUserInteractionAllowed(False)
    try:
        print(json.dumps(run(Path(__file__).resolve().parents[1]/'work',sys.argv[1],Keychain())))
    except Exception as error:
        sys.exit('本轮检查停止 '+type(error).__name__)

