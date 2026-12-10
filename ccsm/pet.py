"""A pet hatched from how you use Claude Code (and ccsm).

The pets are CC0 pixel creatures from 0x72's DungeonTileset II
(https://0x72.itch.io/dungeontileset-ii) and Pixel-boy & AAA's Ninja Adventure
(https://pixel-boy.itch.io/ninja-adventure-asset-pack), with their own idle animations. Which one you get is a seeded draw from your
Claude Code use: how much you use it sets the odds of a rarer tier, and what you do -
working at night, running commands, editing files, leaning on the biggest models, hopping
between projects - tilts the draw toward creatures that suit it; one in sixteen comes out
shiny. Your ccsm threads add to the same profile and name it. It grows from the turns your
agents finish, gets hungry and sleepy as time passes, and answers when you feed, pat,
play with or talk to it. One pet per ccsm home, kept in pet.json.
"""

from __future__ import annotations

import colorsys
import hashlib
import importlib
import json
import random
import re
import time
from collections import Counter
from pathlib import Path

from rich.text import Text
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Static

from .credentials import _write_private
from .profiles import ccsm_home
from .ui import C, Ask, Chip, bracket, chip, line_gauge, meter

# Real pixels where the terminal can show them (Kitty graphics, Sixel) through the
# optional textual-image package; half-block text everywhere else. Its terminal query
# has to happen before the app starts, which importing it here does.
try:
    importlib.import_module("textual_image.renderable")
    from textual_image.widget import Image as PixelImage
except Exception:           # not installed, or a terminal it cannot ask
    PixelImage = None

EGG = ["        ", "     ###", "    ####", "   #####", "   #####", "  ######",
       "  ######", "  ######", "  ######", "   #####", "    ####", "        "]
PAD = 3                     # rows above the egg

_SHEET = json.loads(Path(__file__).with_name("sprites.json").read_text("utf-8"))
SPRITES = _SHEET["sprites"]
TIERS = {"common": ["goblin", "imp", "skelet", "zombie", "tiny_zombie", "ice_zombie",
                    "muddy", "swampy", "slug", "tiny_slug", "bat", "slime", "larva", "mouse",
                    "mushroom", "butterfly", "chicken", "frog", "cat", "dog", "pig", "cub",
                    "mole", "eye", "mollusc"],
         "uncommon": ["masked_orc", "orc_warrior", "orc_shaman", "wogol", "chort",
                      "necromancer", "pumpkin_dude", "dwarf_f", "dwarf_m", "doc", "axolotl",
                      "bamboo", "owl", "panda", "raccoon", "kappa", "snake", "spider", "octopus",
                      "cow", "donkey", "horse", "monkey", "parrot", "lantern", "heart", "flame",
                      "egg_boy", "eskimo"],
         "rare": ["elf_f", "elf_m", "lizard_f", "lizard_m", "knight_f", "knight_m",
                  "wizzard_f", "wizzard_m", "angel", "ninja", "samurai", "knight", "princess",
                  "robot", "master", "vampire", "skeleton", "spirit", "reptile", "beast", "bear",
                  "lion", "cyclops", "skull"],
         "legendary": ["ogre", "big_zombie", "big_demon", "dragon", "trex"]}
TIER_OF = {name: tier for tier, names in TIERS.items() for name in names}
# what you do -> who you get: each habit doubles the odds of the creatures that suit it
AFFINITY = {"night owl": {"zombie", "tiny_zombie", "ice_zombie", "skelet", "necromancer",
                          "big_zombie", "owl", "bat", "vampire", "spirit", "skull"},
            "terminal": {"goblin", "orc_warrior", "masked_orc", "ogre", "chort", "ninja", "robot"},
            "builder": {"knight_f", "knight_m", "lizard_f", "lizard_m", "wogol", "dwarf_f", "dwarf_m", "mole"},
            "big models": {"wizzard_f", "wizzard_m", "necromancer", "orc_shaman", "big_demon", "angel", "master", "dragon"},
            "quick models": {"imp", "goblin", "tiny_zombie", "swampy", "mouse", "slime"},
            "explorer": {"elf_f", "elf_m", "lizard_f", "lizard_m", "muddy", "frog", "parrot", "butterfly"}}
