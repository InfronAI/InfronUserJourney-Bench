"""Tab-only live video evidence. MP4s are encoded from browser frames, never from events."""

from datetime import datetime
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .storage import dump, get_run, replay
from .tasks import TASKS, public

FPS = 24
KIND = "chromium-tab-screencast"
ID = re.compile(r"[0-9a-f]{16}")


def check_tools():
    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe", "ego-browser")):
        raise ValueError("网页实录需要 ego-browser、ffmpeg 和 ffprobe")
    encoders = subprocess.run(["ffmpeg","-v","error","-encoders"],
                              capture_output=True, text=True, timeout=20)
    if encoders.returncode or "libx264 " not in encoders.stdout:
        raise ValueError("本机 FFmpeg 缺少 libx264 编码器")


def ffmpeg(*args, cwd=None):
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args]
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=600)
    if proc.returncode:
        raise ValueError("录像编码或解码失败 · " + proc.stderr.decode(errors="replace")[-500:])


def probe(path):
    """Inspect presentation timestamps, not just the nominal frame rate in the header."""
    proc = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                           "packet=pts_time:stream=codec_name,codec_type,width,height,pix_fmt,r_frame_rate:"
                           "format=format_name,duration",
                           "-of", "json", str(path)], capture_output=True, timeout=60)
    if proc.returncode:
        raise ValueError("无法读取录像")
    data = json.loads(proc.stdout)
    streams = data["streams"]
    if (len(streams) != 1 or streams[0]["codec_name"] != "h264"
            or "mp4" not in data["format"]["format_name"]):
        raise ValueError("需要仅含单路 H.264 视频的 MP4")
    video = streams[0]
    if (video.get("codec_type") != "video" or Fraction(video["r_frame_rate"]) != FPS
            or video.get("pix_fmt") not in ("yuv420p", "yuvj420p")):
        raise ValueError("录像帧率或像素格式不符")
    duration = round(float(data["format"]["duration"])*1000)
    pts = sorted(round(float(p["pts_time"])*1000) for p in data["packets"])
    if (not pts or pts[0]!=0 or len(set(pts))!=len(pts) or abs(pts[-1]+1000/FPS-duration)>2):
        raise ValueError("录像播放时间戳不完整")
    info = {"width":video["width"], "height":video["height"], "duration_ms":duration}
    holds = [[a,b] for a,b in zip(pts,pts[1:]) if b-a>1000/FPS+1]
    if holds:
        # A few early recordings used a variable cadence when Chromium resized by a pixel.
        # Preserve the original file, and disclose the actual intervals in its report.
        info["variable_timing"] = {"frames":len(pts), "holds_ms":holds,
                                   "mean_fps":round(1000*len(pts)/duration,2)}
    return info


