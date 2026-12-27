"""Bounded, user-initiated checks for a saved provider or registration mailbox."""
from __future__ import annotations

import http.client
import imaplib
import ipaddress
import json
import math
import os
import re
import secrets
import smtplib
import socket
import ssl
import subprocess
import time
from email.message import EmailMessage
from urllib.parse import urlsplit


class InvalidSettings(Exception):
    """Only fixed, user-facing messages should be raised as InvalidSettings."""


def hostname(value):
    raw = value.strip().lower()
    if len(raw) > 253 or '.' not in raw or not all(
            re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', part) for part in raw.split('.')):
        raise InvalidSettings('请填写有效的服务域名。')
    if raw.endswith(('.local','.localhost','.internal')) or not raw[-1].isalpha():
        raise InvalidSettings('请使用公开服务的域名。')
    return raw


def endpoint(value):
    raw = value.strip().rstrip('/')
    try:
        url = urlsplit(raw)
        port = url.port
    except ValueError:
        raise InvalidSettings('请检查 Endpoint 地址和端口。') from None
    if (url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None
            or '?' in raw or '#' in raw or any(c.isspace() for c in raw) or len(raw) > 512
            or not re.fullmatch(r'[/A-Za-z0-9._~-]*',url.path) or any(
                part in ('.','..') for part in url.path.split('/')) or port == 0):
        raise InvalidSettings('请填写 HTTPS 接口地址，密钥请单独填写。')
    host = hostname(url.hostname)
    base = url.path
    if not base:
        base = '/api/v1' if host == 'openrouter.ai' else '/v1'
    return 'https://' + host + (f':{port}' if port and port != 443 else '') + base


def public_socket(host, port, timeout):
    # Validate and connect to the same address. Never use an ambient proxy or follow redirects.
    answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for _, _, _, _, address in answers:
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            raise OSError('Invalid service address')
    deadline = time.monotonic() + timeout
    for index, (family, kind, protocol, _, address) in enumerate(answers):
        stream = socket.socket(family, kind, protocol)
        try:
            left=max(.1,deadline - time.monotonic())
            stream.settimeout(min(left,max(2,left/(len(answers)-index))))
            stream.connect(address)
            stream.settimeout(timeout)
            return stream
        except OSError:
            stream.close()
            if time.monotonic() >= deadline:
                break
    raise OSError('Service unavailable')


class ProviderHTTPS(http.client.HTTPSConnection):
    def connect(self):
        plain = public_socket(self.host, self.port, self.timeout)
        try:
            self.sock = self._context.wrap_socket(plain, server_hostname=self.host)
        except Exception:
            plain.close()
            raise


def provider_request(address, key, protocol, payload=None):
    url = urlsplit(address)
    headers = {'Accept':'application/json', 'Content-Type':'application/json'}
    if protocol == 'messages':
        headers.update({'x-api-key':key, 'anthropic-version':'2023-06-01'})
    else:
        headers['Authorization'] = 'Bearer ' + key
    conn = ProviderHTTPS(url.hostname, url.port, timeout=15, context=ssl.create_default_context())
    try:
        body = json.dumps(payload).encode() if payload is not None else None
        conn.request('POST' if body else 'GET',url.path,body=body,headers=headers)
        response = conn.getresponse()
        if not 200 <= response.status < 300:
            return response.status, {}
        limit = 8 * 1024 * 1024
        body = response.read(limit+1)
        if len(body) > limit:
            return response.status, {}
        try:
            obj = json.loads(body)
            return response.status, obj if isinstance(obj, dict) else {}
        except (ValueError, RecursionError):
            return response.status, {}
    finally:
        conn.close()


def routes(value):
    base = endpoint(value)
    # Accept base URLs as well as an explicit OpenAI or Messages inference path.
    if base.endswith('/models'):
        base = base.removesuffix('/models')
    for suffix in ('chat/completions', 'responses', 'messages'):
        if base.endswith('/'+suffix):
            return base[:-(len(suffix)+1)], suffix
    if urlsplit(base).hostname == 'api.anthropic.com':
        return base, 'messages'
    return base, 'chat/completions'


MAX_MODEL_CALLS = 7


def model_candidates(items):
    options = []
    for item in items:
        if isinstance(item, str):
            item = {'id': item}
        if not isinstance(item, dict):
            continue
        name = item.get('id') or item.get('name')
        if not isinstance(name,str) or not re.fullmatch(r'[a-zA-Z0-9][\w./:@-]{0,179}', name):
            continue
        if re.search('embed|rerank|moderation|tts|whisper|video|image|audio|speech|transcri|dall-e|realtime|search-preview|lyria|toolcall-|/toolcall:|/extract$',name,re.I):
            continue
        arch = item.get('architecture') or {}
        if not isinstance(arch,dict):
            continue
        outputs=arch.get('output_modalities') or item.get('output_modalities')
        if outputs and outputs!=['text']:
            continue
        inputs=arch.get('input_modalities') or item.get('input_modalities')
        if inputs and (not isinstance(inputs,list) or 'text' not in inputs):
            continue
        prices = item.get('pricing') or {}
        if not isinstance(prices,dict):
            prices={}
        try:
            cost = float(prices.get('prompt',item.get('input_price'))) + float(
                prices.get('completion',item.get('output_price')))
            if not math.isfinite(cost) or cost < 0:
                cost = math.inf
        except (TypeError, ValueError, KeyError, OverflowError):
            cost = math.inf
        free = cost == 0 or name.lower().endswith(':free') or name=='openrouter/free'
        small = bool(re.search('mini|nano|flash|haiku|lite|small',name,re.I))
        reasoning=bool(re.search('reasoning|thinking',name,re.I))
        options.append((not free, cost, reasoning, not small, name))
    seen=set()
    for paid, *_, name in sorted(options):
        identity=name.casefold()
        if identity not in seen:
            seen.add(identity)
            yield name,not paid


def sample_call(protocol, model, free=False):
    message = {'role':'user','content':'Reply only with OK.'}
    # A reasoning model can exhaust a tiny budget before producing its first visible token.
    budget=128 if free else 16
    if protocol == 'responses':
        return {'model':model,'input':message['content'],'max_output_tokens':budget,'store':False}
    limit = 'max_completion_tokens' if protocol!='messages' and re.search(r'(^|/)(gpt-5|o[134])',model) else 'max_tokens'
    return {'model':model,'messages':[message],limit:budget}


def text_received(protocol, reply):
    if reply.get('error'):
        return False
    def valid(value):
        return isinstance(value,str) and bool(value.strip())
    def includes_text(parts):
        return isinstance(parts,list) and any(isinstance(p,dict) and
            p.get('type') in ('text','output_text') and valid(p.get('text')) for p in parts)
    if protocol == 'messages':
        return includes_text(reply.get('content'))
    if protocol == 'responses':
        return valid(reply.get('output_text')) or any(isinstance(p,dict) and includes_text(p.get('content'))
                                                     for p in reply.get('output') or [])
    for choice in reply.get('choices') or []:
        if isinstance(choice,dict) and isinstance(choice.get('message'),dict):
            content = choice['message'].get('content')
            if valid(content) or includes_text(content):
                return True
    return False


def status(level, label):
    return {'state':level, 'label':label}


def http_problem(code):
    reason = {401:'认证失败',403:'权限不足',402:'余额不足',404:'路径或模型不可用',
              429:'限流或配额不足'}.get(code,'请求未通过')
    return status('error',f'{reason} · HTTP {code}')


def check_provider(address, key, request=provider_request):
    base, protocol = routes(address)
    result = {'api':status('pending','未检查'),'model':status('pending','未调用')}
    phase = 'api'
    try:
        code, obj = request(base+'/models',key,protocol)
        if not 200 <= code < 300:
            result[phase] = http_problem(code)
            return result
        items = obj.get('data',obj.get('models'))
        if obj.get('error') or not isinstance(items,list):
            result[phase] = status('error','模型列表响应无效')
            return result
        result['api'] = status('ok',f'可访问 · {len(items)} 个模型')
        phase = 'model'
        attempts = result['attempts'] = []
        free_only = False
        for name,free in model_candidates(items):
            if free_only and not free:
                continue
            if name==key or (len(key)>6 and key in name):
                continue
            try:
                code, reply = request(base+'/'+protocol,key,protocol,sample_call(protocol,name,free))
                if code==402:
                    free_only=True
                if not 200 <= code < 300:
                    outcome = http_problem(code)
                elif text_received(protocol, reply):
                    outcome = status('ok','已收到文本回复')
                else:
                    outcome = status('error','未收到有效文本')
            except (OSError, http.client.HTTPException, ValueError, TypeError):
                outcome = status('error','连接失败或超时')
            attempts.append({'modelId':name,**outcome})
            result['modelId'] = name
            result['model'] = outcome
            if outcome['state']=='ok' or len(attempts)>=MAX_MODEL_CALLS:
                break
        if not attempts:
            result['model'] = status('error','未找到可用的文本模型')
    except (OSError, http.client.HTTPException, ValueError, TypeError):
        result[phase] = status('error','连接失败或超时')
    return result


def mail_socket(host, port, timeout):
    # A local HTTPS proxy may be required to reach Gmail. CONNECT carries no credentials.
    # Authenticate the server with TLS before sending any login data.
    if (host,port) in {('smtp.gmail.com',587),('smtp.gmail.com',465),('imap.gmail.com',993)}:
        proxy=urlsplit(os.environ.get('https_proxy') or os.environ.get('HTTPS_PROXY') or '')
        if proxy.scheme=='http' and proxy.hostname in ('127.0.0.1','::1') and proxy.port and not proxy.username:
            tunnel=http.client.HTTPConnection(proxy.hostname,proxy.port,timeout=timeout)
            try:
                tunnel.set_tunnel(host,port)
                tunnel.connect()
                sock,tunnel.sock=tunnel.sock,None
                return sock
            except (OSError,http.client.HTTPException):
                tunnel.close()
    return public_socket(host,port,timeout)


class GmailIMAP(imaplib.IMAP4_SSL):
    def _create_socket(self,timeout):
        stream=mail_socket(self.host,self.port,timeout)
        try:
            return self.ssl_context.wrap_socket(stream,server_hostname=self.host)
        except Exception:
            stream.close()
            raise


class SecureSMTP(smtplib.SMTP):
    def _get_socket(self, host, port, timeout):
        return mail_socket(host, port, timeout)


class SecureSMTPSSL(smtplib.SMTP_SSL):
    def _get_socket(self, host, port, timeout):
        sock = mail_socket(host, port, timeout)
        try:
            return self.context.wrap_socket(sock, server_hostname=host)
        except Exception:
            sock.close()
            raise


def send_self(profile, password, subject):
    smtp = profile['smtp']
    address = profile['address']
    host, port = hostname(smtp['SMTPServer']), int(smtp['SMTPPort'])
    if port not in (465,587) or smtp['SMTPFrom'] != address:
        raise InvalidSettings('仅支持使用配置邮箱自测收发。')
    message = EmailMessage()
    message['From'] = message['To'] = address
    message['Subject'] = subject
    message.set_content('JourneyBench mailbox delivery check. No reply required.')
    tls = ssl.create_default_context()
    server = SecureSMTPSSL(host,port,timeout=12,context=tls) if port == 465 else SecureSMTP(host,port,timeout=12)
    try:
        if port == 587:
            server.starttls(context=tls)
        server.login(smtp['SMTPAccount'], password)
        server.send_message(message,from_addr=address,to_addrs=[address])
    finally:
        server.close()


# Query only the unique test subject in the connected inbox. No message bodies are read.
MAIL_SCRIPT = r'''
on run
    set targetAddress to __ADDRESS__
    set marker to __SUBJECT__
    tell application "Mail"
        set accountsFound to every account whose enabled is true
        set matched to false
        repeat with acct in accountsFound
            if (email addresses of acct) contains targetAddress then
                set matched to true
                check for new mail for acct
                exit repeat
            end if
        end repeat
        if not matched then return "missing"
        repeat 12 times
            set arrivals to (every message of inbox whose subject is marker)
            repeat with msg in arrivals
                if ((address of every to recipient of msg) contains targetAddress) and ((email addresses of account of mailbox of msg) contains targetAddress) then return "received"
            end repeat
            delay 3
        end repeat
    end tell
    return "pending"
end run
'''


def confirm_mail(address, subject):
    script = MAIL_SCRIPT.replace('__SUBJECT__',json.dumps(subject)).replace('__ADDRESS__',json.dumps(address))
    result = subprocess.run(['/usr/bin/osascript','-'], input=script,
                            capture_output=True, text=True, timeout=50, check=False)
    return result.stdout.strip() if result.returncode == 0 else 'unavailable'


def gmail_inbox(address, password, subject):
    # Use only Gmail's own TLS endpoint. EXAMINE and SEARCH never read or mark messages.
    with GmailIMAP('imap.gmail.com',993,ssl_context=ssl.create_default_context(),timeout=10) as client:
        client.login(address,password)
        if client.select('INBOX',readonly=True)[0]!='OK':
            return 'inbox-unavailable'
        for attempt in range(8):
            if attempt:
                time.sleep(3)
                client.noop()
            code, ids = client.uid('SEARCH',None,'TO','"'+address+'"','FROM','"'+address+'"',
                                   'SUBJECT','"'+subject+'"')
            if code!='OK':
                return 'inbox-unavailable'
            if ids and ids[0]:
                return 'received'
    return 'pending'


def check_mail(profile, password, send=send_self, confirm=None):
    smtp=profile.get('smtp',{})
    gmail=smtp.get('SMTPServer')=='smtp.gmail.com' and smtp.get('SMTPAccount')==profile.get('address')
    if gmail:
        password=password.replace(' ','')
    subject = 'JourneyBench delivery ' + secrets.token_hex(12)
    result = {'send':status('pending','未检查'),'receive':status('pending','未检查')}
    try:
        send(profile,password,subject)
    except smtplib.SMTPAuthenticationError:
        result['send'] = status('error','认证失败，请检查应用密码')
        return result
    except (OSError, smtplib.SMTPException, ValueError, InvalidSettings):
        result['send'] = status('error','发送失败，请检查服务器与 TLS 设置')
        return result
    result['send'] = status('ok','SMTP 已接受')
    try:
        if confirm is not None:
            received=confirm(profile['address'],subject)
        elif gmail:
            received=gmail_inbox(profile['address'],password,subject)
        else:
            received=confirm_mail(profile['address'],subject)
    except (OSError, subprocess.SubprocessError, imaplib.IMAP4.error, ValueError):
        received = 'inbox-unavailable' if gmail else 'unavailable'
    result['receive'] = {
        'received':status('ok','收件箱已收到'),
        'inbox-unavailable':status('error','未能确认收信，请检查 Gmail 的 IMAP 访问权限'),
        'missing':status('error','请在本机「邮件」中添加该邮箱'),
        'unavailable':status('error','无法检查收件箱，请检查「邮件」自动化权限'),
    }.get(received,status('pending','尚未确认到达，请检查收件箱'))
    return result
