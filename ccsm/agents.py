"""Agents - every terminal coding agent ccsm can drive: a spec, and one parser per format.

A turn is one headless process: fixed flags on argv, the prompt on stdin, JSON events on
stdout. Nothing the user types reaches argv. On Windows the npm shims (codex.cmd,
gemini.cmd, opencode.cmd) hand argv to cmd.exe, where a `&` or `|` in a prompt would run.

Every turn being a fresh process is also what makes an account switch apply to the next
message of *every* agent, not only Claude Code.

Add or override agents in <ccsm home>/agents.json, keyed by id, with any Agent field:

  {"aider": {"name": "Aider", "bin": "aider", "chat": ["--yes", "--message", "{prompt}"]}}
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

from . import auth
from .credentials import clean_env
from .profiles import ccsm_home, runtime_dir

MODES = ("supervised", "auto-edit", "full", "plan")
MODE_NAMES = {"supervised": "Supervised", "auto-edit": "Auto-accept edits",
              "full": "Full access", "plan": "Plan"}
MODE_HELP = {
    "supervised": "the agent's own rules; anything needing approval is refused",
    "auto-edit": "file edits go through; shell commands still need approval",
    "full": "no prompts at all - edits and shell commands run",
    "plan": "inspect and propose a plan, change nothing",
}
PLAN_PREFIX = ("Plan only: inspect what you need, then propose a step-by-step plan. "
               "Do not modify any files or run anything that changes state.\n\n")
SESSION_RE = re.compile(r"^[\w.:-]{1,128}$")
MODEL_RE = re.compile(r"^[\w./:@#-]{1,100}$")
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")


@dataclass
class Agent:
    id: str
    name: str
    bin: str
    chat: list | None = None        # argv after bin for one headless turn; None = launch only
    fmt: str = "text"               # which parser reads its stdout
    resume: list = field(default_factory=list)     # appended to continue {session}
    modes: dict = field(default_factory=dict)      # permission mode -> extra argv
    model_args: list = field(default_factory=lambda: ["--model", "{model}"])
    models: list = field(default_factory=list)     # known model names, for the picker
    models_cmd: list | None = None                 # argv after bin that lists models
    auth_files: list = field(default_factory=list)  # the files that ARE the signed-in account
    ident: str = "email"            # how to read who those files belong to
    login: list | None = None       # argv after bin that signs an account in
    home_env: str | None = None     # env var that relocates auth_files, for a scratch sign-in
    accounts_cmd: list | None = None  # the agent manages several accounts itself
    limits: str | None = None       # where its usage windows are recorded
    effort_args: list = field(default_factory=list)   # argv for one effort level, {effort}
    tier_models: dict = field(default_factory=dict)   # decision model tier -> model id

    def exe(self) -> str | None:
        if self.id == "claude" and self.bin == "claude":
            return auth.claude_bin()
        return shutil.which(os.path.expanduser(self.bin))

    def env(self) -> dict | None:
        """Claude Code runs pinned to ccsm's runtime with ambient API keys removed."""
        return clean_env(runtime_dir()) if self.id == "claude" else None

    def auth_paths(self, home=None) -> list[Path]:
        base = home or (os.environ.get(self.home_env) if self.home_env else None)
        if base:
            return [Path(base) / Path(f).name for f in self.auth_files]
        return [Path(f).expanduser() for f in self.auth_files]

    def model_argv(self, model: str | None) -> list[str]:
        if not model or not MODEL_RE.match(model):
            return []
        return [a.replace("{model}", model) for a in self.model_args]

    def effort_argv(self, effort: str | None) -> list[str]:
        if not effort or effort not in EFFORT_LEVELS or not self.effort_args:
            return []
        return [a.replace("{effort}", effort) for a in self.effort_args]

    def resume_args(self, session: str | None) -> list[str]:
        if not session or not SESSION_RE.match(session):
            return []
        return [a.replace("{session}", session) for a in self.resume]


