"""Public-demonstration control. No fixture, task ID or grader inputs."""
import hashlib
import json
import re


def ids(events):
    return list(dict.fromkeys(rid for e in events for rid in
                              re.findall(r"\breq_[0-9a-f]{10}\b",json.dumps(e["view"]))))


def key(goal, fields, events):
    signals = []
    for e in events:
        view = e["view"]
        item = {k:view[k] for k in ("message","nonempty","state","retryable","budget_usd",
                                    "model","base_url","status","reason") if k in view}
        if "usd" in view:
            item["has_usd"] = view["usd"] is not None
        signals.append((e["actor"],e["action"]["op"],item))
    return json.dumps([goal,fields,signals],sort_keys=True,ensure_ascii=False)


class Lookup:
    def __init__(self, path):
        data = path.read_bytes()
        self.sha = hashlib.sha256(data).hexdigest()
        self.choices = {}
        for goal, fields, events in json.loads(data):
            for index, e in enumerate(events):
                if e["actor"] == "participant":
                    history = events[:index]
                    self.choices.setdefault(key(goal,fields,history), (ids(history),e["action"]))

    def __call__(self, obs):
        events = obs["events"]
        match = self.choices.get(key(obs["goal"],obs["answer"],events))
        if not match:
            return {"op":"finish"}, (None,None)
        old, action = match
        current = ids(events)
        converted = action.copy()
        for k,v in action.items():
            if v in old:
                i = old.index(v)
                converted[k] = current[i] if i < len(current) else "not_found"
        return converted, (None,None)

