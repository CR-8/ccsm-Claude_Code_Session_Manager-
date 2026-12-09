"""A pet hatched from your chat history.

Everything about it comes from what you have done in ccsm: the agent you talk to most
picks its species, the words you use most name it and seed its colour, when you work and
how often things break give it traits, and the first trait picks its hat. It is drawn in
pixels (two cells a pixel, or half-blocks when small), grows from the turns your agents
finish, gets hungry and sleepy as time passes, and answers when you feed, pat, play with
or talk to it. One pet per ccsm home, kept in pet.json.
"""

from __future__ import annotations

import colorsys
import hashlib
import json
import random
import re
import time
from collections import Counter

from rich.text import Text
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Static

from .credentials import _write_private
from .profiles import ccsm_home
from .ui import C, Ask, Chip, bracket, chip, line_gauge, meter

# Left halves, mirrored to 16 wide. ' ' empty, '#' body, '?' body or empty, '+' body or
# outline, 'E' eye, 'C' cheek - the random cells come from the pet's seed, so every
# history grows a slightly different silhouette of its species.
SPECIES = {
    "blob": ["        ", "      ??", "    ????", "   ?####", "  ?#####", "  ##E###",
             "  ##E###", " ?#C####", " ?######", " ?######", "  ?#####", "   ?????"],
    "cat": ["  #     ", "  ##    ", "  ###???", " ?######", " ?######", " ##E####",
            " ##E####", " #C#####", " ?######", "  ######", "  +####?", "  ++  ++"],
    "bot": ["       #", "       #", "  ######", "  ######", "  #E####", "  #E####",
            "  ######", "  ##+++#", "   #####", " ?######", "  ######", "   ## ##"],
    "ghost": ["        ", "     ###", "   #####", "  ######", "  #E####", "  #E####",
              " ?######", " ?#C####", " ?######", " ?######", " ?######", " ? ?? ??"],
}
EGG = ["        ", "     ###", "    ####", "   #####", "   #####", "  ######",
       "  ######", "  ######", "  ######", "   #####", "    ####", "        "]
PAD = 3                     # rows above the head, for a hat
SOUNDS = {"blob": "blorp", "cat": "mrrp", "bot": "beep boop", "ghost": "oooo~"}

# rows, first column - drawn just above the head; '.' is see-through
HATS = {"crown": (["y.yy.y", "yyyyyy", "yryyry"], 5),
        "horns": (["h......h", "hh....hh"], 4),
        "antenna": (["rr", "gg", "gg"], 7),
        "nightcap": (["......ww", "...bbbb.", "bbbbbbbb"], 4),
        "bow": (["pp..pp", ".pppp."], 5)}
HAT_COLOURS = {"y": "#f5c542", "r": "#e5484d", "h": "#efe7dc", "g": "#9aa0a6",
               "b": "#5b7bd5", "w": "#f4f4f4", "p": "#ff7eb6"}
HAT_FOR = {"shipper": "crown", "chaotic": "horns", "polyglot": "antenna",
           "night owl": "nightcap", "chatty": "bow"}
STOP = set("""this that with from have what your into about there their would could
should which when then than them they will just like make made only also more some other
been were does dont didnt cant wont here want need please file files code using used
thing things onto each every still very really after before while where these those
being same sure know think look take give work works lets okay yeah""".split())


# --- history -> pet -------------------------------------------------------------------

def history(threads) -> dict:
    """What a pet is made of: counts from every turn of every thread."""
    turns = [t for th in threads for t in th.turns]
    n = len(turns)
    words = Counter(w for t in turns for w in re.findall(r"[a-z][a-z'-]{3,}", t.prompt.lower())
                    if w not in STOP)
    agents = Counter(t.agent for t in turns)
    night = sum(1 for t in turns if not 5 <= time.localtime(t.started).tm_hour < 22)
    return {
        "threads": len(threads), "turns": n,
        "agents": dict(agents.most_common()),
        "words": [w for w, _ in words.most_common(6)],
        "night": night / n if n else 0.0,
        "errors": sum(t.status == "error" for t in turns),
        "shipped": sum(any(k == "diffstat" for k, _ in t.events) for t in turns),
        "full": sum(t.mode == "full" for t in turns),
        "plan": sum(t.mode == "plan" for t in turns),
        "avg_prompt": sum(len(t.prompt) for t in turns) / n if n else 0.0,
    }


