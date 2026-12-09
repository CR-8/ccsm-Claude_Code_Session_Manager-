"""The harness's look and its small widgets.

Black, hairline, monospace: bracketed stats and segmented meters, a warm red-to-yellow
ramp for usage, chips for tags and toggles, one accent. app.py composes these.

The gauge, line gauge, sparkline, eighth-step chart tops and table are ports of
terminui's widgets (github.com/ahmadawais/terminui, itself a port of ratatui), redrawn as
Rich text so they sit inside Textual widgets: same symbol sets, ccsm's palette.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from rich import box
from rich.table import Table
from rich.text import Text
from textual import events
from textual.binding import Binding
from textual.color import Color, ColorParseError
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import Input, Label, OptionList, Static, TextArea
from textual.widgets.option_list import Option

# --- palette and themes ---------------------------------------------------------

KEYS = ("bg", "surface", "panel", "raised", "line", "text", "muted", "faint", "accent", "ok",
        "warn", "err", "empty", "ramp")

# Built in. ember is the default; the others follow the references the design came from:
# greyscale panels, a green CRT, teal glass, a red workspace, a notebook, and paper.
THEMES = {
    "ember": dict(bg="#0a0a0a", surface="#0f0f0f", panel="#161616", raised="#1f1f1f",
                  line="#2a2a2a", text="#e8e6e3", muted="#8a8580", faint="#4a4642",
                  accent="#f0803c", ok="#5fd3a0", warn="#f5a742", err="#ff5c57",
                  empty="#2e2c2a",
                  ramp=("#d93a2b", "#ec5f2e", "#f0803c", "#f5a742", "#f7d26a")),
    "mono": dict(bg="#000000", surface="#0a0a0a", panel="#141414", raised="#1e1e1e",
                 line="#2b2b2b", text="#f2f2f2", muted="#8c8c8c", faint="#4d4d4d",
                 accent="#ffffff", ok="#d9d9d9", warn="#bfbfbf", err="#ff5c57",
                 empty="#262626",
                 ramp=("#ffffff", "#cccccc", "#999999", "#707070", "#4d4d4d")),
    "phosphor": dict(bg="#040904", surface="#071007", panel="#0b170b", raised="#112111",
                     line="#1c381c", text="#b8f5b8", muted="#5fa85f", faint="#2f5c2f",
                     accent="#39ff6a", ok="#39ff6a", warn="#e5ff5c", err="#ff5c5c",
                     empty="#143014",
                     ramp=("#0f6b2a", "#1f9e3f", "#39ff6a", "#9cff7a", "#e5ffb0")),
    "tide": dict(bg="#0b0f14", surface="#0f141a", panel="#151c24", raised="#1c2530",
                 line="#26323f", text="#e6edf3", muted="#8b98a5", faint="#45525f",
                 accent="#2dd4bf", ok="#2dd4bf", warn="#fbbf24", err="#f87171",
                 empty="#1f2a36",
                 ramp=("#1e3a8a", "#2563eb", "#0ea5e9", "#2dd4bf", "#a7f3d0")),
    "crimson": dict(bg="#0d0807", surface="#120b0a", panel="#1a0f0d", raised="#241412",
                    line="#3a1f1b", text="#f1e7e4", muted="#a08580", faint="#5a403b",
                    accent="#e5484d", ok="#6fcf97", warn="#f2c94c", err="#ff6b6b",
                    empty="#2a1715",
                    ramp=("#5c1a1b", "#8f2424", "#c93030", "#e5484d", "#f7a1a1")),
    "notebook": dict(bg="#191919", surface="#1f1f1f", panel="#252525", raised="#2f2f2f",
                     line="#373737", text="#e3e2e0", muted="#9b9a97", faint="#5a5a5a",
                     accent="#9a6dd7", ok="#4dab9a", warn="#dfab01", err="#e16259",
                     empty="#2f2f2f",
                     ramp=("#e16259", "#d9730d", "#dfab01", "#4dab9a", "#529cca")),
    "paper": dict(dark=False, bg="#f7f5f2", surface="#efece7", panel="#e8e4de",
                  raised="#dfdad2", line="#cfc8be", text="#1c1a17", muted="#6b645c",
                  faint="#a39b90", accent="#d9480f", ok="#2b8a3e", warn="#b8860b",
                  err="#c92a2a", empty="#ddd6cc",
                  ramp=("#c92a2a", "#e8590c", "#f08c00", "#f59f00", "#fab005")),
}


class Palette:
    """The colours every renderer reads at draw time. use() swaps them in place, so a
    theme change reaches everything without re-importing anything."""

    def __init__(self, **values) -> None:
        self.use("ember", values or THEMES["ember"])

    def use(self, name: str, values: dict) -> None:
        self.name, self.dark = name, values.get("dark", True)
        for key in KEYS:
            setattr(self, key, tuple(values[key]) if key == "ramp" else values[key])

    def values(self) -> dict:
        return {"dark": self.dark, **{k: list(getattr(self, k)) if k == "ramp" else
                                      getattr(self, k) for k in KEYS}}


C = Palette()


def textual_theme(name: str) -> Theme:
    """The Textual theme for the palette in use; CSS reads the extra colours as $c-*."""
    return Theme(name=name, dark=C.dark, primary=C.accent, secondary=C.ramp[3],
                 accent=C.accent, foreground=C.text, background=C.bg, surface=C.surface,
                 panel=C.panel, success=C.ok, warning=C.warn, error=C.err,
                 variables={"c-raised": C.raised, "c-line": C.line, "c-muted": C.muted,
                            "c-faint": C.faint, "c-empty": C.empty})


def themes_dir() -> Path:
    from .profiles import ccsm_home
    return ccsm_home() / "themes"


def custom_themes() -> list[str]:
    folder = themes_dir()
    return sorted(p.stem for p in folder.glob("*.json")) if folder.is_dir() else []


def theme_values(name: str) -> dict:
    """A built-in theme, or <ccsm home>/themes/<name>.json: any keys over a base theme.

    {"base": "ember", "accent": "#ff4fa3", "ramp": ["#...", ...]} - missing keys come from
    the base. Raises ValueError naming the key that is not a colour.
    """
    if name in THEMES and not (themes_dir() / f"{name}.json").exists():
        return dict(THEMES[name])
    try:
        raw = json.loads((themes_dir() / f"{name}.json").read_text("utf-8"))
    except OSError:
        raise ValueError(f"no theme '{name}' - built in: {', '.join(THEMES)}") from None
    except ValueError as exc:
        raise ValueError(f"themes/{name}.json is not valid JSON: {exc}") from None
    if not isinstance(raw, dict):
        raise ValueError(f"themes/{name}.json must be a JSON object")
    base = raw.get("base", "ember")
    values = dict(THEMES.get(base, THEMES["ember"]))
    for key, value in raw.items():
        if key in ("base", "name"):
            continue
        if key == "dark":
            values["dark"] = bool(value)
        elif key == "ramp":
            if not (isinstance(value, list) and len(value) == 5):
                raise ValueError("ramp must be a list of five colours")
            values["ramp"] = tuple(colour(v, "ramp") for v in value)
        elif key in KEYS:
            values[key] = colour(value, key)
        else:
            raise ValueError(f"unknown theme key '{key}' - keys: {', '.join(KEYS)}")
    return values


def colour(value, key: str = "colour") -> str:
    try:
        return Color.parse(str(value)).hex
    except ColorParseError:
        raise ValueError(f"{key}: '{value}' is not a colour (try #rrggbb)") from None


def save_theme(name: str, values: dict, base: str) -> Path:
    path = themes_dir() / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"base": base, **{k: list(v) if k == "ramp" else v for k, v in values.items()}}
    path.write_text(json.dumps(body, indent=2), "utf-8")
    return path


def swatch(values: dict) -> Text:
    """A strip of a theme's colours, for the picker."""
    out = Text()
    for key in ("bg", "panel", "line", "muted", "text", "accent"):
        out += Text("  ", f"on {values[key]}")
    out += Text(" ")
    for c in values["ramp"]:
        out += Text(" ", f"on {c}")
    return out