SOUNDS = {"zombie": "braaains", "skelet": "*rattle*", "imp": "hehehe", "goblin": "nyeh!",
          "orc": "WAAGH", "elf": "~la la~", "knight": "huzzah!", "wizzard": "*sparkle*",
          "lizard": "hssss", "demon": "*rumble*", "ogre": "OGRE HAPPY",
          "owl": "hoo hoo", "cat": "mrrow", "dog": "woof!", "cow": "moo", "pig": "oink",
          "frog": "ribbit", "robot": "beep boop", "dragon": "*roar*", "ninja": "...",
          "chicken": "bawk!", "slime": "*blorp*", "bat": "skree!"}
STOP = set("""this that with from have what your into about there their would could
should which when then than them they will just like make made only also more some other
been were does dont didnt cant wont here want need please file files code using used
thing things onto each every still very really after before while where these those
being same sure know think look take give work works lets okay yeah""".split())


TIER_COLOURS = {"common": "#9a9a9a", "uncommon": "#5fd3a0", "rare": "#6aa8ff",
                "legendary": "#f5c542"}


def label(pet: dict) -> str:
    """'wizzard_f' -> 'wizard', the way a person would say it."""
    name = re.sub(r"_[fm]$", "", pet["species"]).replace("wizzard", "wizard")
    return name.replace("_", " ")


def sound(species: str) -> str:
    return next((v for k, v in SOUNDS.items() if k in species), "mrrp")


# --- what you do ----------------------------------------------------------------------

