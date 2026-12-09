"""The harness's look and its small widgets.

Black, hairline, monospace: bracketed stats and segmented meters, a warm red-to-yellow
ramp for usage, chips for tags and toggles, one accent. app.py composes these.

The gauge, line gauge, sparkline, eighth-step chart tops and table are ports of
terminui's widgets (github.com/ahmadawais/terminui, itself a port of ratatui), redrawn as
Rich text so they sit inside Textual widgets: same symbol sets, ccsm's palette.
"""

from __future__ import annotations

import time

from rich import box
from rich.table import Table
from rich.text import Text
from textual import events
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import Input, Label, OptionList, Static, TextArea
from textual.widgets.option_list import Option

BG, SURFACE, PANEL, RAISED, LINE = "#0a0a0a", "#0f0f0f", "#161616", "#1f1f1f", "#2a2a2a"
TEXT, MUTED, FAINT = "#e8e6e3", "#8a8580", "#4a4642"
ACCENT = "#f0803c"
RAMP = ("#d93a2b", "#ec5f2e", "#f0803c", "#f5a742", "#f7d26a")
OK, WARN, ERR = "#5fd3a0", "#f5a742", "#ff5c57"
EMPTY_CELL = "#2e2c2a"

THEME = Theme(
    name="ccsm", dark=True, primary=ACCENT, secondary=RAMP[3], accent=ACCENT,
    foreground=TEXT, background=BG, surface=SURFACE, panel=PANEL,
    success=OK, warning=WARN, error=ERR,
)

# One glyph and colour per agent, so a thread's agent reads at a glance.
GLYPHS = {"claude": ("✻", "#e8784a"), "codex": ("◎", "#d8d8d8"), "opencode": ("▣", RAMP[3]),
          "gemini": ("✦", "#8fb8ff"), "grok": ("✕", "#cfcfcf"), "freebuff": ("◆", OK)}


def glyph(agent_id: str) -> tuple[str, str]:
    return GLYPHS.get(agent_id, ("●", MUTED))


def spaced(word: str) -> str:
    return " ".join(word)


def chip(label: str, fg: str = TEXT, bg: str = RAISED) -> Text:
    return Text(f" {label} ", f"{fg} on {bg}")


def bracket(label: str, value) -> Text:
    """[ label: value ] - a stat, the way a hardware panel prints one."""
    return Text("[ ", FAINT) + Text(f"{label}: ", MUTED) + Text(str(value), f"bold {TEXT}") + \
        Text(" ]", FAINT)


def level(left: float) -> str:
    return TEXT if left > 30 else WARN if left > 10 else ERR


def meter(left: float, width: int = 20) -> Text:
    """A segmented bar of what is left: lit cells, then dark ones."""
    left = max(0.0, min(100.0, left))
    lit = round(left / 100 * width)
    return Text("▮" * lit, level(left)) + Text("▮" * (width - lit), EMPTY_CELL)


# terminui's symbol sets
BARS = " ▁▂▃▄▅▆▇█"                           # bar.NINE_LEVELS: a cell in eighths, bottom up
PARTIAL = "▏▎▍▌▋▊▉"                          # a cell in eighths, left to right (1/8 .. 7/8)


def gauge(ratio: float, width: int, label: str = "", colour: str = TEXT) -> Text:
    """terminui Gauge (unicode): full cells, an eighth-step edge, a centred label that
    flips colour where it crosses the fill."""
    ratio = max(0.0, min(1.0, ratio))
    exact = ratio * width
    full = int(exact)
    cells = ["█"] * full
    eighth = int((exact - full) * 8)
    if full < width and eighth:
        cells.append(PARTIAL[eighth - 1])
    cells += [" "] * (width - len(cells))
    start = (width - len(label)) // 2
    out = Text()
    for x, ch in enumerate(cells):
        if 0 <= x - start < len(label):
            under = x < full
            out += Text(label[x - start], f"bold {BG} on {colour}" if under
                        else f"bold {TEXT} on {EMPTY_CELL}")
        else:
            out += Text(ch, f"{colour} on {EMPTY_CELL}")
    return out


def line_gauge(ratio: float, width: int, label: str = "", colour: str = ACCENT) -> Text:
    """terminui LineGauge: a label, then a thick line filled, a thin line left."""
    ratio = max(0.0, min(1.0, ratio))
    room = max(0, width - (len(label) + 1 if label else 0))
    lit = round(ratio * room)
    head = Text(f"{label} ", MUTED) if label else Text()
    return head + Text("━" * lit, colour) + Text("─" * (room - lit), FAINT)


