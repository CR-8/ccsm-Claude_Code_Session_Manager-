"""ccsm harness - one chat UI over every terminal coding agent, and all their accounts.

Left: the agents installed here, and the selected agent's accounts with their usage
windows. Right: a chat that sends each message to the selected agent as a headless turn
(see agents.py) and streams the reply. ctrl+p opens every command; /help lists the
slash commands typed into the prompt.
"""

from __future__ import annotations

import os
import subprocess
import time
from functools import partial

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult, SuspendNotSupported, SystemCommand
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import Footer, Input, Label, Markdown, OptionList, Static
from textual.widgets.option_list import Option

from . import __version__, agents as ag, auth
from .usage import clock
from .accounts import accounts_for, redeem_pick
from .profiles import mask_email
from .switcher import SwitchError

THEME = Theme(
    name="ccsm", dark=True,
    primary="#d7875f", secondary="#d7af87", accent="#d7875f", foreground="#d0d0d0",
    background="#1c1b1a", surface="#242220", panel="#2e2b29",
    success="#87af87", warning="#d7af5f", error="#d75f5f",
)

HELP = """\
**ccsm** sends each message to the agent selected on the left and streams its reply.
Switching account changes who the *next* message runs as, for every agent.

| key | | slash command | |
|---|---|---|---|
| `ctrl+p` | every command | `/agent <id>` | talk to another agent |
| `ctrl+r` | redeem a reset | `/switch <name>` | switch account |
| `ctrl+n` | new session | `/adopt <name>` | keep the signed-in account |
| `ctrl+t` | permission mode | `/add <name>` | sign in another account |
| `ctrl+o` | open agent full screen | `/remove <name>` | forget an account |
| `ctrl+l` | refresh limits | `/redeem` `/new` `/open` `/limits` | |
| `esc` | stop the reply | `/mode default\\|edit\\|yolo` | |

**Redeem** switches to the account with the most of its usage window left, counting a
window whose reset time has passed as full. It only happens when you ask.
"""


def bar(left: float, width: int = 8) -> Text:
    filled = round(max(0.0, min(100.0, left)) / 100 * width)
    colour = "#87af87" if left > 50 else "#d7af5f" if left > 15 else "#d75f5f"
    return Text("▰" * filled, colour) + Text("▱" * (width - filled), "#4e4a47")


class Ask(ModalScreen[str]):
    """One line of input: a name, or a confirmation."""

    BINDINGS = [Binding("escape", "dismiss('')", "cancel")]

    def __init__(self, question: str, placeholder: str = "") -> None:
        super().__init__()
        self.question, self.placeholder = question, placeholder

    def compose(self) -> ComposeResult:
        with Vertical(id="ask"):
            yield Label(self.question)
            yield Input(placeholder=self.placeholder, id="answer")

    @on(Input.Submitted)
    def answered(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip())


