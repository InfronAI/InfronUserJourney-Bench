"""One observation in, one action out. No model conversation is shared across tasks."""

import json
import select
import sys
from time import monotonic
from urllib.error import URLError

from .agents import ChatUnavailable, decode, reference
from .codex import CodexUnavailable
from .environment import Session
from .storage import block_pending, checkpoint, dump, now, plan, save
from .world import bind
from .tasks import TASKS, TIME_LIMIT


def interactive(observation):
    print(dump(observation), flush=True)
    if sys.stdin.isatty() and sys.platform != "win32":
        ready, _, _ = select.select([sys.stdin], [], [], observation["seconds_left"])
        if not ready:
            return {}, (None, None)
    line = sys.stdin.readline()
    if not line:
        raise EOFError
    return decode(line), (None, None)


def session_action(observation):
    """JSONL for a running Codex participant. No task ID or interim grade is returned."""
    events = observation["events"]
    if len(events) > 1:
        last = -2 if events[-1]["actor"] == "user" else -1
        observation = {"events": events[last:], "steps_left": observation["steps_left"],
                       "seconds_left": observation["seconds_left"]}
    return interactive(observation)


def execute(session, driver, agent=None, persist=None):
    started = monotonic()
    script = reference(session.task, session.surface) if driver == "reference" else None
    model_driven = driver in ("local", "menu", "chat", "codex")
    usage = {"prompt_tokens": 0, "completion_tokens": 0} if model_driven else {}
    feedback = None
    while not session.stop:
        if persist:
            persist(usage)
        try:
            if script is not None:
                action = script.send(feedback)
            else:
                action, tokens = agent(session.observe())
                for key, value in zip(usage, tokens):
                    usage[key] = usage[key] + value if type(value) is int and usage[key] is not None else None
        except EOFError:
            session.stop = "eof"
        except (CodexUnavailable, ChatUnavailable) as exc:
            session.stop = "blocked"
            usage["diagnostic"] = str(exc)
            if not session.steps:
                usage["prompt_tokens"] = usage["completion_tokens"] = None
        except (URLError, TimeoutError, ConnectionError, OSError, json.JSONDecodeError):
            session.stop = "blocked"
        except (KeyError, IndexError, TypeError, StopIteration, RuntimeError, ValueError):
            session.stop = "invalid"
        elapsed = int((monotonic() - started) * 1000)
        if session.stop:
            session.ms = elapsed
            break
        if driver == "human" and action == {"op": "abandon"} and elapsed <= TIME_LIMIT * 1000:
            session.stop = "abandoned"
            session.ms = elapsed
            break
        session.step(action, elapsed)
        feedback = session.events[-1]["view"]
        if (model_driven or driver == "codex-session") and not session.stop and session.steps >= 3:
            last = [(e["action"], e["view"]) for e in session.events[-3:]]
            # A pending ledger read is a legitimate wait. The ordinary step and
            # elapsed-time budgets still apply, including to an endless poll.
            polling = action.get("op") == "logs" and feedback.get("state") == "pending"
            if not polling and last[0] == last[1] == last[2]:
                session.stop = "stalled"
    return usage


def run_batch(db, tasks, driver, name, surface="tools", repeats=1, agent=None, metadata=None):
    batch = plan(db, tasks, repeats, driver, name, surface, metadata)
    try:
        run_pending(db, batch, agent)
    except KeyboardInterrupt:
        block_pending(db, batch, "运行中断，剩余场次未完成")
        raise
    return batch


def run_pending(db, batch, agent):
    settings = db.execute("SELECT * FROM batches WHERE batch=?", (batch,)).fetchone()
    driver, name, surface = settings["driver"], settings["model"], settings["surface"]
    print(f"批次 {batch} · {name} · {surface}", file=sys.stderr, flush=True)
    rows = db.execute("SELECT * FROM runs WHERE batch=? AND status='PLANNED' ORDER BY rowid",
                      (batch,)).fetchall()
    for row in rows:
        study = json.loads(settings["environment"]).get("study")
        task = bind(row["task_id"], study, row["attempt"])
        session = Session(task, row["run_id"], surface)
        started = now()
        latest = {}
        def persist(usage):
            latest.update(usage)
            checkpoint(db,session,started,usage)
        try:
            usage = execute(session, driver, agent, persist)
            result = save(db, session, started, usage)
        except BaseException:
            if db.execute("SELECT status FROM runs WHERE run_id=?", (session.seed,)).fetchone()[0] in ("PLANNED","RUNNING"):
                session.stop = session.stop or "blocked"
                save(db,session,started,{**latest,"diagnostic":"driver_interrupted"})
            raise
        if driver == "codex-session":
            print(dump({"end": session.stop, "steps": session.steps}), flush=True)
            if session.stop == "eof":
                block_pending(db, batch, "交互输入已关闭")
                break
        else:
            print(f"{row['task_id']} #{row['attempt']} {session.seed} "
                  f"{result['status']} · {session.steps} 步 · {session.ms / 1000:.2f}s",
                  file=sys.stderr, flush=True)
        if driver in ("codex", "chat") and session.stop == "blocked" and not session.steps:
            code = usage.get("diagnostic", "unavailable")
            if driver == "codex" or code in ("http_401", "http_403", "http_404"):
                label = "Codex" if driver == "codex" else "对话接口"
                print(f"{label} 不可用 · {code}", file=sys.stderr, flush=True)
                if row != rows[-1]:
                    block_pending(db, batch, f"{label} 不可用 · {code}")
                break
        if driver in ("stdio", "human"):
            print(dump({"run_id": session.seed, **result}), flush=True)