BUILTIN = [
    Agent("claude", "Claude Code", "claude", fmt="claude",
          chat=["-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages"],
          resume=["--resume", "{session}"],
          modes={"auto-edit": ["--permission-mode", "acceptEdits"],
                 "full": ["--dangerously-skip-permissions"],
                 "plan": ["--permission-mode", "plan"]},
          models=["claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5",
                  "claude-haiku-5-5"], limits="claude",
          effort_args=["--effort", "{effort}"],
          tier_models={"fast": "claude-haiku-5-5", "balanced": "claude-sonnet-5-5",
                       "strong": "claude-opus-5-5", "frontier": "claude-fable-5-2"}),
    Agent("codex", "Codex", "codex", fmt="codex",
          chat=["exec", "--json", "--skip-git-repo-check"],
          resume=["resume", "{session}"],
          modes={"supervised": ["--sandbox", "read-only"],
                 "auto-edit": ["--sandbox", "workspace-write"],
                 "full": ["--dangerously-bypass-approvals-and-sandbox"]},
          auth_files=["~/.codex/auth.json"], ident="codex",
          login=["login"], home_env="CODEX_HOME", limits="codex",
          effort_args=["-c", "model_reasoning_effort={effort}"]),
    Agent("opencode", "opencode", "opencode", fmt="opencode",
          chat=["run", "--format", "json"],
          resume=["--session", "{session}"],
          modes={"auto-edit": ["--auto"], "full": ["--auto"], "plan": ["--agent", "plan"]},
          models_cmd=["models"], accounts_cmd=["auth"]),
    Agent("gemini", "Gemini CLI", "gemini", fmt="gemini",
          chat=["-o", "stream-json"],
          resume=["--resume", "{session}"],
          modes={"auto-edit": ["--approval-mode", "auto_edit"],
                 "full": ["--approval-mode", "yolo"], "plan": ["--approval-mode", "plan"]},
          auth_files=["~/.gemini/oauth_creds.json", "~/.gemini/google_accounts.json"],
          ident="gemini", login=[]),
    Agent("grok", "Grok", "grok", fmt="grok",
          chat=["--output-format", "streaming-json", "-p"],
          resume=["-r", "{session}"],
          modes={"auto-edit": ["--permission-mode", "acceptEdits"], "full": ["--always-approve"],
                 "plan": ["--permission-mode", "plan"]},
          models_cmd=["models"], auth_files=["~/.grok/auth.json"], login=["login"]),
    Agent("freebuff", "Freebuff", "freebuff",
          auth_files=["~/.config/manicode/credentials.json"], login=["login"]),
]


def load() -> list[Agent]:
    """Built-in agents, with <ccsm home>/agents.json merged over them."""
    agents = {a.id: a for a in BUILTIN}
    try:
        extra = json.loads((ccsm_home() / "agents.json").read_text("utf-8"))
    except (OSError, ValueError):
        extra = {}
    known = {f.name for f in fields(Agent)} - {"id"}
    for aid, spec in (extra.items() if isinstance(extra, dict) else ()):
        if not isinstance(spec, dict):
            continue
        spec = {k: v for k, v in spec.items() if k in known}
        try:
            agents[aid] = replace(agents[aid], **spec) if aid in agents else \
                Agent(id=aid, **{"name": aid, "bin": aid, **spec})
        except TypeError:
            continue
    return list(agents.values())


# --- identity: who a set of auth files belongs to ----------------------------

