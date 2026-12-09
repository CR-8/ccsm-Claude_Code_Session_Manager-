"""A small decision model: how hard to think, and how big a model, for one message.

Two softmax heads over the same features - effort (low, medium, high, xhigh, max) and
model tier (fast, balanced, strong, frontier) - with hashed word and word-pair features
plus the prompt's shape: its length and lines, code blocks, file paths, questions, how deep
the thread already is, and the agent. The weights (about 2.4 MB, decider.bin) come from
tools/train_decider.py, trained on a generated corpus of labelled coding requests; the
model runs here in plain Python. It learns from you: when you change the effort or model
right after it chose them, that correction is kept in <ccsm home>/decider-personal.json and
added on top of the shipped weights.
"""

from __future__ import annotations

import json
import math
import re
import struct
import zlib
from array import array
from dataclasses import dataclass, field
from pathlib import Path

EFFORTS = ("low", "medium", "high", "xhigh", "max")
TIERS = ("fast", "balanced", "strong", "frontier")
OUT = EFFORTS + TIERS
DIM = 1 << 16
MAGIC = b"CCSMDEC1"
WEIGHTS = Path(__file__).with_name("decider.bin")
PERSONAL_LIMIT = 20000          # features kept in the personal layer
TRACE = re.compile(r"Traceback|Exception|Error:|at [\w.$]+\(")


def features(prompt: str, turns: int = 0, agent: str = "") -> list[str]:
    """The names the model sees. Shared with the training script - change both or neither."""
    text = prompt.lower()
    toks = re.findall(r"[a-z][a-z0-9_+#]*", text)[:400]
    names = [f"w:{t}" for t in toks] + [f"b:{a}_{b}" for a, b in zip(toks, toks[1:])]
    paths = re.findall(r"[\w/.-]+\.[a-z]{1,5}\b", prompt)
    trace = bool(TRACE.search(prompt))
    names += [f"len:{min(12, len(prompt).bit_length())}",
              f"lines:{min(8, prompt.count(chr(10)).bit_length())}",
              f"code:{'```' in prompt}",
              f"trace:{trace}",
              f"files:{min(4, len(paths))}",
              f"ask:{prompt.strip().endswith('?')}",
              f"turns:{min(5, int(turns).bit_length())}",
              f"agent:{agent}", "bias"]
    return names


def index(name: str) -> int:
    return zlib.crc32(name.encode("utf-8")) & (DIM - 1)


def softmax(xs: list[float]) -> list[float]:
    top = max(xs)
    exps = [math.exp(x - top) for x in xs]
    total = sum(exps)
    return [e / total for e in exps]


@dataclass
class Decision:
    effort: str
    tier: str
    effort_p: list = field(default_factory=list)
    tier_p: list = field(default_factory=list)
    why: list = field(default_factory=list)     # the words that pushed hardest

    @property
    def sure(self) -> float:
        return max(self.effort_p) * max(self.tier_p)


class Model:
    def __init__(self, path: Path = WEIGHTS, personal: Path | None = None) -> None:
        raw = path.read_bytes()
        if raw[:8] != MAGIC:
            raise ValueError(f"{path} is not a ccsm decision model")
        dim, outs, meta_len = struct.unpack("<III", raw[8:20])
        self.meta = json.loads(raw[20:20 + meta_len])
        if dim != DIM or outs != len(OUT):
            raise ValueError(f"{path} was built for {dim} x {outs}, not {DIM} x {len(OUT)}")
        body = raw[20 + meta_len:]
        self.w = array("f")
        self.w.frombytes(body[:dim * outs * 4])
        self.b = array("f")
        self.b.frombytes(body[dim * outs * 4:dim * outs * 4 + outs * 4])
        self.personal_path = personal
        self.personal: dict = {}
        if personal and personal.exists():
            try:
                self.personal = {int(k): v for k, v in json.loads(personal.read_text("utf-8")).items()}
            except (OSError, ValueError):
                self.personal = {}

    def _scores(self, idxs: list[int]) -> list[float]:
        s = list(self.b)
        n = len(OUT)
        for i in idxs:
            base = i * n
            row = self.w[base:base + n]
            extra = self.personal.get(i)
            for k in range(n):
                s[k] += row[k] + (extra[k] if extra else 0.0)
        return s

    def predict(self, prompt: str, turns: int = 0, agent: str = "") -> Decision:
        names = features(prompt, turns, agent)
        idxs = [index(n) for n in names]
        s = self._scores(idxs)
        pe, pt = softmax(s[:len(EFFORTS)]), softmax(s[len(EFFORTS):])
        e, t = pe.index(max(pe)), pt.index(max(pt))
        # why: the words whose weight for the chosen effort is largest
        n = len(OUT)
        pushes = sorted(((self.w[i * n + e] + (self.personal.get(i, [0] * n)[e]), name)
                         for name, i in zip(names, idxs) if name[:2] in ("w:", "b:")),
                        reverse=True)
        why, seen = [], set()
        for weight, name in pushes:
            word = name[2:].replace("_", " ")
            if weight > 0.05 and word not in seen:
                why.append(word)
                seen.add(word)
            if len(why) == 3:
                break
        return Decision(EFFORTS[e], TIERS[t], pe, pt, why)

    def learn(self, prompt: str, turns: int = 0, agent: str = "", effort: str | None = None,
              tier: str | None = None, rate: float = 0.6) -> None:
        """One correction from you: nudge this prompt's features toward what you picked."""
        names = features(prompt, turns, agent)
        idxs = [index(n) for n in names]
        s = self._scores(idxs)
        grad = [0.0] * len(OUT)
        for head, labels, offset, wanted in ((EFFORTS, EFFORTS, 0, effort),
                                             (TIERS, TIERS, len(EFFORTS), tier)):
            if wanted not in labels:
                continue
            p = softmax(s[offset:offset + len(labels)])
            for k in range(len(labels)):
                grad[offset + k] = p[k] - (1.0 if labels[k] == wanted else 0.0)
        if not any(grad):
            return
        step = rate / math.sqrt(len(idxs))
        for i in idxs:
            row = self.personal.setdefault(i, [0.0] * len(OUT))
            for k in range(len(OUT)):
                row[k] -= step * grad[k]
        if len(self.personal) > PERSONAL_LIMIT:      # keep the strongest corrections
            ranked = sorted(self.personal.items(), key=lambda kv: -max(map(abs, kv[1])))
            self.personal = dict(ranked[:PERSONAL_LIMIT])
        if self.personal_path:
            self.personal_path.parent.mkdir(parents=True, exist_ok=True)
            self.personal_path.write_text(json.dumps({str(k): [round(x, 4) for x in v]
                                                      for k, v in self.personal.items()}),
                                          "utf-8")


_MODEL: dict = {}


def model() -> Model | None:
    """The shipped model plus your corrections, loaded once. None if the weights are missing."""
    if "m" not in _MODEL:
        from .profiles import ccsm_home
        try:
            _MODEL["m"] = Model(WEIGHTS, ccsm_home() / "decider-personal.json")
        except (OSError, ValueError):
            _MODEL["m"] = None
    return _MODEL["m"]


def save(path: Path, weights, bias, meta: dict) -> None:
    """Write a model file: magic, sizes, metadata JSON, float32 weights, float32 bias."""
    blob = json.dumps(meta).encode("utf-8")
    w = array("f", weights)
    b = array("f", bias)
    path.write_bytes(MAGIC + struct.pack("<III", DIM, len(OUT), len(blob)) + blob
                     + w.tobytes() + b.tobytes())
