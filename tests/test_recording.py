"""Recording protocol and export integrity tests. Media fixtures live only in temp dirs."""

from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import csv
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from journey.computer import answer, finish_invocation, invocation, resume_batch
from journey.computer_ui import setup
from journey.environment import Session
from journey.recording import (build_manifest, check_media, evidence_state, frame_list, media_paths,
                               probe, store_capture, verify_media)
from journey.report import check_export, export
from journey.storage import block_pending, connect, dump, get_run, plan, replay, save
from journey.tasks import TASKS, TIME_LIMIT, select


START = 1780100000000
PRESENTED = START + 50
PREVIEW = {"step":0, "submitted":START+550,
           "fields":{"op":"preview","model":"z-ai/glm-5.2","tier":"Standard","route":"A>B"}}
FINISH = {"step":1, "submitted":START+1350,
          "fields":{"op":"finish","decision":"cancel","request_id":"null"}}
MOMENTS = [0,180,100,525,680,650,1200,1350,1510,1760,2150]


def temporary_capture(run_id):
    return {
        "run_id":run_id, "start":START, "presented":PRESENTED, "end":START+2150, "closed":True,
        "feedback":[{"seq":1,"submitted":START+550,"visible":START+605},
                    {"seq":3,"submitted":START+1350,"visible":START+1410}],
        "interactions":[{"kind":"click","target":"op.preview","at":START+548,"x":40,"y":30},
                        {"kind":"submit","target":"op.preview","at":START+550},
                        {"kind":"submit","target":"op.finish","at":START+1350}],
        "anchors":[{"kind":"present","at":START+180,"index":1},
                   {"kind":"feedback","at":START+680,"index":4},
                   {"kind":"end","at":START+1510,"index":8}]
    }


def jpeg(width):
    """Use a blank test pattern for the *temporary codec test* and no benchmark footage."""
    return subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
                           f"color=c=blue:size={width}x100","-frames:v","1","-f","image2pipe",
                           "-c:v","mjpeg","pipe:1"],check=True,capture_output=True,timeout=30).stdout


def codec_available():
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return False
    return "libx264 " in subprocess.run(["ffmpeg","-v","error","-encoders"],
        capture_output=True,text=True,timeout=20).stdout


class RecordingTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = connect(self.root/"test.sqlite")
        self.addCleanup(self.db.close)
        self.batch = plan(self.db,select("H1,H2"),1,"browser-agent","test","tools",
                          {"video_required":True, "context":"exposed"})
        self.rid,self.other = [r[0] for r in self.db.execute("SELECT run_id FROM runs ORDER BY rowid")]
        self.s = Session(TASKS["H1"],self.rid)
        self.folder = self.root/self.rid
        self.folder.mkdir()
        self.capture = temporary_capture(self.rid)
        self.started = datetime.fromtimestamp(PRESENTED/1000,timezone.utc).isoformat(timespec="milliseconds")

    def finish(self):
        first = answer(self.s,PREVIEW,PRESENTED)
        self.assertIn(TASKS["H1"]["update"],first["html"])
        last = answer(self.s,FINISH,PRESENTED)
        self.assertEqual((first["seq"],last["seq"],last["finished"]),(1,3,"finished"))
        self.assertIsNone(self.s.events[-1]["action"]["request_id"])
        save(self.db,self.s,self.started,{})
        return get_run(self.db,self.rid)

    def frames(self, *, real_jpeg=False):
        self.write_dates(MOMENTS)
        images = [jpeg(180),jpeg(178)] if real_jpeg else [b""]
        for i in range(len(MOMENTS)):
            (self.folder/f"{i:06d}.jpg").write_bytes(images[i%len(images)])
        (self.folder/"capture.json").write_text(dump(self.capture))

    def write_dates(self, moments):
        (self.folder/"frames.jsonl").write_text("".join(f"{START+t}\n" for t in moments))

    def test_only_visible_task_and_stale_forms_cannot_act_twice(self):
        screen = setup(self.s,1,2)
        self.assertNotIn(TASKS["H1"]["update"],dump(screen))
        self.assertNotIn("run_id",screen)
        self.assertIn("预览配置",screen["forms"])
        answer(self.s,PREVIEW,PRESENTED)
        for packet in (PREVIEW,{**PREVIEW,"step":True},{**FINISH,"submitted":START+300},
                       {**FINISH,"fields":{"op":"finish","extra":"x"*257}}):
            with self.assertRaises(ValueError):
                answer(self.s,packet,PRESENTED)
        self.assertEqual(self.s.steps,1)
        self.assertFalse(self.s.receipts)

    def test_timeout_stores_no_phantom_step(self):
        result = answer(self.s,None,PRESENTED)
        self.assertEqual(result["finished"],"timeout")
        self.assertEqual(self.s.ms,TIME_LIMIT*1000+1)
        self.assertNotIn("seq",result)
        self.assertEqual(len(self.s.events),1)

    def test_stream_timestamps_and_user_feedback(self):
        run = self.finish()
        self.frames()
        count,gap = frame_list(self.folder,self.capture)
        self.assertEqual((count,gap),(11,520))
        listing = (self.folder/"frames.ffconcat").read_text()
        self.assertLess(listing.index("000002.jpg"),listing.index("000001.jpg"))
        self.assertLess(listing.index("000005.jpg"),listing.index("000004.jpg"))
        info = {"duration_ms":2167,"width":180,"height":100}
        m = build_manifest(run,self.capture,info,count,gap)
        self.assertEqual([c["ms"] for c in m["cues"]],[50,550,605,1350])
        self.assertEqual([c["frame_ms"] for c in m["cues"]],[180,680,680,1510])
        self.assertEqual(m["interactions"][0]["ms"],548)
        for key,value in (("closed",False),("run_id",self.other),("feedback",[])):
            with self.assertRaises(ValueError):
                build_manifest(run,{**self.capture,key:value},info,count,gap)
        with self.assertRaises(ValueError):
            build_manifest(run,self.capture,{"duration_ms":1050},count,gap)
        self.capture["feedback"][0]["submitted"] += 20
        with self.assertRaisesRegex(ValueError,"提交事件"):
            build_manifest(run,self.capture,info,count,gap)

    def test_missing_frames_bad_anchors_and_inflight_gaps_rejected(self):
        self.frames()
        c = deepcopy(self.capture)
        c["anchors"][0]["index"]=-1
        with self.assertRaisesRegex(ValueError,"原始标签页"):
            frame_list(self.folder,c)
        c = deepcopy(self.capture)
        c["anchors"] = c["anchors"][:-1]
        with self.assertRaisesRegex(ValueError,"结束画面"):
            frame_list(self.folder,c)
        self.write_dates([0,200,3400,4000])
        with self.assertRaisesRegex(ValueError,"交互时缺帧"):
            frame_list(self.folder,{**self.capture,"end":START+4000})
        self.write_dates(MOMENTS)
        (self.folder/"000001.jpg").unlink()
        with self.assertRaisesRegex(ValueError,"缺少浏览器画面"):
            frame_list(self.folder,self.capture)

    def test_gaps_are_strict_with_distinct_opt_in_categories(self):
        self.frames()
        c=deepcopy(self.capture)
        self.write_dates([t if t<1200 else t+3000 for t in MOMENTS])
        c["end"]+=3000
        c["anchors"][-1]["at"]+=3000
        for key in ("submitted","visible"):
            c["feedback"][-1][key]+=3000
        c["interactions"][-1]["at"]+=3000
        c["interactions"][2:2]=[{"kind":kind,"at":START+1000,"target":"nav.logs"} for kind in ("focus","click")]
        with self.assertRaisesRegex(ValueError,"缺帧"):
            frame_list(self.folder,c)
        c["reviewed_navigation"]=True
        frame_list(self.folder,c)
        self.assertEqual(c["navigation_gaps"],[[680,4200]])
        c["interactions"][3]["kind"]="input"
        with self.assertRaisesRegex(ValueError,"缺帧"):
            frame_list(self.folder,c)
        c.update(reviewed_navigation=False,archive_gaps=True)
        frame_list(self.folder,c)
        self.assertEqual(c["degraded_gaps"],[[680,4200]])
        self.assertEqual(evidence_state({"recording":c}),"degraded")

    def test_required_video_cannot_be_hidden_and_old_sessions_remain_events(self):
        run = self.finish()
        self.assertEqual(evidence_state(run),"missing")
        self.assertEqual(evidence_state(get_run(self.db,self.other)),"unstarted")
        with self.assertRaisesRegex(ValueError,"缺少 1 段"):
            verify_media(self.db)
        with self.assertRaisesRegex(ValueError,"阻塞"):
            store_capture(self.db,self.folder,self.rid,partial=True)
        old = plan(self.db,select("H1"),1,"codex-session","legacy","tools")
        rid = self.db.execute("SELECT run_id FROM runs WHERE batch=?",(old,)).fetchone()[0]
        s = Session(TASKS["H1"],rid)
        answer(s,PREVIEW,PRESENTED)
        answer(s,FINISH,PRESENTED)
        save(self.db,s,self.started,{})
        self.assertEqual(evidence_state(get_run(self.db,rid)),"events")
        with self.assertRaisesRegex(ValueError,"尚未存档"):
            store_capture(self.db,self.folder,rid)
        dest = export(self.db,self.root/"report",portable=True).parent
        self.assertFalse((dest/"media").exists())
        check_export(dest,{},self.db)
        self.assertNotIn(b'id="asset-media/',(dest/"InfronReplay.html").read_bytes())

    def test_resume_does_not_overwrite_a_started_interruption(self):
        answer(self.s,PREVIEW,PRESENTED)
        self.s.stop="blocked"
        save(self.db,self.s,self.started,{"diagnostic":"capture_interrupted"})
        block_pending(self.db,self.batch,"interrupted")
        before = get_run(self.db,self.rid)
        for model,context in [("test","fresh"),("other","exposed")]:
            with self.assertRaises(ValueError):
                resume_batch(self.db,self.batch,model,context)
        resume_batch(self.db,self.batch,"test","exposed")
        after = get_run(self.db,self.rid)
        for key in ("run_id","started","status","stop","events","result"):
            self.assertEqual(before[key],after[key])
        self.assertEqual(replay(after)["status"],"BLOCKED")
        self.assertEqual(get_run(self.db,self.other)["status"],"PLANNED")
        self.assertEqual(after["environment"]["resumptions"][0]["unstarted"],1)
        with self.assertRaises(ValueError):
            resume_batch(self.db,self.batch,"test","exposed")

    def test_recorder_has_no_action_policy_or_inline_finish(self):
        command,space = invocation(self.folder,None,"p1",True)
        self.assertIn("createTaskSpace",command[-1])
        self.assertNotIn("task.finish",command[-1])
        self.assertIn("task.finish",finish_invocation(space)[-1])
        attach,_ = invocation(self.folder,"existing","p2")
        self.assertIn("useTaskSpace",attach[-1])
        self.assertNotIn("createTaskSpace",attach[-1])
        self.assertNotIn("task.finish",attach[-1])

    @unittest.skipUnless(codec_available(),"requires FFmpeg with libx264 and ffprobe")
    def test_encode_verify_reload_and_reject_edited_evidence(self):
        original = self.finish()
        self.frames(real_jpeg=True)
        meta = store_capture(self.db,self.folder,self.rid)
        with self.assertRaisesRegex(ValueError,"尚未存档"):
            store_capture(self.db,self.folder,self.rid)
        run = get_run(self.db,self.rid)
        self.assertEqual(evidence_state(run),"recorded")
        self.assertEqual(replay(run),original["result"])
        self.assertEqual((meta["width"],meta["height"]),(180,100))
        self.assertLess(abs(meta["duration_ms"]-2150),45)
        self.assertFalse(meta.get("variable_timing"))
        self.assertEqual(meta["source_frames"],len(MOMENTS))
        self.assertEqual(probe(self.folder/"capture.mp4")["duration_ms"],meta["duration_ms"])
        video,poster = self.db.execute("SELECT video,poster FROM recordings").fetchone()
        for bad_video,bad_poster in ((video[:-1],poster),(video,poster+b"1")):
            with self.assertRaisesRegex(ValueError,"场次与录像"):
                check_media(run,bad_video,bad_poster)
        for prop in ("start_epoch_ms","duration_ms"):
            forged = {**run,"recording":{**meta,prop:meta[prop]+5000}}
            with self.assertRaises(ValueError):
                check_media(forged,video,poster)
        forged = deepcopy(run)
        forged["events"][1]["ms"] += 200
        with self.assertRaises(ValueError):
            check_media(forged,video,poster)
        edited = deepcopy(meta)
        edited["interactions"][1]["target"]="op.chat"
        # Even recalculating the marker hash must not allow a different business action.
        edited["timeline_sha256"] = sha256(dump([edited["cues"],edited["interactions"]]).encode()).hexdigest()
        with self.assertRaisesRegex(ValueError,"控件或时间"):
            check_media({**run,"recording":edited},video,poster)
        out = self.root/"export"
        shutil.rmtree(self.folder)
        export(self.db,out,portable=True)
        self.assertEqual(verify_media(self.db,out),1)
        paths = media_paths(run)
        self.assertEqual((out/paths["path"]).read_bytes(),video)
        self.assertEqual((out/paths["poster"]).read_bytes(),poster)
        trace = json.loads((out/paths["trace"]).read_text())
        self.assertEqual(trace["events"],original["events"])
        self.assertEqual(trace["recording"]["sha256"],sha256(video).hexdigest())
        with (out/"interactions.csv").open(encoding="utf-8-sig") as source:
            self.assertEqual([r["video_ms"] for r in csv.DictReader(source)],["50","550","605","1350"])
        manifest = {self.rid:{**meta,**paths}}
        portable = out/"InfronReplay.html"
        key = ('id="asset-'+paths["path"]+'">').encode()
        data = portable.read_bytes()
        self.assertIn(key,data)
        self.assertNotIn(key,(out/"index.html").read_bytes())
        portable.write_bytes(data.replace(key,key+b"AAAA",1))
        with self.assertRaisesRegex(ValueError,"内嵌附件"):
            check_export(out,manifest,self.db)
        portable.write_bytes(data)
        with (out/"interactions.csv").open("a") as stream:
            stream.write("extra")
        with self.assertRaisesRegex(ValueError,"表格与运行库"):
            check_export(out,manifest,self.db)

    @unittest.skipUnless(codec_available(),"requires FFmpeg with libx264 and ffprobe")
    def test_partial_retains_interruption_and_no_submission_is_invented(self):
        answer(self.s,PREVIEW,PRESENTED)
        self.s.stop = "blocked"
        save(self.db,self.s,self.started,{})
        self.frames(real_jpeg=True)
        (self.folder/"capture.json").unlink()
        c = self.capture
        c["closed"]=False
        c["feedback"].pop()
        c["interactions"].pop()
        c["anchors"].pop()
        (self.folder/"progress.json").write_text(dump(c))
        m = store_capture(self.db,self.folder,self.rid,partial=True)
        row = get_run(self.db,self.rid)
        self.assertTrue(m["partial"])
        self.assertEqual(evidence_state(row),"partial")
        self.assertEqual(row["status"],"BLOCKED")
        self.assertEqual(row["events"][-1]["actor"],"user")
        self.assertEqual(verify_media(self.db),1)

    @unittest.skipUnless(codec_available(),"requires FFmpeg with libx264 and ffprobe")
    def test_raw_recovery_only_uses_surviving_timestamps(self):
        self.finish()
        self.frames(real_jpeg=True)
        (self.folder/"capture.json").unlink()
        launch = {"run_id":self.rid,"start":START,"presented":PRESENTED}
        (self.folder/"started.json").write_text(dump({**launch,"presented":PRESENTED+55}))
        with self.assertRaisesRegex(ValueError,"启动记录"):
            store_capture(self.db,self.folder,self.rid,reviewed_raw=True)
        (self.folder/"started.json").write_text(dump(launch))
        m = store_capture(self.db,self.folder,self.rid,reviewed_raw=True)
        self.assertEqual(evidence_state(get_run(self.db,self.rid)),"video_without_ui_index")
        self.assertFalse(m["interactions"])
        self.assertTrue(all(c["visible_ms"] is None and c["frame_ms"] is None for c in m["cues"]))
        self.assertEqual([c["ms"] for c in m["cues"]],[50,550,550,1350])
        self.assertEqual(verify_media(self.db),1)