def claude_usage(home=None, max_files: int = 150, max_lines: int = 60_000) -> dict:
    """Counts from Claude Code's own session logs (~/.claude/projects/*/*.jsonl): sessions,
    projects, replies, the models and tools used, and the hours of the day. Reads only."""
    import os
    base = Path(home or os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser()
    files = sorted((base / "projects").glob("*/*.jsonl"),
                   key=lambda f: f.stat().st_mtime, reverse=True)[:max_files]
    models, tools, hours = Counter(), Counter(), Counter()
    replies, seen = 0, 0
    for f in files:
        try:
            handle = f.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with handle:
            for line in handle:
                seen += 1
                if seen > max_lines:
                    break
                if '"assistant"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                msg = e.get("message") if isinstance(e, dict) else None
                if e.get("type") != "assistant" or not isinstance(msg, dict):
                    continue
                replies += 1
                model = msg.get("model") or ""
                if model and not model.startswith("<"):
                    models[re.sub(r"-\d.*$", "", model.replace("claude-", ""))] += 1
                for block in msg.get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        tools[str(block.get("name"))] += 1
                stamp = str(e.get("timestamp") or "")
                if len(stamp) >= 13 and stamp[11:13].isdigit():
                    hours[int(stamp[11:13])] += 1
    return {"sessions": len(files), "projects": len({f.parent for f in files}),
            "replies": replies, "models": dict(models.most_common()),
            "tools": dict(tools.most_common(12)), "hours": dict(hours)}


def history(threads) -> dict:
    """What a pet is made of from ccsm: counts from every turn of every thread."""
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


def traits(h: dict, usage: dict | None = None) -> list[str]:
    usage = usage or {}
    n, out = max(1, h["turns"]), []
    hours = usage.get("hours") or {}
    late = sum(v for k, v in hours.items() if not 5 <= int(k) < 22)
    if (h["turns"] >= 4 and h["night"] >= 0.3) or \
            (sum(hours.values()) >= 20 and late >= 0.3 * sum(hours.values())):
        out.append("night owl")
    tools = usage.get("tools") or {}
    total = sum(tools.values()) or 1
    if tools.get("Bash", 0) >= 0.35 * total and total >= 20:
        out.append("terminal")
    if sum(tools.get(k, 0) for k in ("Edit", "Write", "MultiEdit")) >= 0.35 * total and \
            total >= 20:
        out.append("builder")
    models = usage.get("models") or {}
    if models:
        top = max(models, key=models.get)
        if top.startswith(("opus", "fable")):
            out.append("big models")
        elif top.startswith("haiku"):
            out.append("quick models")
    if usage.get("projects", 0) >= 8:
        out.append("explorer")
    if h["shipped"] >= 5 and h["shipped"] >= 0.4 * n:
        out.append("shipper")
    if (h["errors"] >= 3 and h["errors"] >= 0.2 * n) or (h["full"] >= 3 and h["full"] >= 0.3 * n):
        out.append("chaotic")
    if len(h["agents"]) >= 3:
        out.append("polyglot")
    if h["avg_prompt"] >= 240:
        out.append("chatty")
    return out or ["curious"]


def tier_odds(volume: int) -> dict:
    """More use, better odds of a rare draw - never a sure thing."""
    for limit, odds in ((50, (70, 25, 5, 0)), (500, (45, 35, 17, 3)),
                        (5000, (25, 35, 30, 10))):
        if volume < limit:
            break
    else:
        odds = (15, 30, 35, 20)
    return dict(zip(TIERS, odds))


def hatch(h: dict, usage: dict | None = None, now: float | None = None) -> dict:
    """A pet drawn for this profile. The same use always draws the same pet."""
    now = time.time() if now is None else now
    usage = usage or {}
    key = json.dumps([h["words"], sorted(h["agents"].items()), h["turns"],
                      usage.get("sessions", 0), usage.get("replies", 0) // 100,
                      sorted((usage.get("models") or {}).items())[:3],
                      sorted((usage.get("tools") or {}).items())[:3]])
    seed = int(hashlib.sha256(key.encode()).hexdigest()[:12], 16)
    rnd = random.Random(seed)
    tr = traits(h, usage)
    volume = usage.get("replies", 0) + h["turns"] * 5
    odds = tier_odds(volume)
    tier = rnd.choices(list(odds), weights=list(odds.values()))[0]
    names = TIERS[tier]
    weights = [2 ** sum(name in AFFINITY.get(t, ()) for t in tr) for name in names]
    species = rnd.choices(names, weights=weights)[0]
    root = re.sub(r"[^a-z]", "", h["words"][0] if h["words"] else
                  rnd.choice(["pixel", "byte", "nibble", "glim", "patch"]))[:4]
    name = (root + rnd.choice(["o", "y", "ix", "bit", "let", "pip", "ling", "sy"])).capitalize()
    return {"version": 2, "name": name, "species": species, "tier": tier,
            "shiny": rnd.random() < 1 / 16, "seed": seed, "hue": rnd.random(), "traits": tr,
            "born": now, "from": {k: h[k] for k in ("threads", "turns", "words", "agents")}
            | {"claude replies": usage.get("replies", 0),
               "claude sessions": usage.get("sessions", 0)},
            "xp": 0, "hunger": 30.0, "happiness": 70.0, "energy": 80.0, "updated": now}


# --- pixels ---------------------------------------------------------------------------
#
# A sprite starts as a 16-wide grid of kinds (body, eye, cheek, hat), is doubled with
# Scale2x so its diagonals come out smooth rather than stepped, and is then lit at the
# doubled size: a one-pixel outline, light from the top left, shadow on the far edges, a
# belly patch, glints in the eyes, soft blush, a mouth for its mood, and a shadow on the
# ground that stays put while it hops. Drawn with half-blocks, one cell holds two
# pixels, so 32 x 32 pixels fill 32 x 16 cells.

EYE, CHEEK, BODY = 2, 3, 1


def _hex(hue: float, light: float, sat: float = 0.55) -> str:
    r, g, b = colorsys.hls_to_rgb(hue % 1.0, max(0.0, min(1.0, light)), max(0.0, min(1.0, sat)))
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"


def _mix(a: str, b: str, t: float) -> str:
    """a, moved t of the way to b."""
    pa, pb = (int(a[i:i + 2], 16) for i in (1, 3, 5)), (int(b[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(pa, pb))


def _grid(mask: list, seed: int, outline: bool = True) -> list:
    """Mask -> 16-wide grid of kinds: 0 empty, 1 body, -1 outline, 2 eye, 3 cheek."""
    rnd = random.Random(seed)
    h, w = len(mask) + PAD, 16
    g = [[0] * w for _ in range(h)]
    for y, row in enumerate(mask):
        for x, ch in enumerate(row.ljust(8)[:8]):
            v = {" ": 0, "#": 1, "?": rnd.choice((0, 1)), "+": rnd.choice((1, -1)),
                 "E": 2, "C": 3}[ch]
            g[y + PAD][x] = g[y + PAD][w - 1 - x] = v if outline or v != -1 else 0
    if outline:
        _outline(g)
    return g


def _outline(g: list, thick: int = 1) -> None:
    """Empty cells touching anything drawn become outline (-1), `thick` rings deep."""
    h, w = len(g), len(g[0])
    for ring in range(thick):
        solid = (0,) if ring else (0, -1)
        marks = [(y, x) for y in range(h) for x in range(w) if g[y][x] == 0 and any(
            0 <= y + dy < h and 0 <= x + dx < w and g[y + dy][x + dx] not in solid
            for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)))]
        for y, x in marks:
            g[y][x] = -1


def scale2x(g: list) -> list:
    """EPX / Scale2x: each cell becomes four, corners following matching neighbours."""
    h, w = len(g), len(g[0])
    out = [[0] * (w * 2) for _ in range(h * 2)]
    for y in range(h):
        for x in range(w):
            p = g[y][x]
            a = g[y - 1][x] if y else p
            b = g[y][x + 1] if x < w - 1 else p
            c = g[y][x - 1] if x else p
            d = g[y + 1][x] if y < h - 1 else p
            out[2 * y][2 * x] = a if c == a and c != d and a != b else p
            out[2 * y][2 * x + 1] = b if a == b and a != c and b != d else p
            out[2 * y + 1][2 * x] = c if d == c and d != b and c != a else p
            out[2 * y + 1][2 * x + 1] = d if b == d and b != a and d != c else p
    return out


def _scaled(base: list, size: int) -> list:
    """16-wide kinds doubled with Scale2x until `size` wide, plus ground below - square."""
    g = base
    while len(g[0]) < size:
        g = scale2x(g)
    return g + [[0] * size for _ in range(size - len(g))]


_FRAMES: dict = {}


def _shiny(colour: str) -> str:
    """A shiny's colours: the same light and depth, the hue turned half way round."""
    r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, sat = colorsys.rgb_to_hls(r, g, b)
    r, g, b = colorsys.hls_to_rgb((h + 0.5) % 1.0, l, sat)
    return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"


def pixels(pet: dict, frame: int = 0, lift: int = 0, size: int = 32) -> list:
    """One frame of the pet as a size x size grid of colours (None = see-through):
    the sprite at a whole-number scale, standing on the ground with its shadow; `lift`
    raises it (in 32-grid pixels) and shrinks the shadow."""
    key = (pet["species"], pet.get("shiny"), frame % 4, lift, size, C.bg, C.text)
    if key not in _FRAMES:
        if len(_FRAMES) > 96:
            _FRAMES.clear()
        _FRAMES[key] = _draw(pet, frame % 4, lift, size)
    return _FRAMES[key]


def _draw(pet: dict, frame: int, lift: int, size: int) -> list:
    sheet = SPRITES[pet["species"]]
    k = max(1, size // 32)
    scale = sheet["scale"] * k
    palette = [_shiny(c) for c in sheet["palette"]] if pet.get("shiny") else sheet["palette"]
    digits = _SHEET["digits"]
    rows = sheet["frames"][frame % len(sheet["frames"])]
    w, h = sheet["w"] * scale, sheet["h"] * scale
    ground = size - 2 * k                              # feet here, shadow below
    top, left = ground - h - lift * k, (size - w) // 2
    out = [[None] * size for _ in range(size)]
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch == " ":
                continue
            colour = palette[digits.index(ch)]
            for dy in range(scale):
                for dx in range(scale):
                    yy, xx = top + y * scale + dy, left + x * scale + dx
                    if 0 <= yy < size and 0 <= xx < size:
                        out[yy][xx] = colour
    half = max(2, w * (35 if lift else 45) // 100)
    shade = _mix(C.bg, C.text, 0.16)
    for yy in range(ground + k // 2, min(size, ground + k // 2 + max(1, k // 2))):
        for xx in range(size // 2 - half, size // 2 + half):
            if 0 <= xx < size and out[yy][xx] is None:
                out[yy][xx] = shade
    return out


def egg(pet: dict, crack: bool = False, tilt: int = 0, size: int = 32) -> list:
    """The egg it hatches from: cream, spotted in the pet's colour, lit like the pet."""
    key = ("egg", pet["seed"], pet["hue"], crack, tilt, size, C.bg, C.text)
    if key not in _FRAMES:
        _FRAMES[key] = _egg(pet, crack, tilt, size)
    return _FRAMES[key]


def _egg(pet: dict, crack: bool, tilt: int, size: int) -> list:
    k = max(1, size // 32)
    base = _grid(EGG, pet["seed"], outline=False)
    rnd = random.Random(pet["seed"] + 1)
    for _ in range(6):
        y, x = rnd.randrange(PAD + 3, PAD + 10), rnd.randrange(4, 12)
        if base[y][x] == BODY:
            base[y][x] = CHEEK                              # a spot
    g = _scaled(base, size)
    if tilt:
        t = tilt * k
        g = [row[t:] + [0] * t if t > 0 else [0] * -t + row[:t] for row in g]
    _outline(g, thick=max(1, k // 2))
    h, w = len(g), len(g[0])
    drawn = [y for y, row in enumerate(g) if any(v > 0 for v in row)]
    top, bottom = drawn[0], drawn[-1]
    near = range(1, k + 1)

    def open_(y, x):
        return not (0 <= y < h and 0 <= x < w) or g[y][x] in (0, -1)

    out = [[None] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            v = g[y][x]
            if v == -1:
                out[y][x] = _hex(0.11, 0.3, 0.2)
            elif v:
                light = 0.9 - 0.18 * (y - top) / max(1, bottom - top)
                if any(open_(y - d, x) or open_(y, x - d) for d in near):
                    light += 0.05
                elif any(open_(y, x + d) for d in near):
                    light -= 0.08
                out[y][x] = _hex(pet["hue"], 0.62, 0.55) if v == CHEEK else \
                    _hex(0.11, light, 0.45)
    if crack:
        y0 = top + (bottom - top) // 2
        for x in range(6 * k, 26 * k):
            y = y0 + (0, -1, 0, 1)[(x // k) % 4] * k
            for yy in range(y, y + k):
                if out[yy][x] and g[yy][x] != -1:
                    out[yy][x] = "#3a2f25"
    shade = _mix(C.bg, C.text, 0.16)
    for y in range(min(h - 1, bottom + 2 * k), min(h, bottom + 2 * k + max(1, k // 2))):
        for x in range(w // 2 - 9 * k, w // 2 + 9 * k):
            if out[y][x] is None:
                out[y][x] = shade
    return out


def sprite(widget_id: str):
    """A widget the pet can be drawn into: an image when real pixels are possible."""
    return PixelImage(id=widget_id) if PixelImage else Static(id=widget_id)


def size_for(widget) -> int:
    return 128 if PixelImage and isinstance(widget, PixelImage) else 32


def show(widget, rows: list, indent: int = 0) -> None:
    if PixelImage and isinstance(widget, PixelImage):
        widget.image = image(rows)
    else:
        widget.update(render(rows, indent))


def image(rows: list):
    """The grid as a Pillow image, for terminals that can show real pixels."""
    from PIL import Image
    img = Image.new("RGBA", (len(rows[0]), len(rows)), (0, 0, 0, 0))
    img.putdata([(int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16), 255) if c else (0, 0, 0, 0)
                 for row in rows for c in row])
    return img


def render(rows: list, indent: int = 0) -> Text:
    """Half-blocks: each cell holds two pixels, one over the other."""
    if len(rows) % 2:
        rows = rows + [[None] * len(rows[0])]
    out = Text()
    for upper, lower in zip(rows[::2], rows[1::2]):
        out += " " * max(0, indent)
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
    return f"{sound(pet['species'])}!", "♥  ♥"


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
    if not isinstance(pet, dict) or "species" not in pet:
        return None
    if pet["species"] not in SPRITES or "hat" in pet:  # from before the sprites: same name,
        names = sorted(SPRITES)              # same level, one of the creatures now
        pet["species"] = names[int(pet.get("seed", 0)) % len(names)]
        pet["tier"] = TIER_OF[pet["species"]]
        pet.pop("hat", None)
    return pet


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
                    yield sprite("pet-sprite")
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
            widget = self.query_one("#pet-sprite")
            show(widget, egg(self.pet, crack=n >= 9, tilt=(0, 1, 0, -1)[n % 4],
                             size=size_for(widget)), indent=3)
            if n == 13:
                self.hatch_at = None
                born = self.pet.get("from", {})
                self.say(f"Hi! I'm {self.pet['name']}, a {TIER_OF.get(self.pet['species'])} "
                         f"{label(self.pet)}. I hatched from {born.get('claude replies', 0)} "
                         f"Claude Code replies and {born.get('turns', 0)} ccsm turns.",
                         "✦ ✧ ✦ ✧")
                self.draw()
            return
        sleepy = mood(self.pet) == "sleepy"
        hop = (0, 1, 2, 1)[f % 4] if self.fx_left and not sleepy else 0
        widget = self.query_one("#pet-sprite")
        show(widget, pixels(self.pet, frame=0 if sleepy else f, lift=hop,
                            size=size_for(widget)), indent=3)
        fx = self.fx if self.fx_left else ("z  z" if sleepy else "")
        drift = " " * (10 + (f % 3) + (6 - self.fx_left))
        self.query_one("#pet-fx", Static).update(Text(drift + fx, C.accent))

    def draw(self) -> None:
        p = self.pet
        lv = level(p["xp"])
        m = mood(p)
        info = Text(" ".join(p["name"].upper()), f"bold {C.text}") + Text(f"   lv {lv}\n", C.accent)
        info += Text(f"{label(p)} · {m} {FACES[m]} · born "
                     f"{time.strftime('%b %d', time.localtime(p['born']))}\n\n", C.muted)
        tier = p.get("tier") or TIER_OF.get(p["species"], "common")
        info += chip(tier, C.bg, TIER_COLOURS[tier]) + Text(" ")
        if p.get("shiny"):
            info += chip("✦ shiny", C.bg, "#f5c542") + Text(" ")
        for t in p["traits"]:
            info += chip(t, C.bg, C.accent) + Text(" ")
        info += Text("\n\n")
        for what, value in (("food", 100 - p["hunger"]), ("joy", p["happiness"]),
                            ("energy", p["energy"])):
            info += Text(f"{what:<7}", C.muted) + meter(value, 18) + Text(f" {value:3.0f}%\n",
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
                self.pet.update(hatch(self.h, claude_usage()))
                save(self.pet)
                self.hatch_at = self.frame
                self.say("…something is moving in there.")
                self.draw()
        self.app.push_screen(Ask(f"Type hatch to let {self.pet['name']} go and hatch a new pet "
                                 f"from your history as it is now"), answered)
