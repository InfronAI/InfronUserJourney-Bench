"""Runtime only. All files live outside the report directory and the distribution."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import threading

from . import ROOT, WORK
from .billing_scope import is_infron, team_key, BASE
from .connection_tests import check_mail, check_provider, endpoint, hostname, InvalidSettings
from .local_vault import Keychain, VaultError

ROLES = ('primary','test','member')
PROFILES = ('infron','gettrust','gmail','test')
PROVIDERS = frozenset([*json.loads((ROOT/'products.json').read_text()),'custom',
    *(p['id'] for p in json.loads((ROOT/'candidate-products.json').read_text())['products'])])


def private_dir(path):
    path.mkdir(exist_ok=True, mode=0o700)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise InvalidSettings('本机配置目录权限异常。')


def load(path,default):
    if not path.exists() and not path.is_symlink():
        return default
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise InvalidSettings('本机配置文件权限异常。')
    return json.loads(path.read_text(encoding='utf8'))


def store(path, data):
    private_dir(path.parent)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf8',dir=path.parent,delete=False) as temp:
        json.dump(data,temp,ensure_ascii=False,indent=2)
        temp.write('\n')
        temp.flush()
        os.fsync(temp.fileno())
    os.replace(temp.name,path)


def field(obj, key):
    text = obj.get(key,'')
    if not isinstance(text,str) or len(text)>4096 or any(ch in text for ch in '\x00\r\n'):
        raise InvalidSettings('请检查输入格式。')
    return text.strip()


def valid_address(raw):
    if (len(raw)>254 or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+'%-]{0,63}@[a-zA-Z0-9.-]+",raw)
            or '..' in raw or '.@' in raw):
        raise InvalidSettings('请检查邮箱地址。')
    local,domain = raw.split('@')
    return local+'@'+hostname(domain)


def smtp_service(profile):
    return f'ai.journeybench.infron.userjourney.{profile}.smtp'


def mail_slot(profile):
    base=smtp_service(profile['profile'])
    value=profile.get('keychain',{}).get('smtp',base)
    if value not in (base,base+'.delivery'):
        raise InvalidSettings('请检查 SMTP 凭据引用。')
    return value


def provider_service(site, base):
    tag = hashlib.sha256(base.encode()).hexdigest()[:24]
    return f'ai.journeybench.provider.{site}.{tag}'


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


class Settings:
    def __init__(self, root=WORK.parent, vault=None, provider_check=check_provider, mail_check=check_mail):
        self.access = Path(root)/'private-access'
        self.mail = Path(root)/'private-mail'
        self.vault = Keychain() if vault is None else vault
        self.provider_check, self.mail_check = provider_check, mail_check
        self.lock = threading.RLock()
        self.active = set()
        self.token = secrets.token_urlsafe(32)

    def _profiles(self):
        private_dir(self.mail)
        cfg = load(self.mail/'defaults.json',{'version':1,'addressField':'address',
            'roles':{'primary':'infron','test':'gettrust','member':'gmail'}})
        cfg.setdefault('loginMethod','email_magic_link')
        roles = cfg['roles']
        if (not set(roles)<=set(ROLES) or cfg.get('addressField')!='address'
                or set(roles.values())-set(PROFILES) or len(set(roles.values()))!=len(roles)):
            raise InvalidSettings('请检查本机邮箱角色配置。')
        return cfg

    def _mail_data(self,role):
        cfg = self._profiles()
        name = cfg['roles'].get(role)
        if name is None and role == 'test' and 'test' not in cfg['roles'].values():
            name = 'test'
        if name not in PROFILES:
            raise InvalidSettings('请检查角色与邮箱的对应关系。')
        path = self.mail/(name+'.json')
        profile = load(path,{'version':1,'profile':name})
        if profile.get('profile')!=name:
            raise InvalidSettings('邮箱配置不匹配。')
        return cfg, path, profile

    def _provider_data(self):
        private_dir(self.access)
        return load(self.access/'providers.json',{})

    def _exists(self,service,account):
        try:
            return bool(account and self.vault.exists(service,account))
        except (VaultError,OSError):
            return False

    def view(self,kind):
        with self.lock:
            if kind == 'provider':
                info = {}
                for site,row in self._provider_data().items():
                    if site not in PROVIDERS:
                        continue
                    base = endpoint(row['endpoint'])
                    info[site] = {'endpoint':base,'saved':self._exists(provider_service(site,base),site),
                                  'check':row.get('check'),'updated':row['updated']}
            elif kind == 'mail':
                info = {}
                for role in ROLES:
                    defaults,_,profile = self._mail_data(role)
                    address = profile.get('address','')
                    smtp = profile.get('smtp') or {}
                    info[role] = {'address':address,'loginMethod':defaults['loginMethod'],
                                  'server':smtp.get('SMTPServer',''),
                                  'port':smtp.get('SMTPPort',587),'username':smtp.get('SMTPAccount',address),
                                  'saved':self._exists(mail_slot(profile),address),
                                  'check':profile.get('check'),'updated':profile.get('updated','')}
            else:
                raise InvalidSettings('未知设置。')
            return {'items':info, 'checking':[key for group,key in self.active if group==kind],
                    'token':self.token}

    def _provider(self,site,body):
        settings = self._provider_data()
        old = settings.get(site,{})
        if body is None:
            if not old:
                raise InvalidSettings('请先保存服务商配置。')
            base = endpoint(old['endpoint'])
        else:
            base = endpoint(field(body,'endpoint'))
            secret = field(body,'apiKey')
            if secret and (not re.fullmatch('[!-~]+',secret) or secret in base):
                raise InvalidSettings('请检查密钥格式，勿将密钥填入地址。')
            if not secret and base!=old.get('endpoint'):
                raise InvalidSettings('请为这个地址输入 API Key。')
            service = provider_service(site,base)
            if secret:
                self.vault.save(service,site,secret)
            elif not self._exists(service,site):
                raise InvalidSettings('请填写 API Key。')
            settings[site] = {'endpoint':base,'keychain':service,'updated':now()}
            store(self.access/'providers.json', settings)
        return base,(provider_service(site,base),site)

    def _mailbox(self,role,body):
        defaults,path,profile = self._mail_data(role)
        name = profile['profile']
        service = mail_slot(profile)
        if body is None:
            if 'address' not in profile or not profile.get('smtp',{}).get('SMTPServer'):
                raise InvalidSettings('请先保存邮箱。')
            return profile,(service,profile['address'])
        address = valid_address(field(body,'address'))
        host = hostname(field(body,'server'))
        username = field(body,'username') or address
        if not re.fullmatch('[!-~]{1,254}',username):
            raise InvalidSettings('请检查 SMTP 登录账号。')
        port = str(body.get('port',''))
        if port not in ('465','587'):
            raise InvalidSettings('请选择 465 或 587。')
        for other in ROLES:
            if other!=role and self._mail_data(other)[2].get('address','').casefold()==address.casefold():
                raise InvalidSettings('该邮箱已用于另一个角色。')
        old = profile.get('smtp',{})
        secret = field(body,'password')
        if host=='smtp.gmail.com':
            secret=secret.replace(' ','')
        changed = (address != profile.get('address') or host!=old.get('SMTPServer')
                   or username!=old.get('SMTPAccount'))
        if not secret and (changed or not self._exists(service,address)):
            raise InvalidSettings('邮箱或服务器变更后，请输入对应的 SMTP 应用密码。')
        if secret:
            self.vault.save(service,address,secret)
        if address != profile.get('address'):
            profile.pop('memberAlias',None)
        profile.update({'address':address,'updated':now(),'source':'本机接入配置',
                        'smtp':{'SMTPServer':host,'SMTPPort':int(port),'SMTPAccount':username,'SMTPFrom':address,
                                'SMTPSSLEnabled':int(port=='465'),'transport':'TLS' if port=='465' else 'STARTTLS',
                                'verified':False}})
        profile.setdefault('keychain',{}).update({'smtp':service,'login':smtp_service(name).removesuffix('smtp')+'login'})
        profile.pop('check',None)
        store(path,profile)
        if defaults['roles'].get(role)!=name or not (self.mail/'defaults.json').exists():
            defaults['roles'][role] = name
            store(self.mail/'defaults.json',defaults)
        return profile,(service,address)

    def handle(self, body):
        kind = field(body,'kind')
        action = field(body,'action')
        if action=='view':
            return self.view(kind)
        if not secrets.compare_digest(field(body,'token').encode(),self.token.encode()):
            raise InvalidSettings('本机服务已更新，请刷新页面。')
        key = field(body,'id')
        if action not in ('save','check') or kind not in ('provider','mail') or key not in (
                PROVIDERS if kind=='provider' else ROLES):
            raise InvalidSettings('请检查配置对象。')
        config = None if action=='check' else body
        marker = kind,key
        with self.lock:
            if marker in self.active:
                raise InvalidSettings('此配置正在校验，请勿重复提交。')
            self.active.add(marker)
        try:
            with self.lock:
                info,slot = (self._provider(key,config) if kind=='provider' else self._mailbox(key,config))
            # Saving explicitly authorizes just this single check. Do not schedule retries.
            value = self.vault.read(*slot)
            if kind=='provider' and (key=='infron' or is_infron(info)):
                from .connection_tests import routes, status
                try:
                    if routes(info)[0]!=BASE:
                        raise InvalidSettings('请核对指定计费团队的服务地址。')
                    team_key(self.mail.parent,self.vault,value,check_account=True)
                except InvalidSettings as error:
                    outcome={'api':status('pending','未调用'),'model':status('error',str(error))}
                else:
                    outcome=self.provider_check(info,value)
            else:
                outcome = self.provider_check(info,value) if kind=='provider' else self.mail_check(info,value)
            outcome['at'] = now()
            with self.lock:
                if kind=='provider':
                    settings = self._provider_data()
                    if settings.get(key,{}).get('endpoint') == info:
                        settings[key]['check'] = outcome
                        store(self.access/'providers.json',settings)
                else:
                    _,path,profile = self._mail_data(key)
                    if profile.get('address')==info['address'] and profile.get('smtp')==info['smtp']:
                        profile['check'] = outcome
                        profile['smtp']['verified'] = outcome['send']['state']=='ok'
                        store(path,profile)
        finally:
            with self.lock:
                self.active.discard(marker)
        return self.view(kind)
