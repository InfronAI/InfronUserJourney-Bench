"""Verified isolated editor exercises. The login screen is an access limitation."""
from datetime import datetime
import json
import re
import struct

from . import ROOT
from .protocol import content, digest, require, SECRETS

DIR=ROOT/'editor_probe'
PROGRAMS=('provider.js','tests.js','run.sh','package.json','entry.sh','Dockerfile')
PATH='extension/editors/'


def fingerprint():
    return {f:digest((DIR/f).read_bytes()) for f in PROGRAMS}


def check_sessions(sessions):
    require(isinstance(sessions,list) and len(sessions)==3,'须交替核对两个隔离工作区')
    native={'vendor':'jb-native','id':'jb-default','model':'JourneyBench Default'}
    extra={'vendor':'jb-external','id':'jb-extra','model':'JourneyBench Optional'}
    times=[]
    for r,workspace in zip(sessions,['lab-a','lab-b','lab-a'],strict=True):
        allowed=workspace=='lab-a'
        require(set(r)=={'version','stage','workspace','time','allow','trusted','options','match',
                         'defaultConfirmed','calls','pickerCommand','captured'}
                and r['stage']=='complete' and r['workspace']==workspace and r['allow'] is allowed
                and all(r[k] is True for k in ('defaultConfirmed','pickerCommand','captured','trusted')),
                '编辑器未完成授权范围或界面核对')
        require(r['options']==([native,extra] if allowed else [native]) and r['match']==int(allowed),
                '选择器返回模型与演练规则不符')
        expected=[dict(vendor=v['vendor'],id=v['id'],inputCount=1,allowed=True)
                  for v in reversed(r['options'])]
        require(r['calls']==expected,'本地模型调用发生越界或未返回默认模型')
        times.append(datetime.fromisoformat(r['time']))
    require(all(t.utcoffset() is not None for t in times) and times[0]<times[1]<times[2],
            '编辑器运行时间次序不符')


def reviewed(folder,lock,assets):
    from .build import read, plain_file
    base=folder/'editors'
    record=read(plain_file(base/'observations.json'))
    require(set(record)=={'scope','frozen','runners','network','cases'} and record['network']=='none'
            and record['scope']=='isolated-editor' and record['frozen']==lock['sha256'] and
            record['runners']==fingerprint(),'编辑器材料版本或网络范围改变')
    require(not SECRETS.search(content(record)) and '@' not in content(record) and
            set(record['cases'])=={'A07','A11'},'编辑器记录内容或范围错误')
    assets[PATH+'observations.json']=base/'observations.json'
    for tid,r in record['cases'].items():
        login=tid=='A07'
        keys={'id','client','status','version','summary','limitations','when','frames','marks',
              'checks','package','calls','setup'}
        require(set(r)==keys|({'brand','access'} if login else {'sessions','unchanged'}) and r['id']==tid and
                r['client']==('Cursor' if login else 'VS Code') and
                r['status']==('blocked' if login else 'partial') and
                r['marks']==('???' if login else '~~+') and len(r['checks'])==3 and
                all(s.strip() for s in [r['summary'],r['limitations'],r['setup'],*r['checks']]),
                '编辑器核验范围有误')
        require(re.fullmatch(r'\d+\.\d+\.\d+',r['version']) and re.fullmatch('[0-9a-f]{64}',r['package']) and
                datetime.fromisoformat(r['when'])>=datetime.fromisoformat(lock['frozen_at']),
                '编辑器文件标识、版本或时间不符')
        if login:
            require(r['brand']=='GROK BUILD' and r['access']=='login-required' and
                    r['calls']==0,'登录页不构成在线接入')
        else:
            check_sessions(r['sessions'])
            require(r['unchanged'] is True and all(v['version']==r['version'] for v in r['sessions'])
                    and r['calls']==sum(len(v['calls']) for v in r['sessions'])==5 and
                    datetime.fromisoformat(lock['frozen_at'])<=datetime.fromisoformat(r['sessions'][0]['time'])
                    and datetime.fromisoformat(r['sessions'][-1]['time'])<=datetime.fromisoformat(r['when']),
                    '选择器版本、工作区或请求数异常')
        require(len(r['frames'])==(1 if login else 5),'编辑器截图不全')
        for count,f in enumerate(r['frames'],1):
            name=f'{tid}-{count}.png'
            require(set(f)=={'file','caption','sha256'} and f['file']==PATH+name and f['caption'].strip(),
                    '编辑器截图路径错误')
            path=plain_file(base/name)
            raw=path.read_bytes()
            require(digest(raw)==f['sha256'] and raw.startswith(b'\x89PNG\r\n\x1a\n') and
                    struct.unpack('>II',raw[16:24])==(1400,900),'编辑器截图变更')
            assets[f['file']]=path
    return record['cases']
