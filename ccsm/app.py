"""ccsm harness - threads with any terminal coding agent, their accounts, and git.

Left: this project's threads (the ones working right now first) and the accounts of the
selected thread's agent. Right: the thread - each message runs the thread's agent as a
headless turn (agents.py), wrapped in hidden git checkpoints (gitops.py) so every turn
has a diff and can be reverted. Threads persist (threads.py) and several run at once.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from functools import partial

from rich.syntax import Syntax
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult, SuspendNotSupported, SystemCommand
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import Collapsible, Footer, Input, Label, Markdown, OptionList, Static
from textual.widgets.option_list import Option

from . import __version__, agents as ag, auth, gitops
from .accounts import (accounts_for, bound_profile, load_rules, redeem_pick, room,
                       rules_path, save_rules)
from .profiles import ccsm_home, mask_email
from .switcher import SwitchError
from .threads import ThreadStore, project_root
from .usage import clock

THEME = Theme(
    name="ccsm", dark=True,
    primary="#d7875f", secondary="#d7af87", accent="#d7875f", foreground="#d0d0d0",
    background="#1c1b1a", surface="#242220", panel="#2e2b29",
    success="#87af87", warning="#d7af5f", error="#d75f5f",
)
ACCENT, SAND, SAGE, AMBER, RED, MUTED = ("#d7875f", "#d7af87", "#87af87", "#d7af5f",
                                         "#d75f5f", "#8a837d")

HELP = """\
**ccsm** runs each message through the thread's agent, headless, and streams the reply.
Every turn is wrapped in hidden git checkpoints: `ctrl+b` shows what it changed and
`/revert` puts the files back. Threads persist and several can work at once.

| key | | slash command | |
|---|---|---|---|
| `ctrl+n` | new thread | `/agent` `/model` `/mode` | this thread's agent, model, permissions |
| `ctrl+g` | agent | `/diff` `/revert` | what the last turn changed, undo it |
| `ctrl+f` | model | `/commit [msg]` `/push` `/pr` | ship it |
| `ctrl+t` | permission mode | `/worktree` | its own branch and folder |
| `ctrl+b` | diff: turn → uncommitted | `/clear` | fresh agent session, same thread |
| `ctrl+r` | redeem a reset | `/limits` `/redeem` | every account's usage windows |
| `ctrl+l` | usage limits | `/switch` `/adopt` `/add` `/remove <name>` | accounts |
| `ctrl+o` | open in the agent's UI | `/rename` `/pin` `/archive` | tidy threads |
| | | `/bind <name>` `/unbind` | run this thread as an account, live one untouched |
| | | `/rule <name>` `/rule off` `/rules` | default account for this project + agent |
| `esc` | stop the reply | `!<command>` | run a shell command here |

