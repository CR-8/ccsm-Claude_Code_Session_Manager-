"""Build ccsm/sprites.json from 0x72's DungeonTileset II idle frames (CC0).

    python tools/build_sprites.py <folder of *_idle_anim_f0..3.png>

Source: https://0x72.itch.io/dungeontileset-ii - "Creative Commons Zero v1.0 Universal".
Each creature's four idle frames are cropped to the box they share, kept at their own
size, and stored as rows of palette indexes, so ccsm draws them with no image library.
Dev-time only: needs Pillow.
"""

import json
import string
import sys
from pathlib import Path

from PIL import Image

DIGITS = string.digits + string.ascii_letters + "!#$%&()*+,-/:;<=>?@[]^_{|}~"


def main(folder: str) -> None:
    frames_dir = Path(folder)
    names = sorted({p.name.rsplit("_idle_anim_", 1)[0] for p in frames_dir.glob("*_idle_anim_f0.png")})
    out = {}
    for name in names:
        images = [Image.open(frames_dir / f"{name}_idle_anim_f{i}.png").convert("RGBA")
                  for i in range(4)]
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
    target = Path(__file__).resolve().parents[1] / "ccsm" / "sprites.json"
    target.write_text(json.dumps({"source": "https://0x72.itch.io/dungeontileset-ii",
                                  "license": "CC0-1.0", "author": "0x72",
                                  "digits": DIGITS, "sprites": out}, separators=(",", ":")),
                      "utf-8")
    print(f"{len(out)} sprites -> {target} ({target.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(sys.argv[1])
