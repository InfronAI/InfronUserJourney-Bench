"""Single-item local runs. Only a complete, independently recorded result can become current."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import threading
from uuid import uuid4

from .faq_run import FOLDER, NAME, recorded_questions
from .local_settings import InvalidSettings
from .acceptance import validate
from .protocol import digest
from . import REPORT

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT/'work'
LAB = WORK/'faq-recheck'
STORE = WORK/'retest-latest'
RUNNER = ROOT/'gateway_bench'/'retest_worker.py'
SCRIPTS = ('capture.mjs routes.mjs stream.mjs search.mjs zmovie.mjs pointer.mjs '
           'setup.py public.py check_catalog.py project_nodes.py live.py baseline.py '
           'batch.py structured.py clients.py retrieval.py media.py normal.py protocols.py '
           'prefix.py routing.py ws.py').split()
MESSAGES = {
    'prepare':'检查执行环境与题目',
    'identity':'核对 Infron 账号和工作区',
    'catalog':'读取模型目录与公开模型页',
    'record':'录制本题的操作与核验步骤',
    'calls':'发送测试请求并逐笔核对计费回执',
    'voice':'检查普通实时语音会话',
    'local':'核验本题的隔离样本',
    'preset':'核对临时预设与绑定，实测切换、回读与恢复',
    'cleanup':'检查临时密钥和预设已移除',
    'film':'编码录像并校验每个步骤',
    'check':'检查证据并更新本题',
}
AUTOMATED = ('ZDR11', 'G03', 'B01', 'B02', 'M09')
ERRORS = {
    'identity':'未确认指定团队。请通过测试账号的邮箱一次性链接登录 Infron，选择 Infron_R&D Team 后重试。',
    'catalog':'模型目录或模型页未能核实，请检查 Infron 接入配置和网络。',
    'record':'浏览路线中断，或录像不符合时长、页数与点击要求。',
    'calls':'模型请求、预算或计费回执未通过核对。已停止继续调用。',
    'voice':'普通语音会话或费用未能核实。',
    'local':'隔离样本未能执行完毕。',
    'preset':'预设绑定或实调未完整通过，请检查个人空间的权限、可用额度与临时配置。',
    'cleanup':'无法确认清理结果，请检查个人空间内本次 JB Preset 临时资源。',
    'film':'录像或关键帧校验失败。',
    'check':'本次证据不完整，无法发布。',
    'prepare':'请检查本机录制工具和测试环境。',
}


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    tmp = path.with_suffix('.tmp')
    with tmp.open('w') as out:
        json.dump(value, out, ensure_ascii=False, allow_nan=False)
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(path)


def source():
    from .current_round import folder
    active=folder()
    if active:
        plan=read(active/'plan.json')
        questions=read(REPORT/'gw/questions.json')['items']
        return dict(questions=questions,rows={k:dict(calls=plan['calls'].get(k,[])) for k in questions},
                    round=plan['id'],budget={'limit':plan.get('limit','0'),'cumulative':'0'})
    run = read(FOLDER/(NAME+'.json'))
    questions = REPORT/'gw/questions.json'
    if not questions.is_file():
        questions = ROOT/'export/questions.json'
    try:
        run['questions'] = recorded_questions(run, questions.read_text(encoding='utf-8'))
    except (ValueError,KeyError) as exc:
        raise InvalidSettings('用例目录已更改，请重新生成报告。') from exc
    run['rows']={k:run['rows'][k] for k in run['questions']}
    return run


def validate_retest(key, data, row, folder):
    """Run before moving assets, swapping the index and serving after a restart."""
    if row['id'] != key or not re.fullmatch(r'[a-f0-9]{32}',row['token']):
        raise ValueError('复测归属不一致')
    question = data['questions'][key]
    validate(row, question)
    film = row['recording']
    prefix = f"local-runs/{key}/{row['token']}/{key}"
    for field,ext,checksum in (('movie','.mp4','sha256'),('record','.json','recordSha256')):
        path = folder/(key+ext)
        if film[field] != prefix+ext or path.is_symlink() or digest(path.read_bytes()) != film[checksum]:
            raise ValueError('录像和索引不一致')
    side = read(folder/(key+'.json'))
    if side['steps'] != film['steps'] or side['assertions'] != row['assertions'] or side['receipts'] != row['receipts']:
        raise ValueError('验收证据不一致')
    receipts = row['receipts']
    if (len({e['ref'] for e in receipts})!=len(receipts) or
        not all(e.get('billMatched') and e.get('ref') for e in receipts) or
        not set(data['rows'][key].get('calls',[])) <= {e['id'] for e in receipts}):
        raise ValueError('缺少独立计费凭据')
    return row


def prepare(path):
    for name in ('events', 'private', 'checks', 'raw', 'stage'):
        (path/name).mkdir(mode=0o700)
    for name in SCRIPTS:
        shutil.copyfile(LAB/name, path/name)
    shutil.copyfile(WORK/'sequence'/'encode.py', path/'encode.py')
    shutil.copyfile(ROOT/'gateway_bench'/'retest_capture.mjs', path/'case.mjs')
    shutil.copyfile(ROOT/'gateway_bench'/'retest_login.py', path/'mail.py')


def reserve(store, limit, cost):
    # A crash leaves the maximum reserved. Never retry an unsettled charge automatically.
    file = store/'budget.json'
    used = Decimal(read(file)['used']) if file.exists() else Decimal(0)
    if used+cost > limit:
        raise InvalidSettings('剩余预算不足，未发起模型请求。')
    save(file, {'used':str(used+cost)})
    return used


def settle(path, store, used, reserved):
    total = Decimal(0)
    for file in (path/'events').glob('*.json'):
        event = read(file)
        total += Decimal(event['meteredUsd'] if event.get('billMatched') else event['reserved'])
    voice = path/'checks/realtime.json'
    if voice.exists():
        result = read(voice)
        total += Decimal(result['delta']) if result.get('balanceChecked') else Decimal('0.10')
    if total.is_finite() and 0 <= total <= reserved:
        save(store/'budget.json', {'used':str(used+total)})


def round_cost(batch):
    """Reserve unconfirmed requests too. The benchmark can run after the UI starts."""
    from .current_round import folder
    base = folder()
    if base is None or read(base/'plan.json')['id'] != batch:
        raise InvalidSettings('本轮测试目录已切换，请刷新后重试。')
    charges = []
    for path in (base/'events').glob('*.json'):
        row = read(path)
        charges.append(row.get('meteredUsd') if row.get('billMatched') else row.get('reserved'))
    voice = base/'checks/realtime.json'
    if voice.is_file():
        event = read(voice)
        charges.append(event.get('meteredUsd') if event.get('billMatched') else max(
            Decimal('0.10'), Decimal(str(event.get('eventCost') or 0))))
    values = [Decimal(str(cost)) for cost in charges]
    if not all(x.is_finite() and x >= 0 for x in values):
        raise InvalidSettings('本轮费用异常，未发起模型请求。')
    return sum(values, Decimal(0))


def perform(key, data, store, progress, timing=False):
    # These are the branches with a complete business evaluator in retest_worker.
    # Check this before reserving funds, launching a browser or sending a request.
    if key not in AUTOMATED:
        raise InvalidSettings('本题还需人工执行并核对三项验收条件。未启动调用，已有结果保持不变。')
    from .billing_scope import team_key
    from .local_vault import Keychain
    team_key(WORK, Keychain(), check_account=True)
    row = data['rows'][key]
    voice = key=='ZDR01'
    cap = (Decimal('.50') if row['calls'] else 0) + (Decimal('.10') if voice else Decimal(0))
    extra = data['rows'].get('API02',{}).get('presetReview',{})
    remaining = (Decimal(data['budget']['limit'])-Decimal(data['budget']['cumulative'])
                 -Decimal(extra.get('charged','0'))-Decimal(extra.get('timing',{}).get('charged','0'))
                 -(round_cost(data['round']) if data.get('round') else Decimal(read(ROOT/'studies/gateway-infron/acceptance/team_checks.json')['activity']['cost'])))
    token = uuid4().hex
    with TemporaryDirectory(prefix='run-', dir=WORK) as name:
        path = Path(name)
        prepare(path)
        used = reserve(store, remaining, cap)
        save(path/'plan.json',dict(id=key,calls=row['calls'],voice=voice,token=token,left=str(remaining-used),
                                  presetConsent=key=='API02',timing=timing,criteria=data['questions'][key]['criteria']))
        env = {'PATH':os.pathsep.join([str(Path.home()/'.local/bin'),'/opt/homebrew/bin',
                                      '/usr/local/bin','/usr/bin','/bin','/usr/sbin','/sbin']),
               'HOME':str(Path.home()),'LANG':'en_US.UTF-8'}
        if 'TMPDIR' in os.environ:
            env['TMPDIR'] = os.environ['TMPDIR']
        process = subprocess.Popen([LAB/'env/lab/bin/python','-IB',RUNNER,path,'--execute'],
                                   cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                   stdin=subprocess.DEVNULL,start_new_session=True)
        deadline = datetime.now(timezone.utc).timestamp()+900
        try:
            while process.poll() is None:
                if datetime.now(timezone.utc).timestamp()>deadline:
                    raise TimeoutError()
                mark = path/'phase.json'
                if mark.exists():
                    progress(read(mark)['key'])
                try:
                    process.wait(timeout=.6)
                except subprocess.TimeoutExpired:
                    pass
            if (path/'phase.json').exists():
                progress(read(path/'phase.json')['key'])
            settle(path,store,used,cap)
            if process.returncode:
                raise RuntimeError('interrupted')
        finally:
            if process.poll() is None:
                os.killpg(process.pid, 15)
                process.wait()
        progress('check')
        result = read(path/'result.json')
        folder = path/'stage'/key
        rec = result['recording']
        if (result['id']!=key or rec['movie']!=f'local-runs/{key}/{token}/{key}.mp4'
                or not 60000 <= rec['durationMs'] <= 180000 or min(rec['pages'],rec['clicks']) < 20
                or not result['checks'] or not (folder/(key+'.mp4')).stat().st_size
                or not set(row['calls']) <= {r['id'] for r in result['receipts'] if r.get('billMatched')}):
            raise ValueError('incomplete')
        validate_retest(key, data, result, folder)
        target = store/'media'/key
        target.mkdir(parents=True,exist_ok=True,mode=0o700)
        folder.rename(target/token)
        return result


class Retests:
    def __init__(self, store=STORE, worker=perform, data=None):
        self.store, self.worker = store.resolve(), worker
        self.data = source() if data is None else data
        self.lock = threading.Lock()
        self.job = None
        self.store.mkdir(parents=True, mode=0o700,exist_ok=True)
        self.path = self.store/'latest.json'
        self.current = read(self.path) if self.path.exists() else {'revision':'','latest':{}}
        for key, row in list(self.current['latest'].items()):
            try:
                validate_retest(key,self.data,row,self.store/'media'/key/row['token'])
            except (ValueError,KeyError,TypeError,OSError,AssertionError):
                del self.current['latest'][key]
                self.current['revision'] = uuid4().hex

    def _work(self, key, timing=False):
        phase = 'prepare'
        def update(value):
            nonlocal phase
            if value in MESSAGES and value!=phase:
                with self.lock:
                    phase = value
                    self.job['message'] = MESSAGES[phase]
        try:
            with (self.store/'run.lock').open('a') as mutex:
                fcntl.flock(mutex,fcntl.LOCK_EX|fcntl.LOCK_NB)
                options = {'timing':True} if timing else {}
                result = self.worker(key, self.data, self.store, update, **options)
                update('check')
                validate_retest(key,self.data,result,self.store/'media'/key/result['token'])
                with self.lock:
                    latest = {**self.current['latest'], key:result}
                    state = {'revision':uuid4().hex,'latest':latest}
                    save(self.path,state)
                    self.current = state
                    self.job = dict(id=key,state='done',message='复测完成')
            # Only remove older local captures of this question after the atomic swap.
            folder = self.store/'media'/key
            if folder.is_dir():
                for old in folder.iterdir():
                    if re.fullmatch('[a-f0-9]{32}',old.name) and old.name!=result['token']:
                        shutil.rmtree(old,ignore_errors=True)
        except Exception as exc:
            with self.lock:
                self.job = dict(id=key,state='failed',message=str(exc) if isinstance(exc,InvalidSettings) else ERRORS[phase])

    def handle(self, body):
        key, op = body.get('id'), body.get('op')
        timing = False
        if op=='replay':
            from .policy_tests import KEYS, replay_plans
            if (set(body)!={'op','id'} or not isinstance(key,str) or key not in KEYS
                    or not self.data['questions'].get(key,{}).get('boundary','').startswith('只在本地回放')):
                raise InvalidSettings('仅可运行本地回放任务。')
            with self.lock:
                result = replay_plans(self.data['questions'],[key])[key]
                save(self.store/(key+'-policy.json'),result)
            return {'policy':result}
        if key=='API02' and op=='start':
            if body.get('temporaryPreset') is not True:
                raise InvalidSettings('请先确认本次临时预设、测试密钥与费用上限。')
            timing = body.get('timing',False)
            if type(timing) is not bool:
                raise InvalidSettings('请选择预设复测方式。')
            body = {k:v for k,v in body.items() if k not in ('temporaryPreset','timing')}
        if (set(body)-{'op','id','revision'} or op not in ('start','state')
                or (op=='start' or key is not None) and
                (not isinstance(key,str) or key not in self.data['rows'])):
            raise InvalidSettings('请选择有效的测试项。')
        with self.lock:
            if op=='start' and (not self.job or self.job['state']!='running'):
                self.job = dict(id=key,state='running',message=MESSAGES['prepare'])
                threading.Thread(target=self._work,args=(key,timing),daemon=True).start()
            result = dict(job=self.job.copy() if self.job else None,revision=self.current['revision'])
            if self.data.get('round'):result['round']=self.data['round']
            # Only the local report can link to this machine's batch results.
            if self.store==STORE.resolve() and (REPORT/'full-regression/index.html').is_file():
                result['fullRegression']=True
            if key and (self.store/(key+'-policy.json')).is_file():
                policy = read(self.store/(key+'-policy.json'))
                if (policy.get('id')==key and [a['expected'] for a in policy['assertions']]
                        == self.data['questions'][key]['criteria']):
                    result['policy']=policy
            if result['revision']!=body.get('revision'):
                result['latest'] = self.current['latest']
            return result

    def media(self, raw):
        match = re.fullmatch(r'/gw/local-runs/([A-Z]+[0-9]+)/([0-9a-f]{32})/([A-Za-z0-9]+[.](?:mp4|json|jpg))', raw)
        if not match:
            return None
        key, token, file = match.groups()
        item = self.current['latest'].get(key)
        if not item or token!=item['token']:
            return None
        if file not in {key+ext for ext in ('.jpg','.mp4','.json')} and not re.fullmatch('[0-9a-f]{64}[.]jpg',file):
            return None
        return self.store/'media'/key/token/file