class Harness(App):
    TITLE = "ccsm"
    CSS = """
    #side { width: 46; background: $surface; padding: 1 1 0 1; }
    #brand { color: $primary; text-style: bold; }
    .section { color: $text-muted; margin-top: 1; }
    #agents { height: auto; max-height: 12; background: $surface; border: none; }
    #accounts { height: 1fr; background: $surface; border: none; }
    #main { width: 1fr; }
    #status { height: 1; padding: 0 2; background: $panel; color: $text-muted; }
    #log { height: 1fr; padding: 0 2; }
    .user { color: $secondary; margin-top: 1; }
    .who { color: $primary; text-style: bold; margin-top: 1; }
    .tool { color: $text-muted; }
    .note { color: $text-muted; text-style: italic; }
    .error { color: $error; }
    .done { color: $text-muted; text-align: right; }
    #prompt { margin: 0 1; border: tall $primary 60%; }
    #prompt:focus { border: tall $primary; }
    Ask { align: center middle; }
    #ask { width: 64; height: auto; border: thick $primary; background: $surface; padding: 1 2; }
    """
    BINDINGS = [
        Binding("ctrl+r", "redeem", "redeem"),
        Binding("ctrl+n", "new_session", "new"),
        Binding("ctrl+t", "cycle_mode", "mode"),
        Binding("ctrl+o", "open_agent", "open full"),
        Binding("ctrl+l", "refresh_limits", "limits"),
        Binding("escape", "cancel", "stop", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.agents = ag.load()
        self.installed = {a.id: a.exe() is not None for a in self.agents}
        first = next((a for a in self.agents if self.installed[a.id] and a.chat), self.agents[0])
        self.agent = first
        self.mode = "default"
        self.sessions: dict[str, str] = {}
        self._accounts: dict = {}
        self.turn = None
        self.md = None

    # -- layout

    def compose(self) -> ComposeResult:
        with Horizontal():
            with Vertical(id="side"):
                yield Static(f"ccsm  [dim]harness v{__version__}[/]", id="brand")
                yield Label("AGENTS", classes="section")
                yield OptionList(id="agents")
                yield Label("ACCOUNTS", classes="section", id="accounts-title")
                yield OptionList(id="accounts")
            with Vertical(id="main"):
                yield Static(id="status")
                yield VerticalScroll(id="log")
                yield Input(placeholder="message the agent · /help · ctrl+p for everything",
                            id="prompt")
        yield Footer()

    def on_mount(self) -> None:
        self.register_theme(THEME)
        self.theme = "ccsm"
        self.log_view = self.query_one("#log", VerticalScroll)
        self.log_view.anchor()
        agents = self.query_one("#agents", OptionList)
        for a in self.agents:
            agents.add_option(Option(self._agent_label(a), id=a.id))
        agents.highlighted = self.agents.index(self.agent)
        self.refresh_side()
        self.say(HELP, "md")
        self.query_one("#prompt", Input).focus()
        if self.installed.get("claude"):
            self.refresh_limits(quiet=True)

    # -- accounts / sidebar

    def accounts_of(self, agent):
        if agent.id not in self._accounts:
            self._accounts[agent.id] = accounts_for(agent)
        return self._accounts[agent.id]

    @property
    def accounts(self):
        return self.accounts_of(self.agent)

    def _agent_label(self, a) -> Text:
        label = Text(f"{a.name:<14}", "bold" if a is self.agent else "")
        if not self.installed[a.id]:
            return label + Text("not installed", "dim")
        acc = self.accounts_of(a)
        live = acc.live_owner() if acc else None
        tail = (live.name if live else "unenrolled" if acc and acc.live_present()
                else "own accounts" if a.accounts_cmd else "signed out" if acc else "")
        label += Text(tail, "#d7af87" if live else "dim")
        return label + (Text("  launch only", "dim") if a.chat is None else Text(""))

    def _account_label(self, p, live, windows) -> Text:
        active = live is not None and live.id == p.id
        text = Text("● " if active else "  ", "#d7875f")
        text += Text(f"{p.name:<12}", "bold" if active else "")
        text += Text(f" {mask_email(p.email)}", "dim")
        for w in windows:
            reset = w.get("resets_at") and w["resets_at"] <= time.time()
            left = 100.0 if reset else max(0.0, 100.0 - w["used"])
            text += Text(f"\n  {w['label']:<5}") + bar(left)
            text += Text(" ready - it reset", "#87af87") if reset else \
                Text(f" {left:3.0f}% left" + (f" ↻ {clock(w['resets_at'])}"
                                             if w.get("resets_at") else ""), "dim")
        return text

    def refresh_side(self) -> None:
        agents = self.query_one("#agents", OptionList)
        for a in self.agents:
            agents.replace_option_prompt(a.id, self._agent_label(a))
        box = self.query_one("#accounts", OptionList)
        box.clear_options()
        self.query_one("#accounts-title", Label).update(f"ACCOUNTS · {self.agent.name}")
        acc, a = self.accounts, self.agent
        if a.accounts_cmd:
            box.add_option(Option(Text(f"{a.name} keeps its own accounts.\nctrl+p → "
                                       f"'{a.name}: switch account' opens its picker.", "dim"),
                                  disabled=True))
        elif acc is None:
            box.add_option(Option(Text("ccsm does not know where this agent\nkeeps its "
                                       "sign-in (auth_files in agents.json).", "dim"),
                                  disabled=True))
        else:
            live = acc.live_owner()
            for p in acc.profiles.profiles:
                box.add_option(Option(self._account_label(p, live, acc.windows(p)), id=p.id))
            if acc.live_present() and live is None:
                box.add_option(Option(Text("⚠ signed in as an account ccsm doesn't hold\n"
                                           "  /adopt <name> keeps it", "#d7af5f"),
                                      disabled=True))
            elif not acc.profiles.profiles:
                box.add_option(Option(Text("no accounts yet - /adopt <name> keeps the\n"
                                           "signed-in one, /add <name> signs in another",
                                           "dim"), disabled=True))
        self.refresh_status()

    def refresh_status(self) -> None:
        acc = self.accounts
        live = acc.live_owner() if acc else None
        session = self.sessions.get(self.agent.id)
        mode = Text(self.mode, "bold #d75f5f" if self.mode == "yolo" else "")
        status = Text(f"{self.agent.name} · {live.name if live else '-'} · mode ") + mode
        status += Text(f" · {'session ' + session[:8] if session else 'new session'}"
                       f" · {os.getcwd()}")
        if self.turn is not None:
            status += Text("  ● answering - esc stops", "#d7875f")
        self.query_one("#status", Static).update(status)

    @on(OptionList.OptionHighlighted, "#agents")
    def agent_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        self.select_agent(event.option.id)

    def select_agent(self, agent_id: str) -> None:
        found = next((a for a in self.agents if a.id == agent_id), None)
        if found is None or found is self.agent:
            return
        if self.turn is not None:
            self.notify("wait for the reply, or esc to stop it", severity="warning")
            return
        self.agent = found
        self.md = None
        self.refresh_side()

    @on(OptionList.OptionSelected, "#accounts")
    def account_chosen(self, event: OptionList.OptionSelected) -> None:
        acc = self.accounts
        profile = acc.profiles.get(event.option.id) if acc else None
        if profile:
            self.do_switch(profile)

    # -- chat log

    def say(self, text: str, kind: str) -> None:
        widget = Markdown(text) if kind == "md" else Static(Text(text), classes=kind)
        self.log_view.mount(widget)

    @on(Input.Submitted, "#prompt")
    def submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text:
            return
        event.input.value = ""
        if text.startswith("/"):
            self.slash(text)
            return
        if self.turn is not None:
            self.notify("still answering - esc stops it", severity="warning")
            return
        agent = self.agent
        if not self.installed[agent.id]:
            self.notify(f"{agent.name} is not installed", severity="error")
            return
        if agent.chat is None:
            self.notify(f"{agent.name} has no headless mode - ctrl+o opens it", severity="warning")
            return
        self.say(f"› {text}", "user")
        self.say(agent.name, "who")
        self.md = None
        self.turn = True            # placeholder until the worker has the process
        self.refresh_status()
        self.run_turn(agent, text, self.sessions.get(agent.id), self.mode)

    @work(thread=True, group="turn")
    def run_turn(self, agent, prompt, session, mode) -> None:
        try:
            turn = ag.Turn(agent, prompt, session, mode, os.getcwd())
        except (OSError, ValueError) as exc:
            self.call_from_thread(self.on_agent_event, agent, "error", str(exc))
        else:
            self.turn = turn
            for kind, value in turn:
                self.call_from_thread(self.on_agent_event, agent, kind, value)
        self.call_from_thread(self.turn_over, agent)

    async def on_agent_event(self, agent, kind: str, value) -> None:
        if kind == "text":
            if self.md is None:
                self.md = Markdown()
                await self.log_view.mount(self.md)
            await self.md.append(value)
            return
        self.md = None
        if kind == "tool":
            self.say(f"  ⚙ {value}", "tool")
        elif kind == "note":
            self.say(f"  · {value}", "note")
        elif kind == "error":
            self.say(f"✗ {value}", "error")
        elif kind == "session":
            self.sessions[agent.id] = value
        elif kind == "limits":
            acc = self.accounts_of(agent)
            if hasattr(acc, "record"):
                acc.record(value)
        elif kind == "done" and value:
            self.say(value, "done")

    def turn_over(self, agent) -> None:
        self.turn = None
        self.md = None
        self.refresh_side()       # limits a turn reported, Codex's new session log

    def action_cancel(self) -> None:
        if isinstance(self.turn, ag.Turn):
            self.turn.cancel()
            self.say("stopped", "note")

    # -- slash commands

    def slash(self, text: str) -> None:
        cmd, _, arg = text[1:].partition(" ")
        arg = arg.strip()
        acc = self.accounts
        profile = acc.profiles.get(arg) if acc and arg else None
        if cmd == "help":
            self.say(HELP, "md")
        elif cmd == "new":
            self.action_new_session()
        elif cmd == "redeem":
            self.action_redeem()
        elif cmd == "open":
            self.action_open_agent()
        elif cmd == "limits":
            self.action_refresh_limits()
        elif cmd == "agent":
            match = next((a for a in self.agents if arg.lower() in (a.id, a.name.lower())), None)
            if match:
                self.query_one("#agents", OptionList).highlighted = self.agents.index(match)
            else:
                self.notify(f"agents: {', '.join(a.id for a in self.agents)}", severity="warning")
        elif cmd == "mode" and arg in ag.MODES:
            self.set_mode(arg)
        elif cmd == "switch" and profile:
            self.do_switch(profile)
        elif cmd == "remove" and profile:
            self.ask_remove(profile)
        elif cmd == "adopt" and arg and acc:
            self.do_adopt(arg)
        elif cmd == "add" and arg and acc:
            self.add_account(arg)
        elif cmd in ("switch", "remove", "adopt", "add"):
            names = ", ".join(p.name for p in acc.profiles.profiles) if acc else ""
            self.notify(f"/{cmd} needs a name" + (f" - accounts: {names}" if names else "")
                        if acc else f"ccsm holds no accounts for {self.agent.name}",
                        severity="warning")
        else:
            self.notify(f"unknown command /{cmd} - /help lists them", severity="warning")

    # -- actions

    def action_new_session(self) -> None:
        if self.turn is not None:
            return
        self.sessions.pop(self.agent.id, None)
        self.log_view.remove_children()
        self.md = None
        self.say(f"new {self.agent.name} session", "note")
        self.refresh_status()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.notify(f"mode {mode}: {ag.MODE_HELP[mode]}",
                    severity="warning" if mode == "yolo" else "information")
        self.refresh_status()

    def action_cycle_mode(self) -> None:
        self.set_mode(ag.MODES[(ag.MODES.index(self.mode) + 1) % len(ag.MODES)])

    def finished(self, message: str, severity: str = "information") -> None:
        self.notify(message, severity=severity, timeout=6)
        self.refresh_side()

    def _account_job(self, job, ok_message=None) -> None:
        try:
            result = job()
        except (SwitchError, auth.AuthError, ValueError, OSError) as exc:
            self.call_from_thread(self.finished, str(exc), "error")
            return
        message = ok_message(result) if ok_message else result
        self.call_from_thread(self.finished, message)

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
        acc = self.accounts
        target, why = redeem_pick(acc)
        if target is None:
            self.call_from_thread(self.finished, why, "warning")
            return
        self.call_from_thread(self.notify, f"redeeming: {why}")
        self._account_job(lambda: acc.switch(target))

    def action_redeem(self) -> None:
        if self.accounts is None:
            self.notify(f"ccsm holds no accounts for {self.agent.name}", severity="warning")
        else:
            self.do_redeem()

    def ask_remove(self, profile) -> None:
        def answered(value: str) -> None:
            if value == profile.name or value == profile.id:
                self.accounts.remove(profile)
                self.finished(f"forgot {profile.name}")
        live = self.accounts.live_owner()
        warn = " It is the live account: ccsm won't switch away until you adopt it again." \
            if live and live.id == profile.id else ""
        self.push_screen(Ask(f"Forget {profile.name}'s stored sign-in?{warn} "
                             f"Type its name to confirm.", profile.name), answered)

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
    def refresh_limits(self, quiet: bool = False) -> None:
        for agent in self.agents:
            acc = self.accounts_of(agent) if self.installed[agent.id] else None
            if acc is not None and hasattr(acc, "refresh_limits"):
                try:
                    acc.refresh_limits()
                except (SwitchError, OSError) as exc:
                    if not quiet:
                        self.call_from_thread(self.notify, str(exc), severity="error")
        self.call_from_thread(self.finished if not quiet else lambda *_: self.refresh_side(),
                              "limits refreshed")

    def action_refresh_limits(self) -> None:
        self.notify("asking every agent for its limits…")
        self.refresh_limits()

    def foreground(self, argv, env, banner: str) -> None:
        """Hand the terminal to an interactive command, then come back."""
        try:
            with self.suspend():
                print(f"\n  ccsm · {banner}\n")
                try:
                    subprocess.call(argv, env=env)
                except OSError as exc:
                    print(f"  {exc}")
        except SuspendNotSupported:
            self.notify(f"this terminal can't hand over - run `{' '.join(argv)}` yourself",
                        severity="error")
        self.refresh_side()

    def action_open_agent(self) -> None:
        a = self.agent
        exe = a.exe()
        if exe is None or self.turn is not None:
            self.notify(f"{a.name} is not installed" if exe is None else "wait for the reply",
                        severity="warning")
            return
        self.foreground([exe, *a.resume_args(self.sessions.get(a.id))], a.env(),
                        f"{a.name} - exit it to come back")

    # -- command palette

    def get_system_commands(self, screen):
        yield from super().get_system_commands(screen)
        a, acc = self.agent, self.accounts
        for other in self.agents:
            if other is not a and self.installed[other.id]:
                yield SystemCommand(f"Agent: {other.name}", "send messages to this agent",
                                    partial(self.slash, f"/agent {other.id}"))
        yield SystemCommand("Redeem reset", "switch to the account with the most usage left",
                            self.action_redeem)
        if acc is not None:
            for p in acc.profiles.profiles:
                yield SystemCommand(f"{a.name}: switch to {p.name}", mask_email(p.email),
                                    partial(self.do_switch, p))
            for p in acc.profiles.profiles:
                yield SystemCommand(f"{a.name}: forget {p.name}", "delete its stored sign-in",
                                    partial(self.ask_remove, p))
            yield SystemCommand(f"{a.name}: adopt the signed-in account",
                                "store it under a name, no browser",
                                partial(self.ask_name, "Name for the signed-in account",
                                        self.do_adopt))
            yield SystemCommand(f"{a.name}: sign in another account", "opens its sign-in",
                                partial(self.ask_name, "Name for the new account",
                                        self.add_account))
        if a.accounts_cmd and self.installed[a.id]:
            exe = a.exe()
            for verb in ("switch", "login"):
                yield SystemCommand(f"{a.name}: {verb} account", f"{a.bin} auth {verb}",
                                    partial(self.foreground, [exe, *a.accounts_cmd, verb], None,
                                            f"{a.name} auth {verb}"))
        yield SystemCommand("Refresh limits", "read every account's usage windows again",
                            self.action_refresh_limits)
        yield SystemCommand("New session", f"start over with {a.name}", self.action_new_session)
        for m in ag.MODES:
            yield SystemCommand(f"Permission mode: {m}", ag.MODE_HELP[m],
                                partial(self.set_mode, m))
        yield SystemCommand(f"Open {a.name} full screen", "continue this session in its own UI",
                            self.action_open_agent)
        yield SystemCommand("Help", "keys and slash commands", partial(self.say, HELP, "md"))

    def ask_name(self, question: str, then) -> None:
        self.push_screen(Ask(question, "e.g. work"), lambda name: name and then(name))


def run() -> int:
    Harness().run()
    return 0