def sparkline(data, width: int | None = None, colour: str = ACCENT) -> Text:
    """terminui Sparkline: one row, each value a nine-level bar, scaled to the peak."""
    values = list(data)[-width:] if width else list(data)
    peak = max(values, default=0)
    if not peak:
        return Text(" " * len(values))
    return Text("".join(BARS[max(1, round(v / peak * 8))] if v else " " for v in values),
                colour)


def table(header: list, rows: list, title: str | None = None) -> Table:
    """terminui Table: a header row, column spacing, no outer frame, hairline rule."""
    out = Table(box=box.SIMPLE_HEAD, header_style=f"bold {MUTED}", border_style=LINE,
                pad_edge=False, padding=(0, 2, 0, 0), title=title, title_justify="left",
                title_style=f"bold {TEXT}", expand=False)
    for name in header:
        out.add_column(name)
    for row in rows:
        out.add_row(*row)
    return out


def chart(series: dict, colours: dict, height: int = 7, gap: bool = True) -> Text:
    """Stacked columns, one per bucket, each split by series in cell steps.

    series: name -> [value per bucket], all the same length. Cells go to the series by
    largest remainder, so a column's cells always add up to its scaled height; the top
    of a column is drawn in eighths, as terminui's BarChart does.
    """
    names = [n for n in series if any(series[n])]
    buckets = len(next(iter(series.values()))) if series else 0
    totals = [sum(series[n][i] for n in names) for i in range(buckets)]
    peak = max(totals, default=0) or 1
    columns = []
    for i in range(buckets):
        exact = totals[i] / peak * height
        cells = int(exact)
        eighth = int((exact - cells) * 8) or (1 if totals[i] and not cells else 0)
        shares = [(series[n][i] / totals[i] * cells if totals[i] else 0.0, n) for n in names]
        given = {n: int(s) for s, n in shares}
        rest = cells - sum(given.values())
        for _, n in sorted(shares, key=lambda sn: sn[0] - int(sn[0]), reverse=True)[:rest]:
            given[n] += 1
        stack = [(n, "█") for n in names for _ in range(given[n])]     # bottom first
        if eighth:
            top = max(names, key=lambda n: series[n][i])
            stack.append((top, BARS[eighth]))
        columns.append(stack)
    out = Text()
    for row in range(height - 1, -1, -1):
        for stack in columns:
            if row < len(stack):
                name, ch = stack[row]
                out += Text(ch, colours.get(name, ACCENT))
            else:
                out += Text("·" if row == 0 else " ", FAINT)
            if gap:
                out += " "
        out += "\n"
    return out


def age(ts: float) -> str:
    d = max(0, time.time() - ts)
    return "now" if d < 60 else f"{int(d // 60)}m" if d < 3600 else \
        f"{int(d // 3600)}h" if d < 86400 else f"{int(d // 86400)}d"


def elapsed(ts: float) -> str:
    d = int(max(0, time.time() - ts))
    return f"{d // 60}m{d % 60:02d}s" if d >= 60 else f"{d}s"


def si(n: int) -> str:
    return f"{n}" if n < 1000 else f"{n / 1000:.1f}k" if n < 1_000_000 else f"{n / 1e6:.1f}M"


# --- widgets -----------------------------------------------------------------

class Chip(Static):
    """A clickable label that runs an app action."""

    def __init__(self, label="", action: str = "", **kw) -> None:
        super().__init__(label, **kw)
        self.action = action

    async def on_click(self, event: events.Click) -> None:
        event.stop()
        if self.action:
            await self.app.run_action(self.action)


class Ask(ModalScreen[str]):
    """One line of input: a name, or a confirmation."""

    BINDINGS = [Binding("escape", "dismiss('')", "cancel")]

    def __init__(self, question: str, value: str = "") -> None:
        super().__init__()
        self.question, self.value = question, value

    def compose(self):
        with Vertical(classes="modal"):
            yield Label(self.question)
            yield Input(value=self.value, id="answer")

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip())