def traits(h: dict) -> list[str]:
    n, out = max(1, h["turns"]), []
    if h["turns"] >= 4 and h["night"] >= 0.3:
        out.append("night owl")
    if h["shipped"] >= 5 and h["shipped"] >= 0.4 * n:
        out.append("shipper")
    if (h["errors"] >= 3 and h["errors"] >= 0.2 * n) or (h["full"] >= 3 and h["full"] >= 0.3 * n):
        out.append("chaotic")
    if len(h["agents"]) >= 3:
        out.append("polyglot")
    if h["avg_prompt"] >= 240:
        out.append("chatty")
    if h["plan"] >= 3:
        out.append("planner")
    return out or ["curious"]


def hatch(h: dict, now: float | None = None) -> dict:
    """A new pet for this history. The same history always hatches the same pet."""
    now = time.time() if now is None else now
    key = json.dumps([h["words"], sorted(h["agents"].items()), h["turns"]])
    seed = int(hashlib.sha256(key.encode()).hexdigest()[:12], 16)
    rnd = random.Random(seed)
    tr = traits(h)
    top = next(iter(h["agents"]), None)
    species = "ghost" if "night owl" in tr else {"codex": "bot", "claude": "cat"}.get(
        top, rnd.choice(sorted(SPECIES)))
    root = re.sub(r"[^a-z]", "", h["words"][0] if h["words"] else
                  rnd.choice(["pixel", "byte", "nibble", "glim", "patch"]))[:4]
    name = (root + rnd.choice(["o", "y", "ix", "bit", "let", "pip", "ling", "sy"])).capitalize()
    return {"version": 1, "name": name, "species": species, "seed": seed, "hue": rnd.random(),
            "traits": tr, "hat": next((HAT_FOR[t] for t in tr if t in HAT_FOR), None),
            "born": now, "from": {k: h[k] for k in ("threads", "turns", "words", "agents")},
            "xp": 0, "hunger": 30.0, "happiness": 70.0, "energy": 80.0, "updated": now}


# --- pixels ---------------------------------------------------------------------------

def _hex(hue: float, light: float, sat: float = 0.55) -> str:
    r, g, b = colorsys.hls_to_rgb(hue % 1.0, max(0.0, min(1.0, light)), sat)
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"


def _grid(mask: list, seed: int) -> list:
    """Mask -> 16-wide grid of kinds: 0 empty, 1 body, -1 outline, 2 eye, 3 cheek."""
    rnd = random.Random(seed)
    h, w = len(mask) + PAD, 16
    g = [[0] * w for _ in range(h)]
    for y, row in enumerate(mask):
        for x, ch in enumerate(row.ljust(8)[:8]):
            v = {" ": 0, "#": 1, "?": rnd.choice((0, 1)), "+": rnd.choice((1, -1)),
                 "E": 2, "C": 3}[ch]
            g[y + PAD][x] = g[y + PAD][w - 1 - x] = v
    for y in range(h):
        for x in range(w):
            if g[y][x] == 0 and any(0 <= y + dy < h and 0 <= x + dx < w and g[y + dy][x + dx] > 0
                                    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0))):
                g[y][x] = -1
    return g


def pixels(pet: dict, blink: bool = False) -> list:
    """The pet as rows of colours (None = see-through)."""
    g = _grid(SPECIES[pet["species"]], pet["seed"])
    hue, h = pet["hue"], len(g)
    top = next(y for y, row in enumerate(g) if any(v > 0 for v in row))
    eyes = {}
    for y, row in enumerate(g):
        for x, v in enumerate(row):
            if v == 2:
                eyes.setdefault(x, []).append(y)
    lowest = {x: max(ys) for x, ys in eyes.items()}
    out = []
    for y, row in enumerate(g):
        line = []
        for x, v in enumerate(row):
            shade = 0.72 - 0.28 * (y - top) / max(1, h - top) + (0.05 if x < 6 else 0)
            if v == 2 and blink and y != lowest[x]:
                v = 1
            line.append({0: None, 1: _hex(hue, shade), -1: _hex(hue, 0.24, 0.45),
                         2: "#161616", 3: "#ff8fa3"}[v])
        out.append(line)
    if pet.get("hat") in HATS:
        rows, col = HATS[pet["hat"]]
        for i, pattern in enumerate(rows):
            y = top - len(rows) + i
            for j, ch in enumerate(pattern):
                if ch != "." and 0 <= y < h:
                    out[y][col + j] = HAT_COLOURS[ch]
    return out