def frame_list(folder, capture):
    """Preserve real dwell times between compositor updates, including the final idle period."""
    start, end = capture["start"], capture["end"]
    frames = [json.loads(line) for line in (folder / "frames.jsonl").read_text().splitlines()]
    if (type(start) is not int or type(end) is not int or len(frames) < 3 or end <= start or frames[0] != start
            or not all(type(ms) is int for ms in frames) or max(frames) != end):
        raise ValueError("没有完整的标签页帧流")
    entries = []
    # CDP JPEG compression may deliver frames out of order. Use compositor time.
    if any(type(ms) is not int or ms < start-2000 or ms > end+2000 for ms in frames):
        raise ValueError("浏览器时钟与录像不一致")
    for index, timestamp in sorted(enumerate(frames),key=lambda x:x[1]):
        frame = folder / f"{index:06d}.jpg"
        if not frame.is_file() or frame.is_symlink():
            raise ValueError("缺少浏览器画面")
        # Collapse changes sharing one millisecond to the last visible state.
        t = max(0, min(timestamp-start, end-start))
        if entries and entries[-1][0] == t:
            entries.pop()
        entries.append((t, frame.name))
    if entries[0][0] > 500 or len(entries) < 3:
        raise ValueError("未录到任务开始画面")
    # A visible countdown updates every second, including while the participant is idle.
    # Do not pass off two screenshots with a stalled recording between them as a video.
    gaps = [(a[0],b[0]) for a,b in zip(entries,entries[1:])]
    gap = max(b-a for a,b in gaps)
    timestamps = [item["at"]-start for item in capture["interactions"]]
    timestamps.extend(item["visible"]-start for item in capture["feedback"])
    degraded = []
    idle, delays, initial, inputs, navigation = [], [], [], [], []
    for a,b in gaps:
        if b-a <= 2500:
            continue
        if (not capture.get("index_lost") and b-a<=10000 and a<capture["presented"]-start<=b
                and not any(t<b for t in timestamps)):
            initial.append([a,b])
            continue
        actions = [i["kind"] for i in capture["interactions"] if a<i["at"]-start<b]
        if capture.get("reviewed_navigation") and b-a <= 5000 and actions == ["focus","click"]:
            targets = {i["target"] for i in capture["interactions"] if a<i["at"]-start<b}
            if (len(targets) == 1 and next(iter(targets)).startswith("nav.")
                    and not any(a<e["visible"]-start<b for e in capture["feedback"])):
                navigation.append([a,b])
                continue
        if (capture.get("reviewed_end") and b-a<=4000 and actions==["input"]
                and not any(a<i["visible"]-start<b for i in capture["feedback"])):
            inputs.append([a,b])
            continue
        if (capture.get("reviewed_end") and b-a <= 10000 and capture["feedback"]
                and capture["feedback"][-1]["submitted"]-start <= a
                and a < capture["feedback"][-1]["visible"]-start < b
                and not any(a<i["at"]-start<b for i in capture["interactions"])):
            delays.append([a,b])
            continue
        if capture.get("archive_gaps") and b-a<=10000 and any(a<t<b for t in timestamps):
            degraded.append([a,b])
            continue
        if b-a > 10000 or capture.get("index_lost") or any(a<t<b for t in timestamps):
            raise ValueError(f"录制中断或交互时缺帧 · {a} 至 {b} ms")
        idle.append([a,b])
    capture["idle_gaps"] = idle
    capture["navigation_gaps"] = navigation
    capture["degraded_gaps"] = degraded
    capture["start_gaps"] = initial
    capture["input_gaps"] = inputs
    capture["end_gaps"] = delays
    anchors = capture.get("anchors",[])
    if not capture.get("index_lost"):
        if (not anchors or anchors[0]["kind"]!="present" or anchors[0]["at"]<capture["presented"]
                or any(type(a["index"]) is not int or not 0 <= a["index"] < len(frames)
                       or frames[a["index"]]!=a["at"] for a in anchors)
                or any(a["index"]>=b["index"] or a["at"]>b["at"] for a,b in zip(anchors,anchors[1:]))):
            raise ValueError("缺少原始标签页画面")
        tail = 100 if capture.get("reviewed_end") else 400
        if not capture.get("partial") and (anchors[-1]["kind"]!="end" or anchors[-1]["at"]>end-tail):
            raise ValueError("缺少结束画面")
    entries[0] = (0, entries[0][1])
    entries.append((end-start, entries[-1][1]))
    lines = ["ffconcat version 1.0"]
    for (time, name), (until, _) in zip(entries, entries[1:]):
        if until > time:
            lines += [f"file {name}", "option framerate 1000", f"duration {(until-time)/1000:.3f}"]
    lines += ["file " + entries[-1][1], "option framerate 1000"]
    (folder / "frames.ffconcat").write_text("\n".join(lines) + "\n")
    return len(frames),gap