def _json(text):
    try:
        value = json.loads(text) if text else None
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def jwt_claims(token) -> dict:
    """The (non-secret) claims of a JWT. Never verifies; only used to label an account."""
    try:
        payload = token.split(".")[1]
        value = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (AttributeError, IndexError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _id_codex(files: dict) -> dict | None:
    data = _json(files.get("auth.json")) or {}
    tokens = data.get("tokens") if isinstance(data.get("tokens"), dict) else {}
    claims = jwt_claims(tokens.get("id_token"))
    openai = claims.get("https://api.openai.com/auth") or {}
    user = openai.get("chatgpt_user_id") or claims.get("sub")
    account = tokens.get("account_id") or openai.get("chatgpt_account_id")
    if user and account:       # the same pair Codex stamps on every session it records
        return {"uid": f"{user}:{account}", "email": claims.get("email"),
                "plan": openai.get("chatgpt_plan_type")}
    return None


def _id_gemini(files: dict) -> dict | None:
    claims = jwt_claims((_json(files.get("oauth_creds.json")) or {}).get("id_token"))
    email = claims.get("email") or (_json(files.get("google_accounts.json")) or {}).get("active")
    uid = claims.get("sub") or email
    return {"uid": uid, "email": email} if uid else None


def _id_email(files: dict) -> dict | None:
    """Generic: the first object anywhere that carries an email, and its id beside it."""
    stack = [_json(text) for text in files.values()]
    while stack:
        node = stack.pop(0)
        if isinstance(node, dict):
            email = node.get("email") or node.get("emailAddress")
            if isinstance(email, str) and email:
                uid = node.get("user_id") or node.get("userId") or node.get("id") or email
                return {"uid": str(uid), "email": email}
            stack.extend(node.values())
    return None


IDENTITY = {"codex": _id_codex, "gemini": _id_gemini, "email": _id_email}


# --- stream parsers: one agent event -> [(kind, value)] ----------------------
# kinds: text (append to the reply), tool, note, error, session, limits, done

def brief(value, n: int = 90) -> str:
    if isinstance(value, dict):
        for key in ("command", "cmd", "file_path", "path", "filePath", "pattern", "query",
                    "url", "description", "prompt"):
            if isinstance(value.get(key), str):
                value = value[key]
                break
        else:
            value = json.dumps(value)
    text = " ".join(str(value if value is not None else "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _secs(ms) -> str:
    return f"{ms / 1000:.1f}s" if isinstance(ms, (int, float)) else ""


def _claude(e: dict) -> list:
    if e.get("parent_tool_use_id"):     # a subagent's own stream
        return []
    t = e.get("type")
    if t == "stream_event":
        ev = e.get("event") or {}
        delta = ev.get("delta") or {}
        if ev.get("type") == "content_block_delta" and delta.get("type") == "text_delta":
            return [("text", delta.get("text", ""))]
        return []
    if t == "assistant":
        blocks = (e.get("message") or {}).get("content") or []
        return [("tool", f"{b.get('name')} {brief(b.get('input'))}".strip())
                for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use"]
    if t == "system" and e.get("subtype") == "init":
        return [("session", e.get("session_id")), ("model", e.get("model"))]
    if t == "rate_limit_event":
        found = ((e.get("rate_limit_info") or {}).get("unifiedWindows") or {})
        windows = {k: {"used_percentage": float(w["utilization"]) * 100,
                       "resets_at": int(w["resetsAt"])}
                   for k, w in found.items()
                   if k in ("five_hour", "seven_day") and isinstance(w, dict)
                   and isinstance(w.get("utilization"), (int, float))
                   and isinstance(w.get("resetsAt"), (int, float))}
        return [("limits", windows)] if windows else []
    if t == "result":
        out = [("error", str(e.get("result") or e.get("subtype")))] if e.get("is_error") else []
        u = e.get("usage") or {}
        context = sum(int(u.get(k) or 0) for k in (
            "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        out += [("usage", context + int(u.get("output_tokens") or 0)), ("context", context)]
        return out + [("done", _secs(e.get("duration_ms")))]
    return []


def _codex(e: dict) -> list:
    t = e.get("type")
    if t == "thread.started":
        return [("session", e.get("thread_id"))]
    if t == "item.completed":
        item = e.get("item") or {}
        kind = item.get("type")
        if kind == "agent_message":
            return [("text", item.get("text", "") + "\n\n")]
        if kind == "command_execution":
            code = item.get("exit_code")
            return [("tool", f"$ {brief(item.get('command'))}"
                     + (f"  (exit {code})" if code not in (0, None) else ""))]
        if kind == "file_change":
            paths = ", ".join(str(c.get("path")) for c in item.get("changes") or []
                              if isinstance(c, dict))
            return [("tool", f"edit {paths}")]
        if kind == "mcp_tool_call":
            return [("tool", f"{item.get('server')}.{item.get('tool')}")]
        if kind == "web_search":
            return [("tool", f"search {brief(item.get('query'))}")]
        if kind == "error":
            return [("note", item.get("message", ""))]
        return []
    if t == "turn.failed":
        return [("error", (e.get("error") or {}).get("message", "turn failed"))]
    if t == "error":
        return [("error", e.get("message", "error"))]
    if t == "turn.completed":
        u = e.get("usage") or {}
        tin, tout = int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)
        return [("usage", tin + tout), ("context", tin), ("done", "")]
    return []


def _opencode(e: dict) -> list:
    t, part = e.get("type"), e.get("part") or {}
    out = [("session", e["sessionID"])] if e.get("sessionID") else []
    if t == "text":
        out.append(("text", part.get("text", "") + "\n\n"))
    elif t == "tool_use":
        state = part.get("state") or {}
        out.append(("tool", f"{part.get('tool')} {brief(state.get('title') or state.get('input'))}"))
    elif t == "step_finish":
        tokens = part.get("tokens") or {}
        tin = int(tokens.get("input") or 0) + int((tokens.get("cache") or {}).get("read") or 0)
        out += [("usage", tin + int(tokens.get("output") or 0)), ("context", tin)]
    elif t == "error":
        err = e.get("error") or {}
        out.append(("error", err.get("message") or (err.get("data") or {}).get("message")
                    or brief(err)))
    return out


def _gemini(e: dict) -> list:
    t = e.get("type")
    if t == "init":
        return [("session", e.get("session_id")), ("model", e.get("model"))]
    if t == "message" and e.get("role") == "assistant":
        return [("text", e.get("content", ""))]
    if t == "tool_use":
        return [("tool", f"{e.get('tool_name')} {brief(e.get('parameters'))}")]
    if t == "error":
        return [("error" if e.get("severity") == "error" else "note", e.get("message", ""))]
    if t == "result":
        failed = e.get("status") == "error"
        total = int((e.get("stats") or {}).get("total_tokens") or 0)
        return ([("error", brief((e.get("error") or {}).get("message") or "failed"))]
                if failed else []) + [("usage", total), ("done", "")]
    return []


def _grok(e: dict) -> list:
    t = e.get("type") or ""
    if t == "text":
        return [("text", e.get("data", ""))]
    if t == "end":
        u = e.get("usage") or {}
        return [("session", e.get("sessionId")), ("usage", int(u.get("total_tokens") or 0)),
                ("context", int(u.get("input_tokens") or 0)
                 + int(u.get("cache_read_input_tokens") or 0)), ("done", "")]
    if t == "error":
        return [("error", brief(e.get("message") or e.get("data") or "error"))]
    if "tool" in t and "result" not in t:
        name = e.get("name") or e.get("tool") or e.get("toolName") or t
        return [("tool", f"{name} {brief(e.get('input') or e.get('args') or e.get('arguments'))}")]
    return []


PARSERS = {"claude": _claude, "codex": _codex, "opencode": _opencode,
           "gemini": _gemini, "grok": _grok}


def parse_line(fmt: str, line: str) -> list:
    """One stdout line from an agent, as events. Junk lines become notes, never crashes."""
    if fmt not in PARSERS:
        return [("text", line)]
    stripped = line.strip()
    if not stripped:
        return []
    try:
        event = json.loads(stripped)
    except ValueError:
        return [("note", brief(stripped, 200))]
    out = PARSERS[fmt](event) if isinstance(event, dict) else []
    return [(k, v) for k, v in out if v or k == "done"]


# --- one turn ----------------------------------------------------------------

class Turn:
    """One headless agent process. Iterate it for events; cancel() from any thread."""

    def __init__(self, agent: Agent, prompt: str, session: str | None = None,
                 mode: str = "supervised", cwd=None, model: str | None = None,
                 env: dict | None = None, effort: str | None = None) -> None:
        exe = agent.exe()
        if not exe:
            raise FileNotFoundError(f"{agent.name} is not installed (looked for `{agent.bin}`)")
        if agent.chat is None:
            raise ValueError(f"{agent.name} has no headless mode - open it full screen instead")
        self.agent, self.cancelled = agent, False
        if mode == "plan" and "plan" not in agent.modes:
            prompt = PLAN_PREFIX + prompt      # no native plan mode: ask for one
        argv = [exe, *agent.chat, *agent.modes.get(mode, []), *agent.model_argv(model),
                *agent.effort_argv(effort), *agent.resume_args(session)]
        stdin_text = prompt
        if any("{prompt}" in a for a in argv):
            if os.name == "nt" and exe.lower().endswith((".cmd", ".bat")):
                raise ValueError(f"{agent.name} takes the prompt on argv through cmd.exe, which "
                                 f"would run shell characters in it - give it stdin instead")
            argv, stdin_text = [a.replace("{prompt}", prompt) for a in argv], None
        self.argv = argv
        self.err = tempfile.TemporaryFile()
        group = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt"
                 else {"start_new_session": True})
        self.proc = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err,
            cwd=cwd, env=env or agent.env(), text=True, encoding="utf-8", errors="replace", **group)
        try:
            if stdin_text is not None:
                self.proc.stdin.write(stdin_text)
            self.proc.stdin.close()
        except OSError:
            pass

    def __iter__(self):
        for line in self.proc.stdout:
            yield from parse_line(self.agent.fmt, line)
        code = self.proc.wait()
        if code and not self.cancelled:
            self.err.seek(0)
            tail = self.err.read()[-800:].decode("utf-8", "replace").strip()
            yield ("error", f"{self.agent.name} exited with code {code}"
                   + (f": {tail}" if tail else ""))
        self.err.close()

    def cancel(self) -> None:
        self.cancelled = True
        if self.proc.poll() is not None:
            return
        if os.name == "nt":     # npm shims sit in front of node; take the whole tree
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.proc.pid)],
                           capture_output=True)
        else:
            os.killpg(self.proc.pid, signal.SIGTERM)


