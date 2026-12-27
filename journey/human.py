"""One consented, pseudonymous, counterbalanced five-task session per participant."""
from html import escape
import re
from secrets import token_urlsafe
from time import monotonic
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

from .browser import BrowserTrial, QuietHandler, STYLE, render
from .environment import Session
from .storage import block_pending, checkpoint, now, plan, save, case_for, get_run
from .tasks import TASKS
from .world import FAMILIES


def assignment(spec, participant):
    if not re.fullmatch(r"P[0-9]{3,8}",participant) or not int(participant[1:]):
        raise ValueError("使用匿名研究编号，如 P001、P002")
    index = int(participant[1:]) - 1
    condition = (index // 2) % spec["conditions"]
    form = index % 2
    tasks = [TASKS[f + str(1 + (form+i)%2)] for i,f in enumerate(FAMILIES)]
    return tasks, {"study":spec,"study_point":condition*spec["trials"]+1,
                   "interface":"local-html","form":"AB"[form],"consent":"journey-1"}


class Panel:
    def __init__(self,db,spec,participant):
        self.db,self.spec,self.participant = db,spec,participant
        self.tasks,self.metadata = assignment(spec,participant)
        if db.execute("SELECT 1 FROM batches WHERE actor='human' AND model=?",(participant,)).fetchone():
            raise ValueError("该匿名编号已参与，请勿重复安排")
        self.path = "/" + token_urlsafe(24)
        self.batch = self.trial = None
        self.index = 0
        self.done = False

    def start(self):
        if not self.batch:
            self.batch = plan(self.db,self.tasks,1,"browser-human",self.participant,"tools",self.metadata)
            self.rows = self.db.execute("SELECT run_id FROM runs WHERE batch=? ORDER BY rowid",(self.batch,)).fetchall()
        run = get_run(self.db,self.rows[self.index][0])
        task = case_for(run)
        trial = BrowserTrial(self.db,task,"human",self.participant)
        trial.session = Session(task,run["run_id"])
        trial.started, trial.clock = now(),monotonic()
        self.trial = trial
        checkpoint(self.db,trial.session,trial.started,{})

    def end(self, reason):
        if self.batch:
            if self.trial and not self.trial.result:
                self.trial.session.stop = "blocked"
                save(self.db,self.trial.session,self.trial.started,{"diagnostic":"panel_closed"})
            block_pending(self.db,self.batch,reason)
        self.done = True

    def poll(self):
        if self.trial and not self.trial.result:
            self.trial.update()

    def screen(self):
        if self.trial and not self.trial.result:
            html = render(self.trial.session,True,None).replace("</main>",
                '<form method="post"><button class="button" name="panel" value="end">退出全部任务</button></form></main>')
            return html.replace('<form method="post">',f'<form method="post"><input type="hidden" name="round" value="{self.index}">')
        if not self.batch:
            title = "匿名参与 · 五项操作"
            body = ("本次仅操作本机合成账户，无真实扣费。每题限 16 步、5 分钟，可放弃。"
                    "研究会在本机保存匿名编号、操作、时间、合成回执和成绩，不录屏。"
                    "请勿填写姓名、密码或密钥。可随时退出，已提交记录会保留。")
            label = "同意并开始"
        elif self.index == len(self.tasks)-1:
            title,body,label = "参与完成","已保存五轮操作，谢谢参与。","结束"
        else:
            title,body,label = f"已完成 {self.index+1} / {len(self.tasks)}","下一轮将从新的合成账户开始。","开始下一轮"
        return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
            <title>匿名评测</title><style>{STYLE}</style><main class="wrap"><article class="panel pad">
            <h1>{escape(title)}</h1><p>{escape(body)}</p>
            <form method="post"><input type="hidden" name="round" value="{self.index}">
            <button class="button" name="panel" value="next">{label}</button>
            <button class="button" name="panel" value="end">退出</button></form></article></main></html>"""

    def __call__(self,env,start_response):
        headers = [("Cache-Control","no-store"),("Referrer-Policy","no-referrer"),
                   ("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'"),
                   ("Content-Type","text/html; charset=utf-8")]
        if env["PATH_INFO"]!=self.path or env["REQUEST_METHOD"] not in ("GET","POST") or self.done:
            start_response("404 Not Found",headers)
            return [b""]
        self.poll()
        if env["REQUEST_METHOD"]=="POST":
            length=env.get("CONTENT_LENGTH") or "0"
            if not length.isdigit() or len(length)>4 or int(length)>4096:
                start_response("400 Bad Request",headers)
                return [b""]
            params=parse_qs(env["wsgi.input"].read(int(length)).decode("utf8","replace"),keep_blank_values=True)
            fields={k:v[-1] for k,v in params.items()}
            cmd=fields.pop("panel",None)
            if fields.pop("round",None)==str(self.index):
                if cmd=="end":
                    self.end("参与者退出")
                elif cmd=="next" and (not self.trial or self.trial.result):
                    if self.trial:
                        self.index+=1
                    if self.index==len(self.tasks):
                        self.done=True
                    else:
                        self.start()
                elif self.trial and not self.trial.result:
                    self.trial.update(fields)
            if self.done:
                start_response("200 OK",headers)
                return ["<!doctype html><meta charset=utf-8><p>已结束，可关闭此页。</p>".encode()]
            start_response("303 See Other",headers+[("Location",self.path)])
            return [b""]
        start_response("200 OK",headers)
        return [self.screen().encode()]


def serve_panel(db,spec,participant,port):
    app=Panel(db,spec,participant)
    with make_server("127.0.0.1",port,app,handler_class=QuietHandler) as server:
        print(f"http://127.0.0.1:{server.server_port}{app.path}",flush=True)
        server.timeout=1
        try:
            while not app.done:
                server.handle_request()
                app.poll()
        finally:
            if not app.done:
                app.end("网页服务中断")

