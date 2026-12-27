"""Observe two retry modes on a synthetic transport. No live API, account or browser.

Run as an isolated script in an environment with openai and httpx installed.
The interpreter that reads the checked record only needs the standard library.
"""
from __future__ import annotations
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import re


HERE=Path(__file__).resolve()
REPORT='access-responses.json'
# Status, media type and presence of the interstitial response header are distinct.
CASES={
    'success':(200,'application/json',False),
    'policy':(403,'application/json',False),
    'busy':(429,'application/json',False),
    'upstream':(503,'application/json',False),
    'html':(200,'text/html',False),
    'html-unavailable':(503,'text/html',False),
    'interstitial-ok':(200,'text/html',True),
    'interstitial-forbidden':(403,'text/html',True),
    'interstitial-rate':(429,'text/html',True),
    'interstitial-down':(503,'text/html',True),
}
LABELS={
    'check-result':'校验结构和终态',
    'pause':'暂停，交给站点或操作者核验',
    'content':'停下核对响应类型',
    'permission':'核对权限及拒绝来源',
    'backoff':'确认幂等性和预算后评估退避',
    'stop':'停止并检查响应',
}
SOURCES=[
    ['整页验证的响应标识','https://developers.cloudflare.com/cloudflare-challenges/challenge-types/challenge-pages/detect-response/'],
    ['嵌入式验证与人工交互','https://developers.cloudflare.com/cloudflare-challenges/challenge-types/turnstile/'],
    ['Python SDK 重试设置','https://github.com/openai/openai-python#retries'],
]


def classify(status,headers):
    """Choose a next step for a JSON API. No credential, page or token is needed."""
    wanted={str(k).lower():str(v).strip().lower() for k,v in headers.items()
            if str(k).lower() in ('cf-mitigated','content-type')}
    if 'challenge' in [x.strip() for x in wanted.get('cf-mitigated','').split(',')]:
        return 'pause'
    mime=wanted.get('content-type','').split(';',1)[0].strip()
    if mime!='application/json' and not re.fullmatch(r'application/[a-z0-9.+_-]+\+json',mime):
        return 'content'
    if status==200:return 'check-result'
    if status in (401,403):return 'permission'
    if status in (429,502,503,504):return 'backoff'
    return 'stop'


def headers(mime,marked):
    out={'Content-Type':mime+'; charset=utf-8'}
    if marked:out['CF-Mitigated']='challenge'
    return out


def probe(case,mode):
    """No browser automation. Both variants receive identical mock responses."""
    import httpx,openai
    status,mime,marked=CASES[case]
    history=[]
    def transport(request):
        if (request.method!='POST' or str(request.url)!='https://fixture.invalid/v1/chat/completions'
                or json.loads(request.content)['model']!='local-fixture' or len(history)>=5):
            raise AssertionError('Unexpected local request')
        h=headers(mime,marked)
        if mime=='text/html':
            body=b'<!doctype html><title>Local non-JSON example</title>'
        elif status==200:
            body=json.dumps({'object':'chat.completion','id':'local','created':1,'model':'local-fixture',
                  'choices':[{'index':0,'finish_reason':'stop','message':{'role':'assistant','content':'OK'}}]}).encode()
        else:
            body=json.dumps({'error':{'message':'Synthetic request error','type':'local_error'}}).encode()
        history.append(status)
        return httpx.Response(status,headers=h,content=body)
    args={} if mode=='default' else {'max_retries':0}
    accepted=False
    with httpx.Client(transport=httpx.MockTransport(transport),trust_env=False,follow_redirects=False) as http:
        with openai.OpenAI(api_key='unused-local-fixture',base_url='https://fixture.invalid/v1',
                           http_client=http,**args) as client:
            try:
                raw=client.chat.completions.with_raw_response.create(
                    model='local-fixture',messages=[{'role':'user','content':'test'}])
                response=raw.http_response
                next_step=classify(response.status_code,response.headers)
                if mode=='guarded' and next_step!='check-result':
                    outcome='stopped-before-parse'
                else:
                    value=raw.parse()
                    outcome=type(value).__name__
                    accepted=(next_step=='check-result' and getattr(value,'model',None)=='local-fixture'
                              and len(value.choices)==1 and value.choices[0].finish_reason=='stop'
                              and value.choices[0].message.content=='OK')
            except openai.APIStatusError as exc:
                outcome=type(exc).__name__
                response=exc.response
                next_step=classify(response.status_code,response.headers)
            if history!=[status]*len(history) or not history or response.status_code!=status:
                raise ValueError('Unobserved response')
    return {'calls':len(history),'outcome':outcome,'next':next_step,'accepted':accepted}


def run():
    import httpx,openai
    return {'version':openai.__version__,'httpx':httpx.__version__,'at':datetime.now(timezone.utc).isoformat(),
            'fingerprint':sha256(HERE.read_bytes()).hexdigest(),
            'cases':{key:{mode:probe(key,mode) for mode in ('default','guarded')} for key in CASES}}


if __name__=='__main__':
    print(json.dumps(run(),sort_keys=True))