def egg(pet: dict, crack: bool = False) -> list:
    """The egg it hatches from: cream, spotted in the pet's colour."""
    g = _grid(EGG, pet["seed"])
    rnd = random.Random(pet["seed"] + 1)
    spots = {(rnd.randrange(PAD + 3, PAD + 10), rnd.randrange(4, 12)) for _ in range(6)}
    out = []
    for y, row in enumerate(g):
        line = []
        for x, v in enumerate(row):
            if v <= 0:
                line.append(_hex(0.11, 0.35, 0.2) if v == -1 else None)
            elif (y, x) in spots:
                line.append(_hex(pet["hue"], 0.6))
            else:
                line.append(_hex(0.11, 0.88 - 0.02 * (y - PAD), 0.45))
        out.append(line)
    if crack:
        y0 = PAD + 6
        for x in range(3, 13):
            y = y0 + (x % 2)
            if out[y][x]:
                out[y][x] = "#3a2f25"
    return out


def big(rows: list, indent: int = 0) -> Text:
    """Two cells a pixel - square in most terminal fonts."""
    out = Text()
    for row in rows:
        out += Text("  " * indent)
        for c in row:
            out += Text("██", c) if c else Text("  ")
        out += "\n"
    return out


def small(rows: list) -> Text:
    """Half-blocks: two pixel rows per text row."""
    if len(rows) % 2:
        rows = rows + [[None] * len(rows[0])]
    out = Text()
    for upper, lower in zip(rows[::2], rows[1::2]):
        for a, b in zip(upper, lower):
            if a and b:
                out += Text("▀", f"{a} on {b}")
            elif a:
                out += Text("▀", a)
            elif b:
                out += Text("▄", b)
            else:
                out += " "
        out += "\n"
    return out


# --- living -----------------------------------------------------------------------------

def level(xp: float) -> int:
    return 1 + int((xp / 40) ** 0.5)


def xp_for(lv: int) -> int:
    """XP at which `lv` is reached."""
    return 40 * (lv - 1) ** 2


def tick(pet: dict, now: float | None = None) -> None:
    """Time passes: hungrier, a little lonelier, rested."""
    now = time.time() if now is None else now
    hours = max(0.0, now - pet["updated"]) / 3600
    pet["hunger"] = min(100.0, pet["hunger"] + 3 * hours)
    lonely = 1.5 * hours * (2 if pet["hunger"] > 70 else 1)
    pet["happiness"] = max(0.0, pet["happiness"] - lonely)
    pet["energy"] = min(100.0, pet["energy"] + 10 * hours)
    pet["updated"] = now


def mood(pet: dict) -> str:
    if pet["hunger"] > 75:
        return "hungry"
    if pet["energy"] < 20:
        return "sleepy"
    if pet["happiness"] >= 75:
        return "happy"
    if pet["happiness"] < 30:
        return "grumpy"
    return "content"


FACES = {"happy": "^.^", "content": "o.o", "hungry": "o.O", "sleepy": "-.-", "grumpy": ">.<"}


def _clamp(pet: dict) -> None:
    for key in ("hunger", "happiness", "energy"):
        pet[key] = max(0.0, min(100.0, pet[key]))


def feed(pet: dict) -> tuple[str, str]:
    if pet["hunger"] < 10:
        pet["happiness"] -= 2
        _clamp(pet)
        return "I'm full. Maybe later.", "…"
    pet["hunger"] -= 35
    pet["happiness"] += 4
    pet["xp"] += 1
    _clamp(pet)
    return "nom nom nom", "· • ·"