# --- usage windows Codex records ---------------------------------------------

def _label(minutes) -> str:
    named = {300: "5h", 10080: "week", 43200: "month"}
    if minutes in named:
        return named[minutes]
    return f"{minutes // 1440}d" if minutes >= 1440 else f"{max(1, minutes // 60)}h"


def codex_limits(home=None, max_files: int = 80) -> dict:
    """{uid: {"windows": [...], "seen": epoch}} from the newest sessions Codex recorded.

    Codex stamps each session with the account that created it and logs the rate-limit
    reading the server sent with every turn, so this is Codex's own number per account.
    """
    base = Path(home or os.environ.get("CODEX_HOME") or "~/.codex").expanduser() / "sessions"
    # ponytail: newest 80 sessions only; an account idle for longer shows no reading.
    try:
        files = sorted(base.glob("*/*/*/*.jsonl"), key=lambda f: f.stat().st_mtime,
                       reverse=True)[:max_files]
    except OSError:
        return {}
    out: dict = {}
    for path in files:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                meta = (json.loads(handle.readline()).get("payload") or {})
                uid = f"{meta.get('creator_user_id')}:{meta.get('creator_account_id')}"
                if uid in out or not meta.get("creator_account_id"):
                    continue
                last = None
                for line in handle:
                    if '"rate_limits"' in line:
                        last = line
            limits = json.loads(last)["payload"]["rate_limits"] if last else None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        windows = []
        for key in ("primary", "secondary"):
            w = (limits or {}).get(key)
            if isinstance(w, dict) and isinstance(w.get("used_percent"), (int, float)):
                windows.append({"label": _label(int(w.get("window_minutes") or 0)),
                                "used": float(w["used_percent"]),
                                "resets_at": w.get("resets_at")})
        if windows:
            out[uid] = {"windows": windows, "seen": path.stat().st_mtime}
    return out


