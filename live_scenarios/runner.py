"""Live browser batches and separately identified, untrusted external submissions."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from journey.recording import check_tools
from .evidence import collect, witnessed
from .grading import evaluate_run
from .schema import ROOT, select_scenarios
from .storage import create_batch, now_utc, save_run


def _persist(db, batch, scenario, item, root, *, internal=False):
    item = dict(item)
    json.dumps(item,allow_nan=False)
    item.setdefault('elapsed_ms', 0)
    item.setdefault('started_utc', '')
    item.setdefault('ended_utc', '')
    item.setdefault('steps', [])
    item.setdefault('output', {})
    if not isinstance(item['steps'], list) or not all(isinstance(t,dict) for t in item['steps']):
        raise ValueError("steps 必须是步骤对象列表")
    if not all(isinstance(item[k], str) for k in ("started_utc","ended_utc")):
        raise ValueError("起止时间必须为字符串")
    if type(item['elapsed_ms']) is not int or not 0 <= item['elapsed_ms'] < 2**63:
        raise ValueError("elapsed_ms 必须是非负毫秒数")
    if not isinstance(item["output"], dict):
        raise ValueError("output 必须是对象")
    snapshot = item.get('pricing_snapshot') if internal and scenario['id']=='L10' else None
    ev = evaluate_run(scenario, item, observation=witnessed(snapshot) if snapshot else None)
    if snapshot:
        ev['pricing_snapshot'] = snapshot
    shot, video = collect(item, root, ev, internal=internal)
    run_id = save_run(db,batch_id=batch,scenario_id=scenario['id'],evaluation=ev,
                      screenshot_bytes=shot, video_bytes=video,
                      **{k:item[k] for k in ('started_utc','ended_utc','steps','elapsed_ms','output')})
    return {'scenario_id':scenario['id'],'run_id':run_id,
            **{k:ev[k] for k in ('status','passed_assertions','total_assertions','failures')},
            'verified_pass':ev['status']=='PASS' and ev['evidence']['verified'],
            'evidence_issues':ev['evidence']['reasons'],'findings':len(ev['ux_findings'])}


def _browser(js, timeout):
    return subprocess.run(['ego-browser','nodejs','-e',js],stdin=subprocess.DEVNULL,
                          text=True,capture_output=True,timeout=timeout,check=False)


def run_ego_batch(db, *, spec="all", model="ego-browser-chromium", space=None):
    scenarios = select_scenarios(spec)
    name = json.dumps(space or f"infron-live-{uuid4().hex[:8]}")
    batch = create_batch(db,actor="automation",driver="ego-browser-live",model=model,
                         metadata={"scenario_count":len(scenarios),"clock":"elapsed_ms","recording":"cdp"})
    rows = []
    stop = None
    opened = False
    try:
        try:
            check_tools()
        except (OSError,ValueError,subprocess.SubprocessError):
            stop = "缺少可用的 ego-browser 或 FFmpeg 视频工具"
        # One round per task. Commit even when the following round never returns.
        for s in scenarios:
            sid = s['id']
            with TemporaryDirectory(prefix='infron-live-') as d:
                root = Path(d)
                if not stop:
                    boot = 'useTaskSpace' if space or opened else 'createTaskSpace'
                    js = (f"const task=await {boot}({name});"
                          f"const mod=await import({json.dumps((ROOT/'probes.mjs').as_uri())});"
                          f"await mod.runLiveBatch(task.page('p1'),"
                          f"{json.dumps([{'id':sid, 'probe':s['probe']}])},{json.dumps(d)});")
                    try:
                        proc = _browser(js,150)
                        if proc.returncode:
                            stop = f"浏览器进程退出 {proc.returncode}，后续任务暂停"
                        else:
                            opened = True
                    except (OSError,subprocess.SubprocessError):
                        stop = '浏览器不可用或执行超时'
                path = root/(sid+'.json')
                if path.exists():
                    item = json.loads(path.read_text())
                    if item.get('scenario_id')!=sid:
                        raise ValueError('场景结果与计划不一致')
                    if item.get('blocked'):
                        stop = '出现验证、私有页面或环境限制，本批后续任务未执行'
                else:
                    stop = stop or '浏览器未返回完整场次'
                    item = {'scenario_id':sid,'blocked':True,'error':stop}
                row = _persist(db,batch,s,item,root,internal=True)
                rows.append((sid,row['status'],row['findings']))
                print(sid,row['status'],row['passed_assertions'],'/',row['total_assertions'],
                      '已验证通过' if row['verified_pass'] else row['evidence_issues'],file=sys.stderr,flush=True)
    finally:
        if opened and not space and not stop:
            try:
                _browser(f"const task=await useTaskSpace({name});await task.finish({{keep:[]}});",30)
            except (OSError,subprocess.SubprocessError):
                print('任务页未自动关闭',file=sys.stderr)
    return batch, rows


def record_agent_submission(db, *, submissions_path, model="web-agent", metadata=None):
    path = Path(submissions_path).resolve()
    raw = json.loads(path.read_text(encoding='utf-8'))
    items = raw.get('runs') if isinstance(raw,dict) else raw
    if not isinstance(items,list) or not items or not all(isinstance(i,dict) for i in items):
        raise ValueError("Agent 提交结果必须是非空列表")
    catalog = {s['id']:s for s in select_scenarios('all')}
    ids = [i.get('scenario_id') for i in items]
    if not all(isinstance(k,str) and k in catalog for k in ids) or len(set(ids)) != len(ids):
        raise ValueError('存在未知或重复场景')
    batch = create_batch(db,actor="agent",driver="live-web-agent",model=model,
                         metadata={"declared":metadata or {}, "context":"unverified",
                                   "imported_utc":now_utc(),"scenario_count":len(ids)})
    return batch, [_persist(db,batch,catalog[sid],entry,path.parent)
                   for sid,entry in zip(ids,items,strict=True)]
