"""Disk-backed bridge for a dedicated recorded browser tab. No localhost port is needed."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from time import monotonic, sleep, time
from uuid import uuid4

from .browser import parse_action
from .computer_ui import describe, feedback, page_html, setup
from .environment import Session
from .recording import check_tools, store_capture
from .storage import block_pending, checkpoint, connect, dump, now, plan, save
from .tasks import BUILD, ROOT, SNAPSHOT, TASKS, TIME_LIMIT
from .world import bind


def write(path, data):
    temp = path.with_suffix(".part")
    temp.write_text(dump(data), encoding="utf8")
    temp.replace(path)


def interact(slot, moves):
    """Send one explicit group of visible UI moves and return the resulting page."""
    if (slot.name!="control" or not slot.is_dir() or slot.is_symlink()
            or not re.fullmatch(r"tab-[a-z0-9_]+",slot.parent.name)):
        raise ValueError("找不到正在运行的控制目录")
    if (not isinstance(moves,list) or len(moves)>16 or
            any(not isinstance(move,(str,dict)) for move in moves) or len(dump(moves))>4096):
        raise ValueError("每次传入最多 16 个按钮名称或字段对象")
    lock = slot/"lock"
    lock.touch(exist_ok=False)
    try:
        token = uuid4().hex
        if (slot/"request.json").exists() or (slot.parent/"failed.json").exists():
            raise ValueError("上一条操作尚未结束或录制器已中断")
        write(slot/"request.json",{"id":token,"deadline":round((time()+45)*1000),"moves":moves})
        result = wait_for(slot/"result.json",slot.parent,None,60)
        if result["id"]!=token:
            raise ValueError("操作响应不匹配，请重新检查页面状态")
        (slot/"result.json").unlink()
        del result["id"]
        return result
    finally:
        lock.unlink(missing_ok=True)


def invocation(root, space, page, controls=False):
    attach = bool(space)
    space = space or "Infron recording " + root.name[-8:]
    boot = "useTaskSpace" if attach else "createTaskSpace"
    code = (
        f'const task=await {boot}({json.dumps(space,ensure_ascii=False)});'
        f'const page=task.page({json.dumps(page)});'
        f'const recorder=await import({json.dumps((ROOT/"recorder.mjs").resolve().as_uri())});'
        f'await recorder.runRecorder(page,{json.dumps(str(root))},{json.dumps(controls)});'
    )
    return ["ego-browser","nodejs","-e",code], space


def finish_invocation(label):
    """A separate browser round releases only the space this command created."""
    code = (f'const task=await useTaskSpace({json.dumps(label,ensure_ascii=False)});'
            'await task.finish({keep:[]});')
    return ["ego-browser","nodejs","-e",code]


def wait_for(path, root, process, seconds, optional=False):
    deadline = monotonic()+seconds
    while not path.exists():
        if (root/"failed.json").exists() or (process is not None and process.poll() is not None):
            raise ValueError("网页录制器已退出")
        if monotonic() >= deadline:
            if optional:
                return None
            raise ValueError("未收到网页录制器响应")
        sleep(.025)
    return json.loads(path.read_text())


def answer(session, packet, presented):
    """Honor the DOM submit timestamp. A stale form or duplicate submit is never executed."""
    previous = len(session.events)
    if packet is None:
        session.step({},TIME_LIMIT*1000+1)
    else:
        timestamp = packet["submitted"]-presented
        if (type(timestamp) is not int or type(packet["step"]) is not int
                or packet["step"] != session.steps or timestamp < session.ms):
            raise ValueError("网页步骤或时钟无效")
        fields = packet["fields"]
        if not isinstance(fields,dict) or not all(isinstance(v,str) and len(v)<=256 for v in fields.values()):
            raise ValueError("网页输入格式异常")
        session.step(parse_action(fields),timestamp)
    reply = feedback(session, previous)
    if len(session.events) > previous:
        reply["seq"] = previous
    if session.stop:
        note = {"finished":"已保存本轮操作。","timeout":"已达到时间限制。","step_limit":"已达到步数限制。"}
        reply.update(finished=session.stop,note=note.get(session.stop,"本轮已停止。"))
        if session.stop == "finished":
            reply["submission"] = describe({k:v for k,v in session.events[-1]["action"].items() if k!="op"})
    return reply


def archive(db_path, folder, run_id):
    """One background encoder keeps the next trial independent of MP4 processing time."""
    with closing(connect(db_path)) as db:
        manifest = store_capture(db,folder,run_id)
    print(f"已保存 {run_id} · {manifest['duration_ms']/1000:.2f}s · "
          f"{manifest['source_frames']} 个来源帧",flush=True)
    shutil.rmtree(folder)


def resume_batch(db, batch, name, context):
    """Only never-started slots can resume. Preserve every actual attempt and its evidence."""
    with db:
        prior = db.execute("SELECT * FROM batches WHERE batch=? AND driver='browser-agent'",
                           (batch,)).fetchone()
        if not prior:
            raise ValueError("未找到网页录制批次")
        env = json.loads(prior["environment"])
        if (not env.get("video_required") or env.get("version")!=SNAPSHOT or env.get("build")!=BUILD
                or name!=prior["model"] or context!=env["context"] or not env.get("interruption")):
            raise ValueError("只能续跑中断的同版本批次，模型和上下文须与原批次一致")
        change = db.execute("""UPDATE runs SET status='PLANNED', stop=NULL, ended=NULL
            WHERE batch=? AND status='BLOCKED' AND stop='batch_aborted'
            AND started IS NULL AND result IS NULL AND NOT EXISTS
            (SELECT 1 FROM events WHERE events.run_id=runs.run_id)""",(batch,))
        if change.rowcount == 0:
            raise ValueError("没有可续跑的未开始任务")
        env.setdefault("resumptions",[]).append(
            {"at":now(),"unstarted":change.rowcount,"reason":env.pop("interruption")})
        db.execute("UPDATE batches SET environment=? WHERE batch=?",(dump(env),batch))
    return batch


def record(db, tasks, name, context, *, space=None, page="p1", external=False, work=None,
           resume=None, controls=False, followup_of=None, study=None):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,96}",name) or not re.fullmatch(r"p[1-9][0-9]*",page):
        raise ValueError("模型名或浏览器标签页编号无效")
    if not space and page!="p1":
        raise ValueError("自选标签页时必须指定已准备好的任务空间")
    check_tools()
    db_path = db.execute("PRAGMA database_list").fetchone()["file"]
    if not db_path:
        raise ValueError("录屏须使用文件数据库")
    parent = Path(work or "work/capture").resolve()
    parent.mkdir(parents=True, exist_ok=True)
    metadata = {"interface":"computer-use","context":context,"identity":"participant-declared",
                "recorder":"ego-browser · Chromium CDP","video_required":True,
                "generation":"网页操作 · 标签页实录",
                "control":"单进程网页操作" if controls else "浏览器参与者"}
    if followup_of:
        originals = {r[0] for r in db.execute("SELECT task_id FROM runs WHERE batch=? AND started IS NOT NULL",
                                              (followup_of,))}
        if resume or not tasks or not all(t["id"] in originals for t in tasks):
            raise ValueError("复测须指定包含相同场景的原始批次，不能同时续跑")
        metadata["followup_of"] = followup_of
        previous = json.loads(db.execute("SELECT environment FROM batches WHERE batch=?",(followup_of,)).fetchone()[0])
        if study and study != previous.get("study"):
            raise ValueError("复测必须沿用原实验设计")
        study = previous.get("study")
    if study:
        if resume:
            raise ValueError("续跑时无需指定设计文件")
        metadata["study"] = study
    if resume and tasks:
        raise ValueError("续跑按原计划选题，请移除 --tasks")
    batch = resume_batch(db,resume,name,context) if resume else plan(
        db,tasks,study["conditions"] * study["trials"] if study else 1,"browser-agent",name,"tools",metadata)
    if resume:
        study = json.loads(db.execute("SELECT environment FROM batches WHERE batch=?", (batch,)).fetchone()[0]).get("study")
    all_rows = db.execute("SELECT run_id,task_id,status,attempt FROM runs WHERE batch=? ORDER BY rowid",
                          (batch,)).fetchall()
    rows = [r for r in all_rows if r["status"]=="PLANNED"]
    root = Path(tempfile.mkdtemp(dir=parent,prefix="tab-"))
    command,label = invocation(root,space,page,controls)
    process = session = started = None
    encoder = ThreadPoolExecutor(max_workers=1)
    jobs = []
    saved = False
    try:
        (root/"trial.html").write_text(page_html(),encoding="utf8")
        for row in rows:
            (root/row["run_id"]).mkdir()
        write(root/"batch.json",[row["run_id"] for row in rows])
        print(f"批次 {batch} · {label} · {page} · 共 {len(rows)} 题",flush=True)
        if controls:
            (root/"control").mkdir(mode=0o700)
            print("交互目录 " + str(root/"control"),flush=True)
        if external:
            print("在另一个终端启动专用标签页的录制进程",flush=True)
            print(shlex.join(command),flush=True)
        else:
            process = subprocess.Popen(command,stdin=subprocess.DEVNULL)
        for index,row in enumerate(rows,1+len(all_rows)-len(rows)):
            run_id = row["run_id"]
            folder = root/run_id
            session = Session(bind(row["task_id"],study,row["attempt"]),run_id)
            started, saved = None, False
            write(folder/"setup.json",setup(session,index,len(all_rows)))
            print(f"{index}/{len(all_rows)} · 等待在页面点击开始本轮",flush=True)
            launch = wait_for(folder/"started.json",root,process,1850)
            if launch["run_id"] != run_id:
                raise ValueError("录制器启动了错误的场次")
            presented = launch["presented"]
            started = datetime.fromtimestamp(presented/1000,timezone.utc).isoformat(timespec="milliseconds")
            checkpoint(db,session,started,{})
            while not session.stop:
                step = session.steps
                path = folder/f"action-{step}.json"
                deadline = max(0, presented/1000 + TIME_LIMIT + .4 - time())
                packet = wait_for(path,root,process,deadline,optional=True)
                if path.exists():
                    path.unlink()
                response = answer(session,packet,presented)
                if session.stop:
                    save(db,session,started,{})
                    saved = True
                else:
                    checkpoint(db,session,started,{})
                write(folder/f"response-{step}.json",response)
            wait_for(folder/"capture.json",root,process,25)
            jobs.append(encoder.submit(archive, db_path, folder, run_id))
        if process and process.wait(timeout=30):
            raise ValueError("浏览器进程未正常关闭")
        for job in jobs:
            job.result()
        if not space:
            finish = finish_invocation(label)
            if external:
                print("录制进程正常退出后，可在独立命令中关闭本次新建的专用空间",flush=True)
                print(shlex.join(finish),flush=True)
            else:
                try:
                    result = subprocess.run(finish,stdin=subprocess.DEVNULL,timeout=30)
                    if result.returncode:
                        print("录像已保存，未能自动关闭测试空间",label,file=sys.stderr)
                except (OSError,subprocess.TimeoutExpired):
                    print("录像已保存，未能自动关闭测试空间",label,file=sys.stderr)
        shutil.rmtree(root)
        return batch
    except BaseException:
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait(timeout=10)
        if session and started and not saved:
            session.stop = "blocked"
            save(db,session,started,{"diagnostic":"capture_interrupted"})
        block_pending(db,batch,"网页录制中断，未完成的录像不作为完整证据")
        # A disconnect can occur between trials while earlier frames are still encoding.
        # Never remove those sources on the basis of the next trial's empty start time.
        if saved or started or jobs or external or any(root.glob("*/frames.jsonl")):
            print(f"已保留本轮临时材料供本机检查 · {root}",file=sys.stderr)
        else:
            shutil.rmtree(root,ignore_errors=True)
        raise
    finally:
        encoder.shutdown(wait=True)