# One glyph and colour per agent, so a thread's agent reads at a glance.
GLYPHS = {"claude": ("✻", "#e8784a"), "codex": ("◎", "#b8b8b8"), "opencode": ("▣", "#f5a742"),
          "gemini": ("✦", "#8fb8ff"), "grok": ("✕", "#a8a8a8"), "freebuff": ("◆", "#5fd3a0")}


def glyph(agent_id: str) -> tuple[str, str]:
    return GLYPHS.get(agent_id, ("●", C.muted))


def spaced(word: str) -> str:
    return " ".join(word)


def chip(label: str, fg: str | None = None, bg: str | None = None) -> Text:
    return Text(f" {label} ", f"{fg or C.text} on {bg or C.raised}")


def bracket(label: str, value) -> Text:
    """[ label: value ] - a stat, the way a hardware panel prints one."""
    return Text("[ ", C.faint) + Text(f"{label}: ", C.muted) + Text(str(value), f"bold {C.text}") + \
        Text(" ]", C.faint)


def level(left: float) -> str:
    return C.text if left > 30 else C.warn if left > 10 else C.err


def meter(left: float, width: int = 20) -> Text:
    """A segmented bar of what is left: lit cells, then dark ones."""
    left = max(0.0, min(100.0, left))
    lit = round(left / 100 * width)
    return Text("▮" * lit, level(left)) + Text("▮" * (width - lit), C.empty)


