"""Threads - persistent conversations, one task each, grouped by project.

A thread owns its agent, model, permission mode, the agent's own session id (so the next
message resumes it), the folder it works in (the project, or its own git worktree), and
every turn: the prompt, the events the agent streamed, and the git checkpoints taken
before and after it. Stored as one JSON file per thread, written atomically.
"""

from __future__ import annotations

import dataclasses
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .compact import compact, segments
from .credentials import _write_private
from .profiles import ccsm_home

TITLE_LEN = 60


def project_root(path) -> str:
    """The folder a thread belongs to: the git top level when there is one."""
    here = Path(path).resolve()
    for folder in (here, *here.parents):
        if (folder / ".git").exists():
            return str(folder)
    return str(here)


@dataclass
class Turn:
    prompt: str
    agent: str
    model: str | None = None
    mode: str = "supervised"
    events: list = field(default_factory=list)     # [kind, value] in arrival order
    effort: str | None = None
    auto: bool = False                              # model or effort chosen by the decider
    before: str | None = None                       # git checkpoint taken before the turn
    after: str | None = None                        # ... and after it
    started: float = field(default_factory=time.time)
    ended: float | None = None
    status: str = "running"                         # running, done, error, stopped

    def add(self, kind: str, value) -> None:
        """Append an event, folding consecutive text into one entry."""
        if kind == "text" and self.events and self.events[-1][0] == "text":
            self.events[-1][1] += value
        else:
            self.events.append([kind, value])


@dataclass
class Thread:
    id: str
    project: str
    agent: str
    title: str = "New thread"
    model: str | None = None
    mode: str = "supervised"
    session: str | None = None
    workspace: str | None = None     # a worktree; None works in the project itself
    branch: str | None = None
    pinned: bool = False
    archived: bool = False
    handoff: bool = False            # the next message carries the transcript to a new agent
    accounts: dict = field(default_factory=dict)   # agent id -> account it is bound to
    effort: str | None = None        # a level, "auto", or None for the agent's default
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    turns: list = field(default_factory=list)

    @property
    def cwd(self) -> str:
        return self.workspace or self.project

    @property
    def running(self) -> bool:
        return bool(self.turns) and self.turns[-1].status == "running"

    def start(self, prompt: str) -> Turn:
        if not self.turns:
            line = " ".join(prompt.split())
            self.title = line if len(line) <= TITLE_LEN else line[: TITLE_LEN - 1] + "…"
        turn = Turn(prompt, self.agent, self.model, self.mode)
        self.turns.append(turn)
        self.updated = time.time()
        return turn

    def transcript(self, limit: int = 12000, upto: int | None = None) -> str:
        """The conversation (its first `upto` turns) as plain text; past `limit`
        characters, compacted towards it (ccsm.compact) rather than cut."""
        parts = []
        for turn in self.turns[:upto]:
            reply = "".join(v for k, v in turn.events if k == "text").strip()
            parts.append(f"User: {turn.prompt}\n\nAssistant ({turn.agent}): {reply}")
        text = "\n\n---\n\n".join(parts)
        if len(text) <= limit:
            return text
        n = len(parts)
        # ponytail: no hard cap - your messages stay near whole, so a huge thread can
        # still run past `limit`; an LLM-written summary is the upgrade if that bites
        kept = compact([s for s in segments(self) if s.turn < n], ratio=limit / len(text))
        return ("(Compacted to its key words, in order. Each part starts [turn, who]; "
                "tools are the agent's tool calls.)\n\n" + kept.text)

    def context(self) -> int:
        for turn in reversed(self.turns):
            for kind, value in reversed(turn.events):
                if kind == "context":
                    return int(value)
        return 0

    def tokens(self) -> int:
        total = 0
        for turn in self.turns:
            for kind, value in turn.events:
                if kind == "usage" and isinstance(value, (int, float)):
                    total += int(value)
        return total


class ThreadStore:
    def __init__(self, home=None) -> None:
        self.dir = Path(home or ccsm_home()) / "threads"
        self._seen: dict = {}       # path -> (mtime, Thread): reopen only what changed

    def path(self, thread_id: str) -> Path:
        return self.dir / f"{thread_id}.json"

    def new(self, project: str, agent: str, **kw) -> Thread:
        return Thread(id=uuid.uuid4().hex[:12], project=project, agent=agent, **kw)

    def save(self, thread: Thread) -> None:
        _write_private(self.path(thread.id), json.dumps(dataclasses.asdict(thread)))

    def load(self, thread_id: str) -> Thread | None:
        try:
            raw = json.loads(self.path(thread_id).read_text("utf-8"))
            turns = [Turn(**t) for t in raw.pop("turns", [])]
            known = {f.name for f in dataclasses.fields(Thread)}
            thread = Thread(**{k: v for k, v in raw.items() if k in known}, turns=turns)
        except (OSError, ValueError, TypeError):
            return None
        for turn in thread.turns:          # a turn cut off by a crash or a quit
            if turn.status == "running":
                turn.status = "stopped"
        return thread

    def list(self, project: str | None = None, archived: bool = False) -> list[Thread]:
        """Pinned first, then most recently active."""
        out, seen = [], {}
        for path in self.dir.glob("*.json") if self.dir.exists() else ():
            try:
                mtime = path.stat().st_mtime_ns
            except OSError:
                continue
            cached = self._seen.get(path)
            thread = cached[1] if cached and cached[0] == mtime else self.load(path.stem)
            seen[path] = (mtime, thread)
            if thread and thread.archived == archived and \
                    (project is None or os.path.normcase(thread.project) == os.path.normcase(project)):
                out.append(thread)
        self._seen = seen
        return sorted(out, key=lambda t: (not t.pinned, -t.updated))

    def delete(self, thread: Thread) -> None:
        self.path(thread.id).unlink(missing_ok=True)