class Pick(ModalScreen[str]):
    """A filterable list. With free_text, Enter on no match returns what was typed."""

    BINDINGS = [Binding("escape", "dismiss('')", "cancel"),
                Binding("down", "move(1)", show=False), Binding("up", "move(-1)", show=False)]

    def __init__(self, title: str, items: list, free_text: bool = False) -> None:
        super().__init__()
        self.title_text, self.items, self.free_text = title, items, free_text

    def compose(self):
        with Vertical(classes="modal pick"):
            yield Label(self.title_text, classes="modal-title")
            yield Input(placeholder="type to filter" + (" or enter a name" if self.free_text
                                                        else ""))
            yield OptionList()

    def on_mount(self) -> None:
        self.refilter("")

    def on_input_changed(self, event: Input.Changed) -> None:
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

    def on_input_submitted(self, event: Input.Submitted) -> None:
        box = self.query_one(OptionList)
        if box.option_count and box.highlighted is not None:
            self.dismiss(box.get_option_at_index(box.highlighted).id)
        elif self.free_text and event.value.strip():
            self.dismiss(event.value.strip())

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)


class Keys(ModalScreen[str]):
    """The key map, in columns. As a leader overlay it returns the next key pressed."""

    def __init__(self, title: str, groups: list, leader: bool = False) -> None:
        super().__init__()
        self.title_text, self.groups, self.leader = title, groups, leader

    def compose(self):
        with Vertical(classes="modal keys"):
            yield Label(self.title_text, classes="modal-title")
            columns = []
            for name, rows in self.groups:
                body = Text(f"{name.upper()}\n", f"bold {MUTED}")
                width = max(len(k) for k, _ in rows) + 2
                for key, what in rows:
                    body += Text(f"{key:<{width}}", f"bold {ACCENT}") + Text(f"{what}\n", TEXT)
                columns.append(Static(body))
            yield Horizontal(*columns)
            yield Label("press a key" if self.leader else "esc closes", classes="muted")

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        self.dismiss(event.character or event.key if self.leader else "")


class Composer(TextArea):
    """The message box. Enter sends; shift+enter, alt+enter, ctrl+j or \\ then enter
    add a line; up and down walk earlier prompts from the first and last line."""

    BINDINGS = [Binding("ctrl+d", "eof", show=False),
                Binding("pageup", "app.scroll_log(-1)", show=False),
                Binding("pagedown", "app.scroll_log(1)", show=False)]

    class Submitted(Message):
        def __init__(self, text: str) -> None:
            super().__init__()
            self.text = text

    def __init__(self, **kw) -> None:
        super().__init__(soft_wrap=True, tab_behavior="focus", show_line_numbers=False,
                         highlight_cursor_line=False, compact=True, **kw)
        self.prompts: list[str] = []
        self.pos = -1

    @property
    def value(self) -> str:
        return self.text

    @value.setter
    def value(self, text: str) -> None:
        self.text = text
        self.move_cursor(self.document.end)

    def action_eof(self) -> None:
        if self.text:
            self.action_delete_right()
        else:
            self.app.action_ctrl_d()

    def recall(self, step: int) -> bool:
        if not self.prompts:
            return False
        self.pos = max(-1, min(len(self.prompts) - 1, self.pos + step))
        self.value = self.prompts[self.pos] if self.pos >= 0 else ""
        return True

    async def _on_key(self, event: events.Key) -> None:
        key, menu = event.key, self.app.menu_open()
        handled = True
        if menu and key in ("up", "down"):
            self.app.menu_move(-1 if key == "up" else 1)
        elif menu and key == "tab":
            self.app.menu_accept(submit=False)
        elif menu and key == "enter":
            self.app.menu_accept(submit=True)
        elif menu and key == "escape":
            self.app.menu_close()
        elif key in ("shift+enter", "alt+enter", "ctrl+j"):
            self.insert("\n")
        elif key == "enter":
            row, col = self.cursor_location
            line = self.document.get_line(row)
            if col and line[col - 1] == "\\":            # \ then enter: a new line
                self.replace("\n", (row, col - 1), (row, col))
            else:
                self.post_message(self.Submitted(self.text))
        elif key == "up" and self.cursor_location[0] == 0 and \
                (self.pos >= 0 or not self.text):
            handled = self.recall(1)
        elif key == "down" and self.pos >= 0 and \
                self.cursor_location[0] == self.document.line_count - 1:
            handled = self.recall(-1)
        elif event.character == "?" and not self.text:
            self.app.action_shortcuts()
        else:
            handled = False
        if handled:
            event.stop()
            event.prevent_default()
            return
        await super()._on_key(event)