def pat(pet: dict) -> tuple[str, str]:
    pet["happiness"] += 8
    pet["xp"] += 1
    _clamp(pet)
    return f"{SOUNDS[pet['species']]}!", "♥  ♥"


def play(pet: dict) -> tuple[str, str]:
    if pet["energy"] < 20:
        return "Too sleepy… zzz", "z z"
    pet["energy"] -= 18
    pet["happiness"] += 12
    pet["hunger"] += 6
    pet["xp"] += 3
    _clamp(pet)
    return "wheee!", "✦ ✧ ✦"


def on_turn(pet: dict, status: str, tokens: int) -> str | None:
    """A turn finished somewhere: experience, and a mood swing. Returns a level-up line."""
    before = level(pet["xp"])
    pet["xp"] += 4 + min(20, tokens // 2000)
    pet["happiness"] += 2 if status == "done" else -6 if status == "error" else 0
    pet["hunger"] += 1.5
    _clamp(pet)
    after = level(pet["xp"])
    return f"{pet['name']} grew to level {after}!" if after > before else None


def lines(pet: dict, h: dict, names: dict) -> list[str]:
    """Things it can say, from the history it was born of and how it feels now."""
    out = []
    if h["words"]:
        out.append(f"You say '{h['words'][0]}' a lot. It's my favourite word now.")
    top = next(iter(h["agents"]), None)
    if top:
        out.append(f"You and {names.get(top, top)} have done {h['agents'][top]} turns "
                   f"together. Should I be jealous?")
    if h["night"] >= 0.3:
        out.append("Coding after midnight again? I'll keep the lights on.")
    if h["errors"]:
        out.append(f"{h['errors']} turns ended in errors. We learn, we retry.")
    if h["shipped"]:
        out.append(f"We've changed files {h['shipped']} times. Ship it!")
    m = mood(pet)
    if m == "hungry":
        out.append("I could eat a whole context window.")
    if m == "sleepy":
        out.append("*yawns* …five more minutes.")
    lv = level(pet["xp"])
    out.append(f"I'm level {lv}. {xp_for(lv + 1) - int(pet['xp'])} more XP and I grow.")
    return out


def path():
    return ccsm_home() / "pet.json"


def load() -> dict | None:
    try:
        pet = json.loads(path().read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return pet if isinstance(pet, dict) and pet.get("species") in SPECIES else None


def save(pet: dict) -> None:
    _write_private(path(), json.dumps(pet))


# --- the pet screen ---------------------------------------------------------------------

class PetScreen(ModalScreen):
    """The pet, big and animated, with its stats and things to do with it."""

    BINDINGS = [Binding("escape", "dismiss", "close"), Binding("f", "feed", "feed"),
                Binding("p", "pat", "pat"), Binding("g", "play", "play"),
                Binding("t", "talk", "talk"), Binding("r", "rename", "rename"),
                Binding("h", "rehatch", "rehatch")]

    def __init__(self, pet: dict, h: dict, names: dict, hatching: bool = False) -> None:
        super().__init__()
        self.pet, self.h, self.names = pet, h, names
        self.frame, self.hatch_at = 0, (0 if hatching else None)
        self.fx, self.fx_left = "", 0

    def compose(self):
        with Vertical(classes="modal petbox"):
            with Horizontal():
                with Vertical(id="pet-left"):
                    yield Static(id="pet-fx")
                    yield Static(id="pet-sprite")
                yield Static(id="pet-info")
            yield Static(id="pet-say")
            with Horizontal(id="pet-actions"):
                for key, what in (("f", "feed"), ("p", "pat"), ("g", "play"), ("t", "talk"),
                                  ("r", "rename"), ("h", "rehatch"), ("esc", "close")):
                    yield Chip(Text(key, f"bold {C.accent}") + Text(f" {what}"),
                               action="screen.dismiss" if key == "esc" else f"screen.{what}")

    def on_mount(self) -> None:
        tick(self.pet)
        if self.hatch_at is None:
            self.say(lines(self.pet, self.h, self.names)[0])
        else:
            self.say("…something is moving in there.")
        self.draw()
        self.set_interval(0.3, self.animate)

    def say(self, text: str, fx: str = "") -> None:
        self.query_one("#pet-say", Static).update(
            Text(f"{self.pet['name']}: ", f"bold {C.accent}") + Text(text, C.text))
        if fx:
            self.fx, self.fx_left = fx, 6

    def animate(self) -> None:
        self.frame += 1
        if self.fx_left:
            self.fx_left -= 1
        self.draw_sprite()

    def draw_sprite(self) -> None:
        f = self.frame
        if self.hatch_at is not None and f - self.hatch_at < 14:
            n = f - self.hatch_at
            art = big(egg(self.pet, crack=n >= 9), indent=2 + (0, 1, 0, -1)[n % 4])
            if n == 13:
                self.hatch_at = None
                self.say(f"Hi! I'm {self.pet['name']}. I hatched from "
                         f"{self.h['turns']} turns of your chat history.", "✦ ✧ ✦ ✧")
            self.query_one("#pet-sprite", Static).update(art)
            return
        sleepy = mood(self.pet) == "sleepy"
        rows = pixels(self.pet, blink=sleepy or f % 14 == 0)
        bob = 0 if sleepy else (f // 2) % 2
        art = Text("\n" * bob) + big(rows, indent=2) + Text("\n" * (1 - bob))
        self.query_one("#pet-sprite", Static).update(art)
        fx = self.fx if self.fx_left else ("z  z" if sleepy else "")
        drift = " " * (10 + (f % 3) + (6 - self.fx_left))
        self.query_one("#pet-fx", Static).update(Text(drift + fx, C.accent))

    def draw(self) -> None:
        p = self.pet
        lv = level(p["xp"])
        m = mood(p)
        info = Text(" ".join(p["name"].upper()), f"bold {C.text}") + Text(f"   lv {lv}\n", C.accent)
        info += Text(f"{p['species']} · {m} {FACES[m]} · born "
                     f"{time.strftime('%b %d', time.localtime(p['born']))}\n\n", C.muted)
        for t in p["traits"]:
            info += chip(t, C.bg, C.accent) + Text(" ")
        info += Text("\n\n")
        for label, value in (("food", 100 - p["hunger"]), ("joy", p["happiness"]),
                             ("energy", p["energy"])):
            info += Text(f"{label:<7}", C.muted) + meter(value, 18) + Text(f" {value:3.0f}%\n",
                                                                            C.text)
        lo, hi = xp_for(lv), xp_for(lv + 1)
        info += line_gauge((p["xp"] - lo) / max(1, hi - lo), 26, "xp    ") + \
            Text(f" {int(p['xp'])}/{hi}\n\n", C.text)
        born = p.get("from", {})
        top = next(iter(born.get("agents", {})), None)
        info += bracket("hatched from", f"{born.get('turns', 0)} turns") + Text("\n")
        if born.get("words"):
            info += bracket("loves", born["words"][0]) + Text("  ")
        if top:
            info += bracket("friend", self.names.get(top, top))
        self.query_one("#pet-info", Static).update(info)
        self.draw_sprite()

    def act(self, result: tuple[str, str]) -> None:
        save(self.pet)
        self.say(*result)
        self.draw()

    def action_feed(self) -> None:
        self.act(feed(self.pet))

    def action_pat(self) -> None:
        self.act(pat(self.pet))

    def action_play(self) -> None:
        self.act(play(self.pet))

    def action_talk(self) -> None:
        self.say(random.choice(lines(self.pet, self.h, self.names)))

    def action_rename(self) -> None:
        def named(name: str) -> None:
            name = " ".join((name or "").split())[:16]
            if name:
                self.pet["name"] = name
                self.act(("…I like it.", "♥"))
        self.app.push_screen(Ask("Name your pet", self.pet["name"]), named)

    def action_rehatch(self) -> None:
        def answered(value: str) -> None:
            if (value or "").lower() == "hatch":
                self.pet.clear()
                self.pet.update(hatch(self.h))
                save(self.pet)
                self.hatch_at = self.frame
                self.say("…something is moving in there.")
                self.draw()
        self.app.push_screen(Ask(f"Type hatch to let {self.pet['name']} go and hatch a new pet "
                                 f"from your history as it is now"), answered)
