"""The billing identity is independent from the primary account used for UI walkthroughs."""
import json
import re
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

from .connection_tests import InvalidSettings, provider_request

TEAM = 'Infron_R&D Team'
SERVICE = 'ai.journeybench.infron.qa.temporary'
MANAGEMENT = 'ai.journeybench.infron.qa.management'
BASE = 'https://llm.onerouter.pro/v1'
ERROR = '无法确认密钥属于指定计费团队，未发起模型调用。请先核对测试账号和团队密钥。'


def is_infron(address):
    host = urlsplit(address).hostname or ''
    return any(host == domain or host.endswith('.'+domain) for domain in ('infron.ai','onerouter.pro'))


def team_key(work, vault, supplied=None, *, check_account=False, request=provider_request, with_session=False):
    """Only accept the exact Keychain item created after the browser's team check.

    The balance endpoint reports the account email, which alone does not identify
    a team. Never try the personal provider profile as a fallback.
    """
    try:
        root = Path(work)
        mail = root/'private-mail'
        roles = json.loads((mail/'defaults.json').read_text())['roles']
        proof = json.loads((root/'team-finish/private/key-info.json').read_text())
        if not (roles.get('test') == proof['role'] == 'gettrust' and proof['team'] == TEAM
                and proof['stage'] == 'created' and 'revoked' not in proof
                and re.fullmatch(r'JB QA [a-f0-9]{12}', proof['name'])
                and proof.get('admin') is True and proof.get('management') == 'JB MG '+proof['name'][6:]
                and 0 <= time.time() - proof['created']/1000 < 3550
                and vault.exists(MANAGEMENT, proof['management'])):
            raise InvalidSettings(ERROR)
        key = vault.read(SERVICE, proof['name'])
        if not key or (supplied is not None and not secrets.compare_digest(key, supplied)):
            raise InvalidSettings(ERROR)
        if check_account:
            address = json.loads((mail/'gettrust.json').read_text())['address']
            code, data = request('https://api.onerouter.pro/v1/balance',key,'chat/completions')
            if not (code == 200 and address and data['account_name'].casefold()==address.casefold()
                    and data.get('team_name',TEAM)==TEAM):
                raise InvalidSettings(ERROR)
        return (key, 'jb-'+proof['name'][6:]) if with_session else key
    except Exception:
        raise InvalidSettings(ERROR) from None

