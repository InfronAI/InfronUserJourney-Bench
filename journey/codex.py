"""Invoke the installed Codex CLI on one public decision at a time."""

import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .agents import decode, messages

ASTRA = "gpt-6.3-astra"
EFFORTS = ("low", "medium", "high", "xhigh")
SANDBOXES = ("read-only", "workspace-write")


class CodexUnavailable(Exception):
    """Only fixed diagnostic codes may cross into the research database."""


def failure_code(text):
    text = text.lower()
    for fragment, code in (
        ("failed to initialize", "init_failed"),
        ("operation not permitted", "permission_denied"),
        ("read-only database", "state_read_only"),
        ("unexpected argument", "cli_incompatible"),
        ("unknown feature", "cli_incompatible"),
        ("unauthorized", "auth_required"),
        ("not logged in", "auth_required"),
        ("usage limit", "usage_limit"),
        ("stream disconnected", "connection_failed"),
        ("error sending request", "connection_failed"),
    ):
        if fragment in text:
            return code
    return "provider_error"


def parse_events(stream):
    """Ignore commentary and reasoning, require a completed turn and reject tool use."""
    final, usage = None, None
    for line in stream.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            raise CodexUnavailable("invalid_event_stream") from None
        if not isinstance(event, dict):
            raise CodexUnavailable("invalid_event_stream")
        kind = event.get("type")
        if kind == "turn.failed":
            raise CodexUnavailable(failure_code(line))
        if kind in ("item.started", "item.updated", "item.completed"):
            item = event.get("item")
            if not isinstance(item, dict) or item.get("type") not in ("agent_message", "reasoning"):
                raise CodexUnavailable("unexpected_tool")
            if (kind == "item.completed" and item.get("type") == "agent_message"
                    and item.get("phase") != "commentary"):
                final = item.get("text")
        if kind == "turn.completed":
            if usage is not None:
                raise CodexUnavailable("multiple_turns")
            usage = event.get("usage") or {}
    if not isinstance(usage, dict) or not isinstance(final, str):
        raise CodexUnavailable("incomplete_turn")
    # input_tokens already includes cached input.
    return decode(final), (usage.get("input_tokens"), usage.get("output_tokens"))


def version():
    binary = shutil.which("codex")
    if binary:
        try:
            result = subprocess.run([binary, "--version"], capture_output=True,
                                    text=True, timeout=5, check=False)
            match = re.search(r"codex-cli [0-9.]+", result.stdout)
            if match:
                return match[0]
        except (OSError, subprocess.TimeoutExpired):
            pass
    return "unknown"


class CodexModel:
    def __init__(self, model=ASTRA, effort="medium", sandbox="read-only"):
        if (not re.fullmatch(r"[a-zA-Z0-9_.-]{1,96}", model)
                or effort not in EFFORTS or sandbox not in SANDBOXES):
            raise ValueError("无效的 Codex 模型名、推理强度或沙箱模式")
        self.model, self.effort, self.sandbox = model, effort, sandbox

    def __call__(self, observation):
        binary = shutil.which("codex")
        if not binary:
            raise CodexUnavailable("cli_missing")
        prompt = "\n\n".join(part["content"] for part in messages(observation))
        with TemporaryDirectory(prefix="journey-codex-") as folder:
            work = Path(folder) / "empty"
            work.mkdir()
            command = [binary, "exec", "--model", self.model, "--ephemeral",
                       "--sandbox", self.sandbox, "--skip-git-repo-check", "--ignore-user-config",
                       "-c", f'model_reasoning_effort="{self.effort}"', "-c", 'web_search="disabled"',
                       "-c", 'history.persistence="none"',
                       "-c", "sqlite_home=" + json.dumps(str(Path(folder) / "state")),
                       "-c", "log_dir=" + json.dumps(str(Path(folder) / "logs"))]
            for feature in ("shell_tool", "shell_snapshot", "multi_agent", "apps", "plugins",
                            "hooks", "browser_use", "in_app_browser", "memories"):
                command.extend(["--disable", feature])
            command.extend(["--json", "-"])
            try:
                result = subprocess.run(command, cwd=work, input=prompt, text=True,
                                        encoding="utf-8", errors="replace", capture_output=True,
                                        timeout=max(0.01, observation["seconds_left"]), check=False)
            except subprocess.TimeoutExpired:
                raise CodexUnavailable("process_timeout") from None
            except OSError:
                raise CodexUnavailable("process_unavailable") from None
            if result.returncode:
                raise CodexUnavailable(failure_code(result.stderr + result.stdout))
            return parse_events(result.stdout)