# Claude Code's aliases and the model each one means today; a real reply's init event
# (the "model" event) always wins over this table.
CLAUDE_ALIASES = {"fable": "claude-fable-5-2", "opus": "claude-opus-5-5",
                  "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5"}


def default_model(agent: Agent) -> str | None:
    """The model an agent runs when none is picked, from the agent's own settings."""
    try:
        if agent.id == "claude":
            home = os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude"
            value = json.loads(Path(home).expanduser().joinpath("settings.json")
                               .read_text("utf-8")).get("model")
            return CLAUDE_ALIASES.get(value, value) if isinstance(value, str) else None
        if agent.id == "codex":
            text = Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser() \
                .joinpath("config.toml").read_text("utf-8")
            m = re.search(r'^model\s*=\s*"([^"]+)"', text, re.M)
            return m.group(1) if m else None
        if agent.id == "gemini":
            value = json.loads(Path("~/.gemini/settings.json").expanduser()
                               .read_text("utf-8")).get("model")
            value = value.get("name") if isinstance(value, dict) else value
            return value if isinstance(value, str) else None
    except (OSError, ValueError, AttributeError):
        return None
    return None


def list_models(agent: Agent) -> list[str]:
    """Model names for the picker. Free text is always allowed too."""
    found = list(agent.models)
    if agent.id == "codex":
        try:
            cache = json.loads(Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser()
                               .joinpath("models_cache.json").read_text("utf-8"))
            found += [m["slug"] for m in cache.get("models") or []
                      if isinstance(m, dict) and m.get("slug")
                      and m.get("visibility") not in ("hide", "hidden")]
        except (OSError, ValueError, AttributeError):
            pass
    exe = agent.exe()
    if agent.models_cmd and exe:
        try:
            out = subprocess.run([exe, *agent.models_cmd], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=60,
                                 stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        for line in out.splitlines():
            m = re.match(r"^\s*\*?\s*([\w./:@-]+/[\w./:@-]+|[\w.-]*\d[\w.-]*)(\s|$)", line)
            if m and MODEL_RE.match(m.group(1)):
                found.append(m.group(1))
    return list(dict.fromkeys(found))