def encode(folder, duration_ms, *, cover=None):
    # Compositor frames can fluctuate by one or two pixels during UI changes.
    # Resetting the filter chain on each resize loses pending FPS timestamps.
    raw = subprocess.run(["ffprobe","-loglevel","error","-select_streams","v:0",
        "-show_entries","stream=width,height","-of","csv=p=0","000000.jpg"],
        cwd=folder,timeout=20,capture_output=True)
    if raw.returncode or not re.fullmatch(rb"[0-9]+,[0-9]+",raw.stdout.strip()):
        raise ValueError("无法读取录像首帧")
    width,height = map(int,raw.stdout.strip().split(b","))
    if min(width,height)<2:
        raise ValueError("录像首帧尺寸无效")
    target_w = min(1920,width//2*2)
    target_h = int(height*target_w/width/2+.5)*2
    privacy = ""
    if cover is not None:
        x,y,w,h=cover
        if not (all(type(a) is int for a in cover) and 0<=x<x+w<=width and 0<=y<y+h<=height):
            raise ValueError("无效遮挡区域")
        privacy=f"drawbox=x={x}:y={y}:w={w}:h={h}:color=white:t=fill,"
    ffmpeg("-reinit_filter","0","-f","concat","-safe","0","-i","frames.ffconcat","-an","-map_metadata","-1",
           "-filter_threads","4",
           "-vf",f"{privacy}scale={target_w}:{target_h}:flags=lanczos,setsar=1,format=yuv420p,fps={FPS}:round=near",
           "-frames:v",str(round(duration_ms*FPS/1000)),
           "-c:v","libx264","-preset","veryfast","-crf","17","-threads","4",
           "-g",str(FPS*2),"-movflags","+faststart","capture.mp4",cwd=folder)
    info = probe(folder / "capture.mp4")
    if "variable_timing" in info:
        raise ValueError("输出视频存在非预期的帧时间间隔，已保留源帧以便重新编码")
    return info


def build_manifest(run, capture, video_info, frames, gap):
    if (capture["run_id"] != run["run_id"] or
            not (capture.get("closed") or (capture.get("partial") and run["stop"]=="blocked"))):
        raise ValueError("录像未正常结束或场次不匹配")
    start = capture["start"]
    offset = capture["presented"]-start
    duration = video_info["duration_ms"]
    if (offset < 0 or abs(duration - (capture["end"]-start)) > 125
            or duration < offset + run["result"]["elapsed_ms"] - 80):
        raise ValueError("录像未覆盖完整运行时间")
    feedback = capture["feedback"]
    participants = [e for e in run["events"] if e["actor"] == "participant"]
    raw = bool(capture.get("index_lost"))
    if not raw and (len(feedback) != len(participants) or len(capture["anchors"])<len(participants)+1):
        raise ValueError("录像中缺少提交反馈")
    cues = []
    index = 0
    image_ms = None if raw else capture["anchors"][0]["at"]-start
    for event in run["events"]:
        ms = offset + event["ms"]
        if raw:
            # Only the benchmark's original submit times survived. Don't infer
            # missing input events or pretend to know when the page repainted.
            painted = None
        elif event["actor"] == "participant":
            item = feedback[index]
            index += 1
            if item["seq"] != event["seq"] or item["submitted"]-start != ms:
                raise ValueError("提交事件与录像不一致")
            painted = item["visible"]-start
            image_ms = capture["anchors"][index]["at"]-start
            if not ms <= painted <= image_ms <= duration:
                raise ValueError("反馈时间超出录像")
        elif event["actor"] == "user":
            ms = painted
        else:
            painted = ms
        cues.append({"seq":event["seq"], "actor":event["actor"], "ms":ms,
                     "visible_ms":painted, "frame_ms":image_ms})
    interactions = []
    for item in capture["interactions"]:
        ms = item["at"] - start
        kind, target = item["kind"], item["target"]
        if (kind not in ("click","change","input","scroll","submit","focus","toggle")
                or not re.fullmatch(r"[a-z][a-z0-9_.-]{0,55}", target)
                or not 0 <= ms <= duration+50):
            raise ValueError("无效的网页交互标记")
        row = {"ms":ms,"kind":kind,"target":target}
        for key in ("x","y","scroll"):
            if key in item and type(item[key]) is int:
                row[key] = item[key]
        interactions.append(row)
    if not raw and len([r for r in interactions if r["kind"]=="submit"]) < len(participants):
        raise ValueError("缺少网页表单提交标记")
    return {**video_info, "run_id":run["run_id"], "task":run["task_id"], "kind":KIND,
            "evidence_version":1,
            "index_lost":raw,
            "partial":bool(capture.get("partial")),
            "codec":"H.264", "fps":FPS, "source_frames":frames, "offset_ms":offset,
            "max_interval_ms":gap, "captured_ms":capture["end"]-start,
            "idle_gaps":capture["idle_gaps"],
            **({"degraded_gaps": capture["degraded_gaps"]} if capture.get("degraded_gaps") else {}),
            **({"navigation_gaps":capture["navigation_gaps"], "reviewed_navigation":True}
               if capture.get("navigation_gaps") else {}),
            "start_gaps":capture["start_gaps"], "input_gaps":capture["input_gaps"],
            "end_gaps":capture["end_gaps"], "reviewed_end":capture.get("reviewed_end",False),
            "start_epoch_ms":start, "viewport":capture.get("viewport"),
            "cues":cues, "interactions":interactions,
            "timeline_sha256":sha256(dump([cues,interactions]).encode()).hexdigest(),
            "trace_sha256":sha256(dump(run["events"]).encode()).hexdigest()}


def store_capture(db, folder, run_id, *, reviewed_raw=False, partial=False, reviewed_end=False,
                  reviewed_navigation=False, archive_gaps=False):
    run = get_run(db, run_id)
    replay(run)
    if not run["environment"].get("video_required") or "recording" in run:
        raise ValueError("仅能恢复本轮确实采集且尚未存档的录像")
    if sum((partial,reviewed_raw,reviewed_end,reviewed_navigation,archive_gaps))>1:
        raise ValueError("只能选择一种录像恢复方式")
    if partial:
        if reviewed_raw or run["stop"]!="blocked" or (folder/"capture.json").exists():
            raise ValueError("片段仅用于录制中断且判为阻塞的场次")
        progress = json.loads((folder/"progress.json").read_text())
        end = max(int(line) for line in (folder/"frames.jsonl").read_text().splitlines())
        capture = {**progress, "partial":True, "closed":False, "end":end}
    elif reviewed_raw:
        if (folder/"capture.json").exists() or run["stop"]!="finished":
            raise ValueError("仅在提交完成且索引缺失时接受人工核验")
        launch = json.loads((folder/"started.json").read_text())
        end = max(int(line) for line in (folder/"frames.jsonl").read_text().splitlines())
        if end < launch["presented"] + run["result"]["elapsed_ms"] + 400:
            raise ValueError("原始画面未覆盖结束回执")
        capture = {**launch, "closed":True, "index_lost":True, "end":end,
                   "interactions":[], "feedback":[]}
    else:
        capture = json.loads((folder / "capture.json").read_text())
        capture["reviewed_end"] = reviewed_end
        capture["reviewed_navigation"] = reviewed_navigation
        capture["archive_gaps"] = archive_gaps
        if capture.get("index_lost") or capture.get("partial"):
            raise ValueError("不接受缺失界面索引或未完成的 capture.json")
    if (capture["run_id"]!=run_id or
            abs(datetime.fromisoformat(run["started"]).timestamp()*1000-capture["presented"])>1):
        raise ValueError("录像与任务启动记录不一致")
    frames, gap = frame_list(folder, capture)
    info = encode(folder,capture["end"]-capture["start"])
    meta = build_manifest(run, capture, info, frames, gap)
    poster_at = min(info["duration_ms"] // 2,(meta["cues"][0]["frame_ms"] or meta["offset_ms"])+430)
    ffmpeg("-ss",f"{poster_at/1000:.3f}","-i","capture.mp4","-frames:v","1",
           "-q:v","3","-vf","scale=960:-2","poster.jpg",cwd=folder)
    video = (folder / "capture.mp4").read_bytes()
    poster = (folder / "poster.jpg").read_bytes()
    meta.update(bytes=len(video),sha256=sha256(video).hexdigest(),poster_sha256=sha256(poster).hexdigest())
    check_media({**run,"recording":meta}, video, poster)
    with db:
        db.execute("INSERT INTO recordings VALUES(?,?,?,?)",(run_id,dump(meta),video,poster))
        reconcile_archive(db,run["batch"])
    return meta


def reconcile_archive(db, batch):
    """Move a resolved interruption to history without changing any scored result."""
    pending = db.execute("""SELECT 1 FROM runs LEFT JOIN recordings USING(run_id)
        WHERE runs.batch=? AND (runs.started IS NULL OR recordings.run_id IS NULL) LIMIT 1""",
        (batch,)).fetchone()
    if pending:
        return
    env = json.loads(db.execute("SELECT environment FROM batches WHERE batch=?",(batch,)).fetchone()[0])
    if env.get("video_required") and env.get("interruption"):
        env.setdefault("archive_history",[]).append({"reason":env.pop("interruption"),
            "resolution":"已从原始采集材料存档，保留阻塞判定及每段录像的完整性说明。"})
        db.execute("UPDATE batches SET environment=? WHERE batch=?",(dump(env),batch))


def check_media(run, video, poster):
    meta = run["recording"]
    if (not ID.fullmatch(run["run_id"]) or meta["run_id"] != run["run_id"]
            or (meta.get("partial") and run["stop"]!="blocked")
            or meta["task"] != run["task_id"] or meta["kind"] != KIND
            or sha256(video).hexdigest() != meta["sha256"] or len(video) != meta["bytes"]
            or sha256(poster).hexdigest() != meta["poster_sha256"]
            or sha256(dump(run["events"]).encode()).hexdigest() != meta["trace_sha256"]):
        raise ValueError(f"场次与录像校验失败 · {run['run_id']}")
    if (meta.get("evidence_version") != 1 or meta.get("fps")!=FPS or meta.get("codec")!="H.264"
            or not run.get("environment",{}).get("video_required") or not run["started"]
            or meta["offset_ms"] < 0 or abs(datetime.fromisoformat(run["started"]).timestamp()*1000
                                          -meta["start_epoch_ms"]-meta["offset_ms"]) > 1
            or (meta.get("index_lost") and run["stop"]!="finished")
            or len(meta["cues"]) != len(run["events"])
            or meta["max_interval_ms"] > 10000 or meta["source_frames"] < 3
            or abs(meta["captured_ms"]-meta["duration_ms"]) > 125
            or meta["duration_ms"] < run["result"]["elapsed_ms"]+meta["offset_ms"]-80
            or sha256(dump([meta["cues"],meta["interactions"]]).encode()).hexdigest() != meta["timeline_sha256"]):
        raise ValueError("录像标记或时长不符")
    if not meta.get("index_lost"):
        submits = [i for i in meta["interactions"] if i["kind"]=="submit"]
        actions = [e for e in run["events"] if e["actor"]=="participant"]
        # A late click can race the timeout. The simulator records no scored step in that case.
        if (run["stop"]=="timeout" and len(submits)==len(actions)+1
                and submits[-1]["ms"] >= meta["offset_ms"]+run["environment"]["seconds"]*1000-100):
            submits.pop()
        if len(submits)!=len(actions):
            raise ValueError("网页提交次数与业务步骤不符")
        for item, event in zip(submits,actions):
            op = event["action"]["op"]
            if (not 0 <= event["ms"]+meta["offset_ms"]-item["ms"] <= 100
                    or (op!="invalid" and item["target"]!="op."+op)):
                raise ValueError("网页提交的控件或时间与业务步骤不符")
    prior = 0
    for event, cue in zip(run["events"], meta["cues"]):
        if meta.get("index_lost"):
            if (meta["interactions"] or cue["seq"]!=event["seq"] or cue["actor"]!=event["actor"]
                    or cue["ms"]!=event["ms"]+meta["offset_ms"] or cue["visible_ms"] is not None
                    or cue["frame_ms"] is not None or not prior<=cue["ms"]<=meta["duration_ms"]):
                raise ValueError("补存录像的时间轴与原记录不符")
            prior = cue["ms"]
            continue
        if (cue["seq"] != event["seq"] or cue["actor"] != event["actor"]
                or not prior <= cue["ms"] <= cue["visible_ms"] <= cue["frame_ms"] <= meta["duration_ms"]
                or (event["actor"]=="user" and cue["ms"] != prior)
                or (event["actor"] != "user" and cue["ms"] != event["ms"]+meta["offset_ms"])):
            raise ValueError("录像时间标记损坏")
        prior = cue["visible_ms"]
    prior = 0
    for item in meta["interactions"]:
        if (not prior <= item["ms"] <= meta["duration_ms"]
                or item["kind"] not in ("click","input","change","focus","scroll","submit","toggle")
                or not re.fullmatch(r"[a-z][a-z0-9_.-]{0,55}",item["target"])):
            raise ValueError("网页操作时间标记损坏")
        prior = item["ms"]
    idle = meta.get("idle_gaps",[])
    end_gaps = meta.get("end_gaps",[])
    start_gaps, inputs = meta.get("start_gaps",[]), meta.get("input_gaps",[])
    navigation = meta.get("navigation_gaps",[])
    degraded = meta.get("degraded_gaps",[])
    all_gaps = idle+end_gaps+start_gaps+inputs+navigation+degraded
    for a,b in navigation:
        marks = [m for m in meta["interactions"] if a<m["ms"]<b]
        if (not meta.get("reviewed_navigation") or not 0<=a<b<=meta["duration_ms"] or b-a>5000
                or [m["kind"] for m in marks] != ["focus","click"]
                or not marks[0]["target"].startswith("nav.") or marks[0]["target"] != marks[1]["target"]
                or any(c["visible_ms"] is None or a<c["visible_ms"]<b for c in meta["cues"])):
            raise ValueError("导航延迟区间不得有输入、提交或反馈")
    if (any(not 2500 < b-a <= meta["max_interval_ms"] for a,b in all_gaps)
            or meta["max_interval_ms"] > 2500 and max((b-a for a,b in all_gaps),default=0) != meta["max_interval_ms"]):
        raise ValueError("长间隔缺少披露")
    times = [c["visible_ms"] for c in meta["cues"] if c["visible_ms"] is not None] + [i["ms"] for i in meta["interactions"]]
    for a,b in degraded:
        if not (0<=a<b<=meta["duration_ms"]+50 and any(a<t<b for t in times)):
            raise ValueError("降级录像缺帧区间与实际事件不一致")
    for a,b in idle:
        if not 0 <= a < b <= meta["duration_ms"]+50 or any(a<t<b for t in times):
            raise ValueError("静止时段出现操作或反馈")
    for a,b in start_gaps:
        if (not 0<=a<meta["offset_ms"]<=b<=meta["cues"][0]["frame_ms"]
                or any(i["ms"]<b for i in meta["interactions"])):
            raise ValueError("题面出现前存在操作")
    for a,b in inputs:
        if (not meta.get("reviewed_end") or not 0<=a<b<=meta["duration_ms"] or b-a>4000
                or [i["kind"] for i in meta["interactions"] if a<i["ms"]<b]!=["input"]
                or any(a<c["visible_ms"]<b for c in meta["cues"])):
            raise ValueError("输入延迟时段与索引不匹配")
    for a,b in end_gaps:
        final = meta["cues"][-1]
        if (not meta.get("reviewed_end") or not final["ms"]<=a<final["visible_ms"]<b<=meta["duration_ms"]
                or any(a<i["ms"]<b for i in meta["interactions"])):
            raise ValueError("结束页的采样延迟与时间轴不符")
    return meta


def evidence_state(run):
    media = run.get("recording")
    if not media:
        if not run["started"]:
            return "unstarted"
        return "missing" if run.get("environment",{}).get("video_required") else "events"
    if media.get("partial"):
        return "partial"
    if media.get("degraded_gaps"):
        return "degraded"
    if media.get("index_lost"):
        return "video_without_ui_index"
    if media.get("variable_timing"):
        return "variable_fps"
    if media.get("start_gaps") or media.get("input_gaps") or media.get("end_gaps") or media.get("navigation_gaps"):
        return "capture_delay"
    if media.get("reviewed_end"):
        return "short_end"
    return "recorded"


def evidence_json(db,run):
    identity = dict(db.execute("SELECT actor,driver,model FROM batches WHERE batch=?",
                               (run["batch"],)).fetchone())
    from .storage import case_for
    return (dump({**identity, "task":public(case_for(run)), **run,
                  "evidence":evidence_state(run)})+"\n").encode("utf8")


def media_paths(run):
    base = "media/" + run["run_id"]
    return {"path":base+".mp4","poster":base+".jpg","trace":base+".json"}


def export_recording(db, run, root):
    video, poster = db.execute("SELECT video,poster FROM recordings WHERE run_id=?",
                               (run["run_id"],)).fetchone()
    meta = check_media(run, video, poster)
    meta.update(media_paths(run))
    if (root/"media").is_symlink():
        raise ValueError("媒体目录不可为符号链接")
    (root / "media").mkdir(exist_ok=True)
    for key, content in (("path",video),("poster",poster),("trace",evidence_json(db,run))):
        destination = root / meta[key]
        if destination.is_symlink():
            raise ValueError("拒绝覆盖媒体符号链接")
        destination.write_bytes(content)


def verify_media(db, report=None):
    """Independently decode every archived MP4 and optionally verify distributed files."""
    count = 0
    manifest = {}
    missing = [row["run_id"] for row in db.execute("""
        SELECT runs.run_id, environment FROM runs JOIN batches USING(batch)
        LEFT JOIN recordings USING(run_id)
        WHERE runs.started IS NOT NULL AND recordings.run_id IS NULL
        """) if json.loads(row["environment"]).get("video_required")]
    if missing:
        raise ValueError(f"缺少 {len(missing)} 段应录录像 · " + "、".join(missing[:5]))
    with TemporaryDirectory() as tmp:
        for row in db.execute("SELECT run_id,video,poster FROM recordings"):
            run = get_run(db,row["run_id"])
            replay(run)
            meta = check_media(run,row["video"],row["poster"])
            path = Path(tmp) / "verify.mp4"
            path.write_bytes(row["video"])
            info = probe(path)
            if (any(meta.get(k) != v for k,v in info.items())
                    or meta.get("variable_timing")!=info.get("variable_timing")):
                raise ValueError("录像时长、帧时间戳或画面尺寸与存档不符")
            ffmpeg("-xerror","-i",str(path),"-f","null","-")
            if report:
                meta.update(media_paths(run))
                manifest[run["run_id"]] = meta
                if (Path(report)/meta["trace"]).read_bytes()!=evidence_json(db,run):
                    raise ValueError("单轮 JSON 与运行库不符")
                for suffix, key in ((".mp4","sha256"),(".jpg","poster_sha256")):
                    file = Path(report)/"media"/(run["run_id"]+suffix)
                    if sha256(file.read_bytes()).hexdigest() != meta[key]:
                        raise ValueError("导出文件与原始录像不符")
            count += 1
    if report:
        from .report import check_export
        check_export(report,manifest,db)
    return count