Messages sent while a turn runs are **queued** and go when it finishes.
A bound thread runs as its account even while you switch the live one; `rules.json` in
ccsm's folder takes globs (`{"project": "D:/work/*", "agent": "claude", "account": "work"}`).
`↑` `↓` in the composer recall earlier prompts. `ctrl+p` lists every command.
"""


def bar(left: float, width: int = 8) -> Text:
    filled = round(max(0.0, min(100.0, left)) / 100 * width)
    colour = SAGE if left > 50 else AMBER if left > 15 else RED
    return Text("▰" * filled, colour) + Text("▱" * (width - filled), "#4e4a47")


def si(n: int) -> str:
    return f"{n}" if n < 1000 else f"{n / 1000:.1f}k" if n < 1_000_000 else f"{n / 1e6:.1f}M"


def age(ts: float) -> str:
    d = max(0, time.time() - ts)
    return "now" if d < 60 else f"{int(d // 60)}m" if d < 3600 else \
        f"{int(d // 3600)}h" if d < 86400 else f"{int(d // 86400)}d"


def elapsed(ts: float) -> str:
    d = int(max(0, time.time() - ts))
    return f"{d // 60}m{d % 60:02d}s" if d >= 60 else f"{d}s"


# --- small screens -----------------------------------------------------------

class Ask(ModalScreen[str]):
    """One line of input: a name, or a confirmation."""

    BINDINGS = [Binding("escape", "dismiss('')", "cancel")]

    def __init__(self, question: str, value: str = "") -> None:
        super().__init__()
        self.question, self.value = question, value

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal"):
            yield Label(self.question)
            yield Input(value=self.value, id="answer")

    @on(Input.Submitted)
    def answered(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip())


class Pick(ModalScreen[str]):
    """A filterable list. With free_text, Enter on no match returns what was typed."""

    BINDINGS = [Binding("escape", "dismiss('')", "cancel"),
                Binding("down", "move(1)", show=False), Binding("up", "move(-1)", show=False)]

    def __init__(self, title: str, items: list, free_text: bool = False) -> None:
        super().__init__()
        self.title_text, self.items, self.free_text = title, items, free_text

    def compose(self) -> ComposeResult:
        with Vertical(classes="modal pick"):
            yield Label(self.title_text)
            yield Input(placeholder="type to filter" + (" or enter a name" if self.free_text
                                                        else ""))
            yield OptionList()

    def on_mount(self) -> None:
        self.refilter("")

    @on(Input.Changed)
    def changed(self, event: Input.Changed) -> None:
        self.refilter(event.value)

    def refilter(self, text: str) -> None:
        box = self.query_one(OptionList)
        box.clear_options()
        needle = text.lower()
        box.add_options([Option(label, id=key) for key, label in self.items
                         if needle in f"{key} {label}".lower()])
        if box.option_count:
            box.highlighted = 0

    def action_move(self, step: int) -> None:
        box = self.query_one(OptionList)
        if box.option_count:
            box.highlighted = ((box.highlighted or 0) + step) % box.option_count

    @on(Input.Submitted)
    def submitted(self, event: Input.Submitted) -> None:
        box = self.query_one(OptionList)
        if box.option_count and box.highlighted is not None:
            self.dismiss(box.get_option_at_index(box.highlighted).id)
        elif self.free_text and event.value.strip():
            self.dismiss(event.value.strip())

    @on(OptionList.OptionSelected)
    def chosen(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)


class Composer(Input):
    """The message box. Up / down walk back through earlier prompts."""

    BINDINGS = [Binding("up", "recall(1)", show=False), Binding("down", "recall(-1)", show=False)]

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.history: list[str] = []
        self.pos = -1

    def action_recall(self, step: int) -> None:
        if not self.history:
            return
        self.pos = max(-1, min(len(self.history) - 1, self.pos + step))
        self.value = self.history[self.pos] if self.pos >= 0 else ""
        self.cursor_position = len(self.value)


# --- the app -----------------------------------------------------------------

class Harness(App):
    TITLE = "ccsm"
    CSS = """
    #side { width: 44; background: $surface; padding: 1 1 0 1; }
    #brand { color: $primary; text-style: bold; }
    #project { color: $text-muted; }
    .section { color: $text-muted; margin-top: 1; }
    #threads { height: 1fr; background: $surface; border: none; }
    #accounts { height: auto; max-height: 14; background: $surface; border: none; }
    #main { width: 1fr; }
    #topbar { height: 1; padding: 0 2; background: $panel; }
    #body { height: 1fr; }
    #log { width: 1fr; padding: 0 2; }
    #diffpane { width: 50%; display: none; border-left: tall $panel; }
    #diffpane.open { display: block; }
    #difftitle { height: 1; padding: 0 1; background: $panel; }
    #diffscroll { padding: 0 1; }
    .user { color: $secondary; margin-top: 1; text-style: bold; }
    .who { color: $primary; }
    Collapsible { border: none; padding: 0; margin: 0; background: $background; }
    CollapsibleTitle { color: $text-muted; padding: 0; }
    .tool { color: $text-muted; }
    .note { color: $text-muted; text-style: italic; }
    .error { color: $error; }
    .footer { color: $text-muted; text-align: right; }
    #composerbar { height: 1; padding: 0 2; color: $text-muted; }
    #prompt { margin: 0 1; border: tall $primary 60%; }
    #prompt:focus { border: tall $primary; }
    Ask, Pick { align: center middle; }
    .modal { width: 72; height: auto; max-height: 80%; border: thick $primary;
             background: $surface; padding: 1 2; }
    .pick OptionList { height: auto; max-height: 20; border: none; background: $surface; }
    """
    BINDINGS = [
        Binding("ctrl+n", "new_thread", "new"),
        Binding("ctrl+g", "pick_agent", "agent"),
        Binding("ctrl+f", "pick_model", "model"),
        Binding("ctrl+t", "cycle_mode", "mode"),
        Binding("ctrl+b", "cycle_diff", "diff"),
        Binding("ctrl+r", "redeem", "redeem"),
        Binding("ctrl+l", "limits", "limits"),
        Binding("ctrl+o", "open_agent", "open"),
        Binding("escape", "cancel", "stop", show=False),
    ]

    def __init__(self, cwd=None) -> None:
        super().__init__()
        self.agents = ag.load()
        self.installed = {a.id: a.exe() is not None for a in self.agents}
        self.store = ThreadStore()
        self.project = project_root(cwd or os.getcwd())
        self.prefs = self._load_prefs()
        self.running: dict = {}          # thread id -> agents.Turn, or True while starting
        self.queues: dict = {}           # thread id -> [prompt, ...]
        self.live: dict = {}             # thread id -> Thread with a turn in flight
        self._accounts: dict = {}
        self.homes: dict = {}            # thread id -> env of the account home its turn uses
        self.diff_scope = None           # None, "turn", "uncommitted"
        self.diff_text = ""
        self.md = None
        self.group = None
        self.seen_notes: set = set()
        self.thread = self.draft()

    # -- prefs / threads

    def _load_prefs(self) -> dict:
        try:
            value = json.loads((ccsm_home() / "harness.json").read_text("utf-8"))
        except (OSError, ValueError):
            value = {}
        return value if isinstance(value, dict) else {}

    def _save_prefs(self) -> None:
        try:
            ccsm_home().mkdir(parents=True, exist_ok=True)
            (ccsm_home() / "harness.json").write_text(json.dumps(self.prefs), "utf-8")
        except OSError:
            pass

    def default_agent(self) -> str:
        last = self.prefs.get("agent")
        if last and self.installed.get(last):
            return last
        usable = [a for a in self.agents if self.installed[a.id] and a.chat]
        return (usable or self.agents)[0].id

    def draft(self):
        mode = self.prefs.get("mode")
        return self.store.new(self.project, self.default_agent(),
                              mode=mode if mode in ag.MODES else "supervised",
                              branch=gitops.branch(self.project))

    def agent_of(self, thread) -> ag.Agent:
        return next((a for a in self.agents if a.id == thread.agent), self.agents[0])

    @property
    def agent(self) -> ag.Agent:
        return self.agent_of(self.thread)

    def threads(self, cached: bool = False) -> list:
        if not cached or not hasattr(self, "_stored"):
            self._stored = self.store.list(self.project)    # one disk scan per real change
        found = {t.id: t for t in self._stored}
        found.update({tid: t for tid, t in self.live.items() if not t.archived})
        if self.thread.turns and not self.thread.archived:
            found[self.thread.id] = self.thread
        return sorted(found.values(), key=lambda t: (not t.pinned, -t.updated))

    def save(self, thread) -> None:
        if thread.turns:
            self.store.save(thread)

    # -- layout

    def compose(self) -> ComposeResult:
        with Horizontal():
            with Vertical(id="side"):
                yield Static(f"ccsm  [dim]v{__version__}[/]", id="brand")
                yield Static(os.path.basename(self.project) or self.project, id="project")
                yield Label("THREADS", classes="section")
                yield OptionList(id="threads")
                yield Label("ACCOUNTS", classes="section", id="accounts-title")
                yield OptionList(id="accounts")
            with Vertical(id="main"):
                yield Static(id="topbar")
                with Horizontal(id="body"):
                    yield VerticalScroll(id="log")
                    with Vertical(id="diffpane"):
                        yield Static(id="difftitle")
                        with VerticalScroll(id="diffscroll"):
                            yield Static(id="diff")
                yield Static(id="composerbar")
                yield Composer(placeholder="ask anything · /help · ctrl+p for every command",
                               id="prompt")
        yield Footer()

    async def on_mount(self) -> None:
        self.register_theme(THEME)
        self.theme = "ccsm"
        self.log_view = self.query_one("#log", VerticalScroll)
        self.log_view.anchor()
        self.composer = self.query_one("#prompt", Composer)
        await self.show_thread(self.thread)
        self.composer.focus()
        self.set_interval(1.0, self.tick)
        if self.installed.get("claude"):
            self.refresh_limits(quiet=True)

    def tick(self) -> None:
        if self.running:
            self.refresh_threads(cached=True)
            self.refresh_bars()

    # -- sidebar

    def refresh_threads(self, cached: bool = False) -> None:
        box = self.query_one("#threads", OptionList)
        threads = self.threads(cached)
        working = [t for t in threads if t.id in self.running]
        rest = [t for t in threads if t.id not in self.running]
        options = []
        if not self.thread.turns:
            options.append(Option(Text("+ new thread", f"bold {ACCENT}"), id=self.thread.id))
        if working:
            options.append(Option(Text("WORKING", MUTED), disabled=True))
            options += [Option(self._thread_label(t), id=t.id) for t in working]
            if rest:
                options.append(Option(Text("RECENT", MUTED), disabled=True))
        options += [Option(self._thread_label(t), id=t.id) for t in rest]
        box.clear_options()
        box.add_options(options)
        for i in range(box.option_count):
            if box.get_option_at_index(i).id == self.thread.id:
                box.highlighted = i

    def _thread_label(self, t) -> Text:
        current = t.id == self.thread.id
        text = Text("◆ " if t.pinned else "  ", ACCENT)
        title = t.title if len(t.title) <= 26 else t.title[:25] + "…"
        text += Text(f"{title:<27}", f"bold {SAND}" if current else "")
        if t.id in self.running and t.turns:
            text += Text(f"● {elapsed(t.turns[-1].started)}", ACCENT)
            queued = len(self.queues.get(t.id, []))
            if queued:
                text += Text(f" +{queued}", MUTED)
        else:
            last = t.turns[-1].status if t.turns else ""
            text += Text({"error": "✗ ", "stopped": "■ "}.get(last, "  "),
                         RED if last == "error" else MUTED)
            text += Text(age(t.updated), MUTED)
        text += Text(f"\n    {self.agent_of(t).name}" + (f" · {t.branch}" if t.workspace else ""),
                     MUTED)
        return text

    def accounts_of(self, agent):
        if agent.id not in self._accounts:
            self._accounts[agent.id] = accounts_for(agent)
        return self._accounts[agent.id]

    @property
    def accounts(self):
        return self.accounts_of(self.agent)

    def _account_label(self, p, live, windows, bound=None) -> Text:
        active = live is not None and live.id == p.id
        text = Text("● " if active else "  ", ACCENT)
        text += Text(f"{p.name:<12}", "bold" if active else "")
        text += Text(f" {mask_email(p.email)}", MUTED)
        if bound is not None and bound.id == p.id:
            text += Text("  ◆ this thread", SAGE)
        for w in windows:
            reset = w.get("resets_at") and w["resets_at"] <= time.time()
            left = 100.0 if reset else max(0.0, 100.0 - w["used"])
            text += Text(f"\n  {w['label']:<5}") + bar(left)
            text += Text(" ready - it reset", SAGE) if reset else \
                Text(f" {left:3.0f}% left" + (f" ↻ {clock(w['resets_at'])}"
                                             if w.get("resets_at") else ""), MUTED)
        return text

    def refresh_accounts(self) -> None:
        box = self.query_one("#accounts", OptionList)
        box.clear_options()
        a, acc = self.agent, self.accounts
        self.query_one("#accounts-title", Label).update(f"ACCOUNTS · {a.name}")
        if not self.installed[a.id]:
            box.add_option(Option(Text(f"{a.name} is not installed", MUTED), disabled=True))
        elif a.accounts_cmd:
            box.add_option(Option(Text(f"{a.name} keeps its own accounts -\nctrl+p → "
                                       f"'{a.name}: switch account'", MUTED), disabled=True))
        elif acc is None:
            box.add_option(Option(Text("add auth_files for this agent in\nagents.json to "
                                       "manage its accounts", MUTED), disabled=True))
        else:
            live = acc.live_owner()
            bound, _ = bound_profile(acc, self.thread, a.id)
            for p in acc.profiles.profiles:
                box.add_option(Option(self._account_label(p, live, acc.windows(p), bound),
                                      id=p.id))
            if acc.live_present() and live is None:
                box.add_option(Option(Text("⚠ signed in as an account ccsm doesn't\n"
                                           "  hold - /adopt <name> keeps it", AMBER),
                                      disabled=True))
            elif not acc.profiles.profiles:
                box.add_option(Option(Text("/adopt <name> keeps the signed-in account\n"
                                           "/add <name> signs in another", MUTED),
                                      disabled=True))

    def refresh_bars(self) -> None:
        t, a = self.thread, self.agent
        top = Text(t.title, "bold")
        where = f"worktree {t.branch}" if t.workspace else (t.branch or "no git")
        top += Text(f"  ·  {where}", MUTED)
        tokens, ctx = t.tokens(), t.context()
        if tokens:
            top += Text(f"  ·  {si(tokens)} tokens", MUTED)
        if ctx:
            top += Text(f"  ·  context {si(ctx)}", MUTED)
        self.query_one("#topbar", Static).update(top)

        acc = self.accounts
        live = acc.live_owner() if acc and self.installed[a.id] else None
        mode = Text(ag.MODE_NAMES[t.mode], RED if t.mode == "full" else
                    SAGE if t.mode == "plan" else SAND)
        line = Text(a.name, f"bold {ACCENT}") + Text(" ^g", MUTED)
        line += Text(f"  {t.model or 'default model'}", SAND) + Text(" ^f", MUTED)
        line += Text("  ") + mode + Text(" ^t", MUTED)
        bound, why = bound_profile(acc, t, a.id) if self.installed[a.id] else (None, None)
        if bound:
            line += Text(f"  as {bound.name}", SAGE) + Text(f" ({why})", MUTED)
        elif live:
            line += Text(f"  as {live.name}", MUTED)
        if t.id in self.running and t.turns:
            line += Text(f"   ● working {elapsed(t.turns[-1].started)} · esc stops", ACCENT)
            queued = len(self.queues.get(t.id, []))
            if queued:
                line += Text(f" · {queued} queued", AMBER)
        self.query_one("#composerbar", Static).update(line)

    def refresh_side(self) -> None:
        self.refresh_threads()
        self.refresh_accounts()
        self.refresh_bars()

    @on(OptionList.OptionSelected, "#threads")
    async def thread_chosen(self, event: OptionList.OptionSelected) -> None:
        await self.open_thread_id(event.option.id)
        self.composer.focus()

    async def open_thread_id(self, tid: str) -> None:
        if tid == self.thread.id:
            return
        found = self.live.get(tid) or self.store.load(tid)
        if found:
            await self.show_thread(found)

    @on(OptionList.OptionSelected, "#accounts")
    def account_chosen(self, event: OptionList.OptionSelected) -> None:
        acc = self.accounts
        profile = acc.profiles.get(event.option.id) if acc else None
        if profile:
            self.do_switch(profile)

    # -- transcript

    async def show_thread(self, thread) -> None:
        self.thread = thread
        self.md = self.group = None
        await self.log_view.remove_children()
        self.seen_notes = set()
        if not thread.turns:
            await self.log_view.mount(Markdown(
                f"### What should {self.agent.name} work on?\n\n"
                f"`ctrl+g` agent · `ctrl+f` model · `ctrl+t` permissions · `/worktree` its own "
                f"branch · `!cmd` shell · `/help` everything", id="empty"))
        for turn in thread.turns:
            await self.show_turn_head(turn)
            for kind, value in turn.events:
                await self.show(kind, value)
            if turn.status != "running":
                await self.show_turn_foot(turn)
        self.composer.history = [t.prompt for t in reversed(thread.turns)]
        self.composer.pos = -1
        self.refresh_side()
        if self.diff_scope:
            self.load_diff()

    async def show_turn_head(self, turn) -> None:
        self.md = self.group = None
        agent = next((a for a in self.agents if a.id == turn.agent), None)
        head = Text(agent.name if agent else turn.agent, f"bold {ACCENT}")
        if turn.model:
            head += Text(f" · {turn.model}", MUTED)
        head += Text(f" · {ag.MODE_NAMES.get(turn.mode, turn.mode)}", MUTED)
        await self.log_view.mount(Static(Text(f"› {turn.prompt}"), classes="user"),
                                  Static(head, classes="who"))

    async def show_turn_foot(self, turn) -> None:
        self.md = self.group = None
        parts = []
        if turn.ended:
            parts.append(f"{turn.ended - turn.started:.1f}s")
        tokens = sum(int(v) for k, v in turn.events if k == "usage")
        if tokens:
            parts.append(f"{si(tokens)} tokens")
        parts += [str(v) for k, v in turn.events if k == "diffstat"]
        if turn.status in ("stopped", "reverted"):
            parts.append(turn.status)
        if parts:
            await self.log_view.mount(Static(" · ".join(parts), classes="footer"))

    async def show(self, kind: str, value) -> None:
        if kind == "text":
            self.group = None
            if self.md is None:
                self.md = Markdown()
                await self.log_view.mount(self.md)
            await self.md.append(value)
        elif kind == "tool":
            value = self.relative(str(value))
            self.md = None
            if self.group is None:
                self.group = Collapsible(title="", collapsed=True)
                self.group.count = 0
                await self.log_view.mount(self.group)
            self.group.count += 1
            n = self.group.count
            self.group.title = f"⚙ {n} tool call{'s' if n > 1 else ''} · {value}"[:110]
            await self.group.query_one(Collapsible.Contents).mount(
                Static(Text(str(value)), classes="tool"))
        elif kind in ("note", "error"):
            if kind == "note" and value in self.seen_notes:
                return
            self.seen_notes.add(value)
            self.md = self.group = None
            mark = "· " if kind == "note" else "✗ "
            await self.log_view.mount(Static(Text(mark + str(value)), classes=kind))

    def relative(self, text: str) -> str:
        for root in {self.thread.cwd, self.project}:
            for form in {root, root.replace("\\", "/"), os.path.normcase(root)}:
                text = text.replace(form + os.sep, "").replace(form + "/", "")
        return text

    async def say(self, text: str, kind: str = "note") -> None:
        self.md = self.group = None
        widget = Markdown(text) if kind == "md" else Static(Text(text), classes=kind)
        await self.log_view.mount(widget)

    # -- sending

    @on(Input.Submitted, "#prompt")
    async def submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text:
            return
        event.input.value = ""
        self.composer.pos = -1
        if text.startswith("/"):
            await self.slash(text)
        elif text.startswith("!"):
            self.run_shell(text[1:].strip())
        else:
            if not self.composer.history or self.composer.history[0] != text:
                self.composer.history.insert(0, text)
            await self.send(self.thread, text)

    async def send(self, thread, text: str) -> None:
        agent = self.agent_of(thread)
        if thread.id in self.running:
            self.queues.setdefault(thread.id, []).append(text)
            self.notify(f"queued - sent when {agent.name} finishes")
            self.refresh_side()
            return
        if not self.installed[agent.id]:
            self.notify(f"{agent.name} is not installed - ctrl+g picks another agent",
                        severity="error")
            return
        if agent.chat is None:
            self.notify(f"{agent.name} has no headless mode - ctrl+o opens it", severity="warning")
            return
        prompt = text
        last = thread.turns[-1] if thread.turns else None
        if last is not None and last.status == "reverted":
            prompt = ("(Note: the user reverted the files to how they were before your "
                      "previous turn.)\n\n" + prompt)
        if thread.handoff and thread.turns:
            prompt = ("You are taking over a conversation another coding agent started. "
                      "Transcript so far:\n\n" + thread.transcript() + "\n\n---\n\n" + prompt)
        thread.handoff = False
        if thread is self.thread:
            for empty in self.query("#empty"):
                await empty.remove()
        turn = thread.start(text)
        self.prefs.update(agent=thread.agent, mode=thread.mode)
        self._save_prefs()
        self.live[thread.id] = thread
        self.running[thread.id] = True
        self.save(thread)
        if thread is self.thread:
            await self.show_turn_head(turn)
        self.refresh_side()
        self.run_turn(thread, turn, agent, prompt)

    @work(thread=True)
    def run_turn(self, thread, turn, agent, prompt) -> None:
        n = len(thread.turns)
        try:
            turn.before = gitops.checkpoint(thread.cwd, f"{thread.id}/{n}-before")
        except gitops.GitError:
            turn.before = None
        acc = self.accounts_of(agent) if agent.auth_files or agent.id == "claude" else None
        profile, _ = bound_profile(acc, thread, agent.id)
        env = None
        try:
            env = acc.use(profile) if profile else None     # never the wrong account
            self.homes[thread.id] = env
            proc = ag.Turn(agent, prompt, thread.session, thread.mode, thread.cwd, thread.model,
                           env=env)
        except (SwitchError, OSError, ValueError) as exc:
            why = f"can't run as {profile.name}: {exc}" if profile else str(exc)
            self.call_from_thread(self.agent_event, thread, turn, "error", why)
        else:
            self.running[thread.id] = proc
            for kind, value in proc:
                self.call_from_thread(self.agent_event, thread, turn, kind, value)
            if proc.cancelled:
                turn.status = "stopped"
        if profile:
            try:
                acc.settle(profile, env)
            except (SwitchError, OSError, ValueError):
                pass            # the stored sign-in stays as it was; the next turn re-seeds
        try:
            turn.after = gitops.checkpoint(thread.cwd, f"{thread.id}/{n}-after")
            if turn.before and turn.after:
                files, added, removed = gitops.stat(gitops.diff(thread.cwd, turn.before,
                                                                turn.after))
                if files:
                    turn.add("diffstat", f"{files} file{'s' if files > 1 else ''} "
                                         f"+{added} −{removed}")
        except gitops.GitError:
            pass
        self.call_from_thread(self.turn_over, thread, turn)

    async def agent_event(self, thread, turn, kind: str, value) -> None:
        if kind == "session":
            thread.session = value
            return
        if kind == "limits":
            acc = self.accounts_of(self.agent_of(thread))
            if hasattr(acc, "record"):
                acc.record(value, (self.homes.get(thread.id) or {}).get("CLAUDE_CONFIG_DIR"))
            return
        if kind == "done":
            return
        if kind == "error":
            turn.status = "error"
        turn.add(kind, value)
        if thread is self.thread and kind not in ("usage", "context", "diffstat"):
            await self.show(kind, value)

    async def turn_over(self, thread, turn) -> None:
        if turn.status == "running":
            turn.status = "done"
        turn.ended = time.time()
        thread.updated = turn.ended
        self.running.pop(thread.id, None)
        self.save(thread)
        if thread is self.thread:
            await self.show_turn_foot(turn)
            if self.diff_scope:
                self.load_diff()
        else:
            self.notify(f"{thread.title} - {turn.status}", title=self.agent_of(thread).name)
            self.bell()
        queued = self.queues.get(thread.id)
        if queued:
            await self.send(thread, queued.pop(0))
        else:
            self.live.pop(thread.id, None)
        self.refresh_side()

    def action_cancel(self) -> None:
        proc = self.running.get(self.thread.id)
        if isinstance(proc, ag.Turn):
            self.queues.pop(self.thread.id, None)
            proc.cancel()

    # -- shell

    @work(thread=True)
    def run_shell(self, command: str) -> None:
        if not command:
            return
        try:
            proc = subprocess.run(command, shell=True, cwd=self.thread.cwd, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=300,
                                  stdin=subprocess.DEVNULL)
            out, code = (proc.stdout + proc.stderr).rstrip(), proc.returncode
        except (OSError, subprocess.SubprocessError) as exc:
            out, code = str(exc), -1
        if len(out) > 20000:
            out = "…" + out[-20000:]
        fence = "~~~~" if "```" in out else "```"
        body = f"`$ {command}`" + (f" → exit {code}" if code else "") + \
            (f"\n{fence}\n{out}\n{fence}" if out else "")
        self.call_from_thread(self.say, body, "md")

    # -- slash commands

    async def slash(self, text: str) -> None:
        cmd, _, arg = text[1:].partition(" ")
        arg = arg.strip()
        acc = self.accounts
        profile = acc.profiles.get(arg) if acc and arg else None
        simple = {
            "help": lambda: self.say(HELP, "md"), "new": self.action_new_thread,
            "redeem": self.action_redeem, "open": self.action_open_agent,
            "limits": self.action_limits, "usage-limits": self.action_limits,
            "diff": self.action_cycle_diff, "revert": self.ask_revert,
            "worktree": self.make_worktree, "push": partial(self.git_job, "push"),
            "pr": partial(self.git_job, "pr"), "clear": self.clear_session,
            "pin": self.toggle_pin, "archive": self.archive,
        }
        if cmd in simple:
            result = simple[cmd]()
            if hasattr(result, "__await__"):
                await result
        elif cmd == "agent":
            self.set_agent(arg) if arg else self.action_pick_agent()
        elif cmd == "model":
            self.set_model(arg) if arg else self.action_pick_model()
        elif cmd == "mode":
            mode = next((m for m in ag.MODES if arg and m.startswith(arg.lower())), None)
            if mode:
                self.set_mode(mode)
            else:
                self.notify(f"modes: {', '.join(ag.MODES)}", severity="warning")
        elif cmd == "commit":
            self.git_job("commit", arg or self.thread.title)
        elif cmd == "rename" and arg:
            self.thread.title = arg
            self.save(self.thread)
            self.refresh_side()
        elif cmd == "bind" and profile:
            self.bind(profile.id)
        elif cmd == "bind" and not arg and acc:
            self.push_screen(Pick(f"Run this thread as ({self.agent.name})",
                                  [(p.id, f"{p.name} · {mask_email(p.email)}")
                                   for p in acc.profiles.profiles]
                                  + [("-live-", "the live account (unbind)")]),
                             lambda choice: choice and self.bind(None if choice == "-live-"
                                                                 else choice))
        elif cmd == "unbind":
            self.bind(None)
        elif cmd == "rule" and arg.lower() == "off":
            self.set_rule(None)
        elif cmd == "rule" and profile:
            self.set_rule(profile)
        elif cmd == "rules":
            await self.say(self.rules_table(), "md")
        elif cmd == "switch" and profile:
            self.do_switch(profile)
        elif cmd == "remove" and profile:
            self.ask_remove(profile)
        elif cmd == "adopt" and arg and acc:
            self.do_adopt(arg)
        elif cmd == "add" and arg and acc:
            self.add_account(arg)
        elif cmd in ("switch", "remove", "adopt", "add", "rename", "bind", "rule"):
            names = ", ".join(p.name for p in acc.profiles.profiles) if acc else ""
            self.notify(f"/{cmd} needs a name" + (f" - accounts: {names}" if names else ""),
                        severity="warning")
        else:
            self.notify(f"unknown command /{cmd} - /help lists them", severity="warning")

    # -- which account a thread runs as

    def bind(self, profile_id, message: str | None = None) -> None:
        t, acc = self.thread, self.accounts
        if acc is None:
            self.notify(f"ccsm holds no accounts for {self.agent.name}", severity="warning")
            return
        if profile_id:
            t.accounts[t.agent] = profile_id
        else:
            t.accounts.pop(t.agent, None)
        self.save(t)
        p, why = bound_profile(acc, t, t.agent)
        self.notify(message or (f"this thread runs {self.agent.name} as {p.name}" +
                                (" (project rule)" if why == "rule" else "")
                                if p else f"this thread runs as the live {self.agent.name} "
                                          f"account"))
        self.refresh_side()

    def set_rule(self, profile) -> None:
        a, here = self.agent, self.thread.project
        rules = [r for r in load_rules()
                 if not (r.get("agent") == a.id and r.get("project") == here)]
        if profile:
            rules.insert(0, {"project": here, "agent": a.id, "account": profile.id})
        save_rules(rules)
        self.notify(f"{a.name} in this project now runs as {profile.name} unless a thread is "
                    f"bound" if profile else f"removed this project's {a.name} rule")
        self.refresh_side()

    def rules_table(self) -> str:
        rules = load_rules()
        rows = ["| # | project | agent | account |", "|---|---|---|---|"]
        rows += [f"| {i} | `{r.get('project') or '*'}` | {r.get('agent') or '*'} | "
                 f"{r['account']} |" for i, r in enumerate(rules, 1)]
        t, acc = self.thread, self.accounts
        p, why = bound_profile(acc, t, t.agent)
        now = (f"This thread runs {self.agent.name} as **{p.name}** ({why})." if p else
               f"This thread runs as the live {self.agent.name} account.")
        if not rules:
            return now + f"\n\nNo rules yet - `/rule <name>` adds one for this project " \
                         f"and agent, or edit `{rules_path()}`."
        return now + f"\n\n**Rules** - first match wins; `{rules_path()}`\n\n" + \
            "\n".join(rows)

    # -- thread actions

    async def action_new_thread(self) -> None:
        await self.show_thread(self.draft())
        self.composer.focus()

    def set_agent(self, agent_id: str) -> None:
        found = next((a for a in self.agents if agent_id.lower() in (a.id, a.name.lower())), None)
        if found is None:
            self.notify(f"agents: {', '.join(a.id for a in self.agents)}", severity="warning")
            return
        t = self.thread
        if found.id == t.agent:
            return
        if t.id in self.running:
            self.notify("wait for this turn to finish first", severity="warning")
            return
        t.agent, t.session, t.model = found.id, None, None
        if t.turns:
            t.handoff = True
            self.notify(f"{found.name} takes over - your next message hands it the "
                        f"conversation so far")
        self.prefs["agent"] = found.id
        self._save_prefs()
        self.save(t)
        self.refresh_side()

    def action_pick_agent(self) -> None:
        items = [(a.id, a.name + ("" if self.installed[a.id] else " · not installed")
                  + ("" if a.chat else " · launch only")) for a in self.agents]
        self.push_screen(Pick("Agent for this thread", items),
                         lambda choice: choice and self.set_agent(choice))

    def set_model(self, model: str) -> None:
        if model == "default" or ag.MODEL_RE.match(model):
            self.thread.model = None if model == "default" else model
            self.save(self.thread)
            self.refresh_bars()
        else:
            self.notify("that does not look like a model name", severity="error")

    @work(thread=True, exclusive=True, group="models")
    def action_pick_model(self) -> None:
        agent = self.agent
        items = [("default", "default model")] + [(m, m) for m in ag.list_models(agent)]
        self.call_from_thread(self.push_screen,
                              Pick(f"{agent.name} model", items, free_text=True),
                              lambda choice: choice and self.set_model(choice))

    def set_mode(self, mode: str) -> None:
        self.thread.mode = mode
        self.prefs["mode"] = mode
        self._save_prefs()
        self.save(self.thread)
        self.notify(f"{ag.MODE_NAMES[mode]}: {ag.MODE_HELP[mode]}",
                    severity="warning" if mode == "full" else "information")
        self.refresh_bars()

    def action_cycle_mode(self) -> None:
        self.set_mode(ag.MODES[(ag.MODES.index(self.thread.mode) + 1) % len(ag.MODES)])

    async def clear_session(self) -> None:
        self.thread.session = None
        self.thread.handoff = False
        self.save(self.thread)
        await self.say("fresh agent session - the thread history stays here")

    def toggle_pin(self) -> None:
        self.thread.pinned = not self.thread.pinned
        self.save(self.thread)
        self.refresh_threads()

    async def archive(self) -> None:
        if not self.thread.turns or self.thread.id in self.running:
            return
        self.thread.archived = True
        self.save(self.thread)
        self.notify(f"archived {self.thread.title}")
        await self.action_new_thread()

    # -- git

    @work(thread=True, exclusive=True, group="diff")
    def load_diff(self) -> None:
        t, scope = self.thread, self.diff_scope
        try:
            if scope == "turn":
                done = [x for x in t.turns if x.before and x.after and x.status != "reverted"
                        and any(k == "diffstat" for k, _ in x.events)]
                text = gitops.diff(t.cwd, done[-1].before, done[-1].after) if done else ""
                title = f"turn “{done[-1].prompt[:28]}”" if done else "latest turn"
            else:
                text, title = gitops.uncommitted(t.cwd), "uncommitted"
        except gitops.GitError as exc:
            text, title = "", f"no diff - {exc}"
        files, added, removed = gitops.stat(text)
        head = Text(f"diff · {title}", f"bold {SAND}") + \
            Text(f"  {files} file{'s' if files != 1 else ''} +{added} −{removed} · ctrl+b next"
                 if text else
                 "  nothing changed · ctrl+b next", MUTED)
        body = Syntax(text, "diff", theme="ansi_dark", background_color="default",
                      word_wrap=False) if text else Text("")
        self.call_from_thread(self._show_diff, head, body, text)

    def _show_diff(self, head, body, text: str) -> None:
        self.diff_text = text
        self.query_one("#difftitle", Static).update(head)
        self.query_one("#diff", Static).update(body)

    def action_cycle_diff(self) -> None:
        order = [None, "turn", "uncommitted"]
        self.diff_scope = order[(order.index(self.diff_scope) + 1) % len(order)]
        self.query_one("#diffpane").set_class(self.diff_scope is not None, "open")
        if self.diff_scope:
            self.load_diff()

    def ask_revert(self) -> None:
        t = self.thread
        turn = next((x for x in reversed(t.turns) if x.before and x.status != "reverted"), None)
        if turn is None or t.id in self.running:
            self.notify("no finished turn with a checkpoint to revert", severity="warning")
            return

        async def answered(value: str) -> None:
            if value.lower() != "revert":
                return
            try:
                gitops.restore(t.cwd, turn.before)
            except gitops.GitError as exc:
                self.notify(str(exc), severity="error")
                return
            turn.status = "reverted"
            self.save(t)
            self.composer.value = turn.prompt
            await self.say(f"files put back to before “{turn.prompt[:60]}” - its prompt is "
                           f"in the composer to edit and resend")
            if self.diff_scope:
                self.load_diff()
        self.push_screen(Ask(f"Revert the files to before “{turn.prompt[:50]}”? Changes "
                             f"made since are lost. Type revert to confirm."), answered)

    async def make_worktree(self) -> None:
        t = self.thread
        if t.turns or t.workspace:
            self.notify("worktrees are for new threads - ctrl+n, then /worktree",
                        severity="warning")
            return
        try:
            t.workspace, t.branch = gitops.add_worktree(self.project, t.id, ccsm_home())
        except gitops.GitError as exc:
            self.notify(str(exc), severity="error")
            return
        await self.say(f"this thread works in its own worktree on branch {t.branch}")
        self.refresh_bars()

    @work(thread=True, exclusive=True, group="git")
    def git_job(self, what: str, message: str = "") -> None:
        cwd = self.thread.cwd
        jobs = {"commit": lambda: "committed " + gitops.commit(cwd, message),
                "push": lambda: gitops.push(cwd), "pr": lambda: gitops.pull_request(cwd)}
        try:
            self.call_from_thread(self.say, jobs[what]())
        except gitops.GitError as exc:
            self.call_from_thread(self.notify, str(exc), severity="error")

    # -- accounts and limits

    def finished(self, message: str, severity: str = "information") -> None:
        self.notify(message, severity=severity, timeout=6)
        self.refresh_side()

    def _account_job(self, job, ok_message=None) -> None:
        try:
            result = job()
        except (SwitchError, auth.AuthError, ValueError, OSError) as exc:
            self.call_from_thread(self.finished, str(exc), "error")
            return
        self.call_from_thread(self.finished, ok_message(result) if ok_message else result)

    @work(thread=True, group="accounts", exclusive=True)
    def do_switch(self, profile) -> None:
        acc = self.accounts
        self.call_from_thread(self.notify, f"switching to {profile.name}…")
        self._account_job(lambda: acc.switch(profile))

    @work(thread=True, group="accounts", exclusive=True)
    def do_adopt(self, name: str) -> None:
        acc = self.accounts
        self._account_job(lambda: acc.adopt(name),
                          lambda p: f"kept the signed-in account as {p.name} "
                                    f"({mask_email(p.email)})")

    @work(thread=True, group="accounts", exclusive=True)
    def do_redeem(self) -> None:
        acc, t = self.accounts, self.thread
        bound, _ = bound_profile(acc, t, t.agent)
        target, why = redeem_pick(acc, current=bound)
        if target is None:
            self.call_from_thread(self.finished, why, "warning")
        elif bound:         # the thread runs as its own account: move it, not the live one
            self.call_from_thread(self.bind, target.id, f"redeemed: {why}")
        else:
            self.call_from_thread(self.notify, f"redeeming: {why}")
            self._account_job(lambda: acc.switch(target))

    def action_redeem(self) -> None:
        if self.accounts is None:
            self.notify(f"ccsm holds no accounts for {self.agent.name}", severity="warning")
        else:
            self.do_redeem()

    def ask_remove(self, profile) -> None:
        def answered(value: str) -> None:
            if value in (profile.name, profile.id):
                self.accounts.remove(profile)
                self.finished(f"forgot {profile.name}")
        live = self.accounts.live_owner()
        warn = " It is the live account: ccsm won't switch away until you adopt it again." \
            if live and live.id == profile.id else ""
        self.push_screen(Ask(f"Forget {profile.name}'s stored sign-in?{warn} "
                             f"Type its name to confirm."), answered)

    def add_account(self, name: str) -> None:
        try:
            argv, env, finish = self.accounts.add_plan(name)
        except (SwitchError, auth.AuthError, ValueError, OSError) as exc:
            self.notify(str(exc), severity="error")
            return
        self.foreground(argv, env, f"Signing in '{name}' to {self.agent.name}. Use a private "
                                   f"browser window, or the site hands back the account you "
                                   f"are already signed in as.")
        self.finish_add(finish)

    @work(thread=True, group="accounts", exclusive=True)
    def finish_add(self, finish) -> None:
        self._account_job(finish, lambda p: f"stored {p.name} ({mask_email(p.email)})")

    @work(thread=True, group="limits", exclusive=True)
    def refresh_limits(self, quiet: bool = False, then=None) -> None:
        for agent in self.agents:
            acc = self.accounts_of(agent) if self.installed[agent.id] else None
            if acc is not None and hasattr(acc, "refresh_limits"):
                try:
                    acc.refresh_limits()
                except (SwitchError, OSError) as exc:
                    if not quiet:
                        self.call_from_thread(self.notify, str(exc), severity="error")
        self.call_from_thread(self.refresh_side)
        if then:
            self.call_from_thread(then)

    def limits_table(self) -> str:
        rows = ["| agent | account | window | left | resets |", "|---|---|---|---|---|"]
        for agent in self.agents:
            acc = self.accounts_of(agent) if self.installed[agent.id] else None
            if acc is None:
                continue
            live = acc.live_owner()
            for p in acc.profiles.profiles:
                name = ("● " if live and live.id == p.id else "") + p.name
                windows = acc.windows(p)
                if not windows:
                    rows.append(f"| {agent.name} | {name} | - | no reading yet | |")
                for w in windows:
                    rows.append(f"| {agent.name} | {name} | {w['label']} | {room([w]):.0f}% | "
                                f"{clock(w['resets_at']) if w.get('resets_at') else ''} |")
        if len(rows) == 2:
            return "No accounts enrolled yet - `/adopt <name>` keeps the signed-in one."
        return "**Usage limits** - `ctrl+r` redeems the account with the most left.\n\n" + \
            "\n".join(rows)

    def action_limits(self) -> None:
        self.notify("reading every account's limits…")
        self.refresh_limits(then=lambda: self.run_worker(self.say(self.limits_table(), "md")))

    # -- handing the terminal over

    def foreground(self, argv, env, banner: str, cwd=None) -> None:
        try:
            with self.suspend():
                print(f"\n  ccsm · {banner}\n")
                try:
                    subprocess.call(argv, env=env, cwd=cwd)
                except OSError as exc:
                    print(f"  {exc}")
        except SuspendNotSupported:
            self.notify(f"this terminal can't hand over - run `{' '.join(argv)}` yourself",
                        severity="error")
        self.refresh_side()

    def action_open_agent(self) -> None:
        a, t = self.agent, self.thread
        exe = a.exe()
        if exe is None or t.id in self.running:
            self.notify(f"{a.name} is not installed" if exe is None else "wait for the reply",
                        severity="warning")
            return
        self.foreground([exe, *a.resume_args(t.session)], a.env(),
                        f"{a.name} - exit it to come back", cwd=t.cwd)

    # -- command palette

    def get_system_commands(self, screen):
        yield from super().get_system_commands(screen)
        a, acc, t = self.agent, self.accounts, self.thread
        for other in self.threads():
            if other.id != t.id:
                yield SystemCommand(f"Thread: {other.title}",
                                    f"{self.agent_of(other).name} · {age(other.updated)} ago",
                                    partial(self.open_thread_id, other.id))
        yield SystemCommand("New thread", "start a new conversation", self.action_new_thread)
        yield SystemCommand("New thread in a worktree", "its own branch and folder",
                            self.new_worktree_thread)
        for other in self.agents:
            if other.id != a.id and self.installed[other.id]:
                yield SystemCommand(f"Agent: {other.name}", "use this agent in this thread",
                                    partial(self.set_agent, other.id))
        yield SystemCommand("Model…", "pick this thread's model", self.action_pick_model)
        for m in ag.MODES:
            yield SystemCommand(f"Permissions: {ag.MODE_NAMES[m]}", ag.MODE_HELP[m],
                                partial(self.set_mode, m))
        yield SystemCommand("Diff: show / cycle", "latest turn, then uncommitted",
                            self.action_cycle_diff)
        yield SystemCommand("Revert the last turn's files", "back to its checkpoint",
                            self.ask_revert)
        yield SystemCommand("Commit", "git add -A and commit, titled after the thread",
                            partial(self.git_job, "commit", t.title))
        yield SystemCommand("Push", "git push -u origin HEAD", partial(self.git_job, "push"))
        yield SystemCommand("Create pull request", "gh pr create --fill",
                            partial(self.git_job, "pr"))
        yield SystemCommand("Pin / unpin thread", "keep it at the top", self.toggle_pin)
        yield SystemCommand("Archive thread", "hide it from the list", self.archive)
        yield SystemCommand("Usage limits", "every account's windows", self.action_limits)
        yield SystemCommand("Redeem reset", "switch to the account with the most usage left",
                            self.action_redeem)
        if acc is not None:
            for p in acc.profiles.profiles:
                yield SystemCommand(f"{a.name}: switch to {p.name}", mask_email(p.email),
                                    partial(self.do_switch, p))
                yield SystemCommand(f"{a.name}: run this thread as {p.name}",
                                    "bind it - the live account stays as it is",
                                    partial(self.bind, p.id))
                yield SystemCommand(f"{a.name}: forget {p.name}", "delete its stored sign-in",
                                    partial(self.ask_remove, p))
            if t.accounts.get(a.id):
                yield SystemCommand(f"{a.name}: unbind this thread", "run as the live account",
                                    partial(self.bind, None))
            yield SystemCommand(f"{a.name}: adopt the signed-in account", "no browser",
                                partial(self.ask_name, "Name for the signed-in account",
                                        self.do_adopt))
            yield SystemCommand(f"{a.name}: sign in another account", "opens its sign-in",
                                partial(self.ask_name, "Name for the new account",
                                        self.add_account))
        if a.accounts_cmd and self.installed[a.id]:
            for verb in ("switch", "login"):
                yield SystemCommand(f"{a.name}: {verb} account", f"{a.bin} auth {verb}",
                                    partial(self.foreground, [a.exe(), *a.accounts_cmd, verb],
                                            None, f"{a.name} auth {verb}"))
        yield SystemCommand(f"Open in {a.name}'s own UI", "continue this session there",
                            self.action_open_agent)
        yield SystemCommand("Help", "keys and slash commands", partial(self.say, HELP, "md"))

    async def new_worktree_thread(self) -> None:
        await self.action_new_thread()
        await self.make_worktree()

    def ask_name(self, question: str, then) -> None:
        self.push_screen(Ask(question), lambda name: name and then(name))


def run() -> int:
    Harness().run()
    return 0