# terminui's symbol sets
BARS = " ▁▂▃▄▅▆▇█"                           # bar.NINE_LEVELS: a cell in eighths, bottom up
PARTIAL = "▏▎▍▌▋▊▉"                          # a cell in eighths, left to right (1/8 .. 7/8)


def gauge(ratio: float, width: int, label: str = "", colour: str | None = None) -> Text:
    """terminui Gauge (unicode): full cells, an eighth-step edge, a centred label that
    flips colour where it crosses the fill."""
    colour = colour or C.text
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
            out += Text(label[x - start], f"bold {C.bg} on {colour}" if under
                        else f"bold {C.text} on {C.empty}")
        else:
            out += Text(ch, f"{colour} on {C.empty}")
    return out


def line_gauge(ratio: float, width: int, label: str = "", colour: str | None = None) -> Text:
    """terminui LineGauge: a label, then a thick line filled, a thin line left."""
    colour = colour or C.accent
    ratio = max(0.0, min(1.0, ratio))
    room = max(0, width - (len(label) + 1 if label else 0))
    lit = round(ratio * room)
    head = Text(f"{label} ", C.muted) if label else Text()
    return head + Text("━" * lit, colour) + Text("─" * (room - lit), C.faint)


def sparkline(data, width: int | None = None, colour: str | None = None,
              top: int = 8) -> Text:
    """terminui Sparkline: one row, each value a nine-level bar, scaled to the peak.
    `top` below 8 keeps the tallest bar off the row above, for lists packed tight."""
    colour = colour or C.accent
    values = list(data)[-width:] if width else list(data)
    peak = max(values, default=0)
    if not peak:
        return Text(" " * len(values))
    return Text("".join(BARS[max(1, round(v / peak * top))] if v else " " for v in values),
                colour)


def table(header: list, rows: list, title: str | None = None) -> Table:
    """terminui Table: a header row, column spacing, no outer frame, hairline rule."""
    out = Table(box=box.SIMPLE_HEAD, header_style=f"bold {C.muted}", border_style=C.line,
                pad_edge=False, padding=(0, 2, 0, 0), title=title, title_justify="left",
                title_style=f"bold {C.text}", expand=False)
    for name in header:
        out.add_column(name)
    for row in rows:
        out.add_row(*row)
    return out


# 3 x 5 pixel digits, drawn with half-blocks so they need nothing but block elements
FONT = {"0": "111101101101111", "1": "010110010010111", "2": "111001111100111",
        "3": "111001111001111", "4": "101101111001001", "5": "111100111001111",
        "6": "111100111101111", "7": "111001010010010", "8": "111101111101111",
        "9": "111101111001111", "%": "101001010100101", " ": "000000000000000"}


def bignum(text: str, colour: str | None = None) -> Text:
    """A number three rows tall, in pixels - like the pet, it renders in any font that
    has block elements."""
    colour = colour or C.text
    rows = [[] for _ in range(6)]                 # 5 pixel rows, padded to 6
    for ch in text:
        glyph = FONT.get(ch, FONT[" "])
        for y in range(5):
            rows[y] += [colour if b == "1" else None for b in glyph[y * 3:y * 3 + 3]] + [None]
        rows[5] += [None] * 4
    out = Text()
    for upper, lower in zip(rows[::2], rows[1::2]):
        for a, b in zip(upper, lower):
            out += Text("█", a) if a and b else Text("▀", a) if a else \
                Text("▄", b) if b else Text(" ")
        out += "\n"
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
                out += Text(ch, colours.get(name, C.accent))
            else:
                out += Text("·" if row == 0 else " ", C.faint)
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
    """A filterable list. With free_text, Enter on no match returns what was typed;
    with preview, each highlighted item is passed to it as the cursor moves."""

    BINDINGS = [Binding("escape", "dismiss('')", "cancel"),
                Binding("down", "move(1)", show=False), Binding("up", "move(-1)", show=False)]

    def __init__(self, title: str, items: list, free_text: bool = False, preview=None,
                 start: str | None = None) -> None:
        super().__init__()
        self.title_text, self.items, self.free_text = title, items, free_text
        self.preview, self.start = preview, start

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
            keys = [k for k, label in self.items if needle in f"{k} {label}".lower()]
            box.highlighted = keys.index(self.start) if self.start in keys else 0

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        if self.preview and event.option.id:
            self.preview(event.option.id)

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
                body = Text(f"{name.upper()}\n", f"bold {C.muted}")
                width = max(len(k) for k, _ in rows) + 2
                for key, what in rows:
                    body += Text(f"{key:<{width}}", f"bold {C.accent}") + Text(f"{what}\n", C.text)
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
