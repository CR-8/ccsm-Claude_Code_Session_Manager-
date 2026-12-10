"""Build ccsm/sprites.json from CC0 idle frames.

    python tools/build_sprites.py <folder of [pack_]name_idle_anim_f0..3.png>

Sources, both "Creative Commons Zero v1.0 Universal":
  0x72's DungeonTileset II, https://0x72.itch.io/dungeontileset-ii (no prefix, or dt2_)
  Pixel-boy & AAA's Ninja Adventure, https://pixel-boy.itch.io/ninja-adventure-asset-pack (ninja_)
Creatures already in sprites.json are kept, so packs can be added one folder at a time.
Each creature's one to four idle frames are cropped to the box they share, kept at their own
size, and stored as rows of palette indexes, so ccsm draws them with no image library.
Dev-time only: needs Pillow.
"""

import json
import re
import string
import sys
from pathlib import Path

from PIL import Image

DIGITS = string.digits + string.ascii_letters + "!#$%&()*+,-/:;<=>?@[]^_{|}~"


def main(folder: str) -> None:
    frames_dir = Path(folder)
    names = sorted({p.name.rsplit("_idle_anim_", 1)[0] for p in frames_dir.glob("*_idle_anim_f0.png")})
    target = Path(__file__).resolve().parents[1] / "ccsm" / "sprites.json"
    out = json.loads(target.read_text("utf-8"))["sprites"] if target.exists() else {}
    for name in names:
        files = [frames_dir / f"{name}_idle_anim_f{i}.png" for i in range(4)]
        images = [Image.open(f).convert("RGBA") for f in files if f.exists()]
        name = re.sub(r"^(dt2|ninja)_", "", name)
        boxes = [im.getbbox() for im in images]
        box = (min(b[0] for b in boxes), min(b[1] for b in boxes),
               max(b[2] for b in boxes), max(b[3] for b in boxes))
        palette, frames = [], []
        for im in images:
            crop = im.crop(box)
            rows = []
            for y in range(crop.height):
                row = ""
                for x in range(crop.width):
                    r, g, b, a = crop.getpixel((x, y))
                    if a < 128:
                        row += " "
                        continue
                    hexc = f"#{r:02x}{g:02x}{b:02x}"
                    if hexc not in palette:
                        palette.append(hexc)
                    row += DIGITS[palette.index(hexc)]
                rows.append(row)
            frames.append(rows)
        if len(palette) > len(DIGITS):
            raise SystemExit(f"{name}: {len(palette)} colours is more than {len(DIGITS)}")
        w, h = box[2] - box[0], box[3] - box[1]
        out[name] = {"w": w, "h": h, "scale": max(1, 32 // max(w, h)),
                     "palette": palette, "frames": frames}
    target.write_text(json.dumps({"source": "https://0x72.itch.io/dungeontileset-ii "
                                            "https://pixel-boy.itch.io/ninja-adventure-asset-pack",
                                  "license": "CC0-1.0", "author": "0x72; Pixel-boy & AAA",
                                  "digits": DIGITS, "sprites": out}, separators=(",", ":")),
                      "utf-8")
    print(f"{len(out)} sprites -> {target} ({target.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(sys.argv[1])
