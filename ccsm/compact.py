"""Compact: a conversation squeezed to what the next agent needs, in three stages.

Built for one job - handing a thread to another agent, model or account - so what it
keeps is what continuing the work needs: your instructions, decisions, file paths,
names, numbers and errors, and the latest state. Every stage follows a published method:

A. Structure (near lossless). Paragraphs repeated across turns are dropped, keeping the
   latest copy, found with 64-bit SimHash fingerprints at Hamming distance <= 3 (Manku,
   Jain, Das Sarma, WWW 2007, on Charikar's simhash). Long code and logs keep their first
   and last lines and the lines that matter (definitions, errors); runs of tool calls
   collapse into one line per turn.

B. Information (lossy). Each word is scored by its self-information,
   I(x) = -log2 P(x | what came before) (Selective Context, Li et al., EMNLP 2023), under
   an adaptive bigram model with one-count smoothing,
   P(w|h) = (c(hw) + a P(w)) / (c(h) + a), a = g (n1(h) + b) (Chen & Goodman, ACL 1996),
   counting only what came earlier - so repeats score low and first mentions high. Words
   group into phrases (Selective Context found phrase units best). A budget controller
   gives your messages a fixed high share and your latest message all of its words, and
   shares the rest among replies and tool output (LLMLingua, Jiang et al., EMNLP 2023),
   more for the ones nearest your latest message, linearly by rank (LongLLMLingua's
   dynamic ratio). Each segment keeps its top phrases by score in their original order
   (LLMLingua-2's top-N rule, Pan et al. 2024), so nothing is reworded or invented. File
   paths, identifiers, numbers, URLs, error names and quoted code are always kept, but
   not in plain lines of code or logs, where nearly every word would qualify; those earn
   their place by score like any other words.

C. Storage (lossless). The compact text is DEFLATE-coded with a preset dictionary of
   transcript vocabulary (RFC 1950's FDICT), which helps most on short threads.
"""

from __future__ import annotations

import hashlib
import math
import re
import zlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field

# --- segments -------------------------------------------------------------------------


@dataclass
class Segment:
    turn: int
    role: str            # user, reply, tools, error, change
    text: str
    agent: str = ""
    kept: str = ""       # after compression
    ratio: float = 1.0   # the share of words it was allowed


def segments(thread) -> list[Segment]:
    """A thread as the segments compaction works on, in order."""
    out = []
    for i, turn in enumerate(thread.turns):
        out.append(Segment(i, "user", turn.prompt.strip(), turn.agent))
        reply = "".join(v for k, v in turn.events if k == "text").strip()
        if reply:
            out.append(Segment(i, "reply", reply, turn.agent))
        tools = [str(v) for k, v in turn.events if k == "tool"]
        if tools:
            out.append(Segment(i, "tools", collapse_tools(tools), turn.agent))
        for k, v in turn.events:
            if k == "error":
                out.append(Segment(i, "error", str(v).strip(), turn.agent))
        stat = [str(v) for k, v in turn.events if k == "diffstat"]
        if stat:
            out.append(Segment(i, "change", "changed " + ", ".join(stat), turn.agent))
    return [s for s in out if s.text]


def collapse_tools(tools: list[str]) -> str:
    """'Bash pytest -q', 'Bash pytest -q', 'Edit app.py' -> 'Bash pytest -q ×2; Edit app.py'."""
    counts = Counter(" ".join(t.split())[:120] for t in tools)
    return "; ".join(f"{t} ×{n}" if n > 1 else t for t, n in counts.items())


# --- stage A: structure -----------------------------------------------------------------

FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.S)
KEY_LINE = re.compile(r"\b(def|class|function|func|fn|interface|struct|export|import|"
                      r"return|raise|throw|Error|Exception|error|failed|FAIL|assert|TODO)\b")


def simhash(text: str, bits: int = 64) -> int:
    """Charikar's simhash over word 3-shingles: each shingle's hash votes on every bit."""
    words = re.findall(r"\w+", text.lower())
    grams = [" ".join(words[i:i + 3]) for i in range(max(1, len(words) - 2))] or [text]
    votes = [0] * bits
    for g in grams:
        h = int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "big")
        for b in range(bits):
            votes[b] += 1 if h >> b & 1 else -1
    return sum(1 << b for b in range(bits) if votes[b] > 0)


def near(a: int, b: int, k: int = 3) -> bool:
    return bin(a ^ b).count("1") <= k


def elide_block(body: str, head: int = 6, tail: int = 4) -> str:
    """A long code or log block: its first and last lines and the lines that matter."""
    lines = body.rstrip("\n").split("\n")
    if len(lines) <= head + tail + 2:
        return body
    middle = [ln for ln in lines[head:-tail] if KEY_LINE.search(ln)][:8]
    gone = len(lines) - head - tail - len(middle)
    return "\n".join(lines[:head] + middle + [f"… {gone} more lines …"] + lines[-tail:]) + "\n"


def structure(segs: list[Segment]) -> list[Segment]:
    """Stage A, in place: shorten long blocks, drop paragraphs repeated later on."""
    for s in segs:
        if s.role in ("reply", "error"):
            s.text = FENCE.sub(lambda m: m.group(0).replace(m.group(1), elide_block(m.group(1))),
                               s.text)
            if s.text.count("\n") > 30:          # a long log pasted without a fence
                s.text = elide_block(s.text, 10, 6)
    # newest first, so the latest copy of a repeated paragraph is the one kept
    seen: list[int] = []
    for s in reversed(segs):
        if s.role not in ("reply", "tools", "error"):
            continue
        kept = []
        for para in re.split(r"\n\s*\n", s.text):
            if len(para.split()) < 8:
                kept.append(para)
                continue
            fp = simhash(para)
            if any(near(fp, old) for old in seen):
                continue
            seen.append(fp)
            kept.append(para)
        s.text = "\n\n".join(kept).strip()
    return [s for s in segs if s.text]


# --- stage B: information -----------------------------------------------------------------

TOKEN = re.compile(r"```[\w+-]*|`[^`\n]{1,80}`|https?://\S+|[\w.]+\(\)|[\w$@#][\w'’./:\\@#$-]*|[^\w\s]")
# words that carry little on their own; they still score, but start low
STOP = set("""a an the and or but if then so of to in on at by for with from into onto as is
are was were be been being am do does did done have has had having it its this that these
those there here i you he she we they me him her us them my your our their what which who
whom whose when where why how all any both each few more most other some such no nor not
only own same than too very can will just should would could may might must shall also
about above after again against below between during before under over up down out off
once further while because until s t ll re ve d m let lets ok okay yes yeah please thanks
thank sure well now still even really quite actually basically""".split())
# a static prior: the rank of common words (Zipf), so the first "the" is no surprise
COMMON = ("the of and to a in is that for it as was with be on not he i this are or his by "
          "at from have an they which one you had her all were we there been if can more "
          "their when will would who so no she out up said what its about into than them "
          "only other new some could time these two may then do first any my now such like "
          "our over man me even most made after also did many before must through back years "
          "where much your way well down should because each just those people how too "
          "little state good very make world still own see men work long get here between "
          "both life being under never day same another know while last might us great old "
          "year off come since against go came right used take three use file code test "
          "run add fix change function return value error line set need want make sure "
          "check update using call class import def self none true false null data list "
          "string type name path config build").split()
ZIPF = {w: 1.0 / (r + 1) for r, w in enumerate(dict.fromkeys(COMMON))}
ZIPF_MASS = sum(ZIPF.values())
UNSEEN_VOCAB = 50_000          # the size the prior spreads its unseen mass over


# words that flip or bound what a sentence says: "do not touch" must never become "do touch"
NEGATION = set("not no nor never none nothing nobody neither without cannot unless except "
               "only".split())


def protected(tok: str) -> bool:
    """What an agent taking over must not lose: paths, names, numbers, code, errors, and
    the words that turn an instruction around."""
    return bool(tok.lower() in NEGATION or re.search(r"n['’]t$", tok, re.I)
                or tok.startswith("`") or tok.endswith("()") or re.search(r"\d", tok) or "/" in tok or "\\" in tok
                or tok.startswith(("http://", "https://"))
                or re.search(r"[a-z][A-Z]|_\w|\w\.\w|^[A-Z]{2,}\w*$", tok)
                or re.search(r"(Error|Exception)$", tok))


class AdaptiveLM:
    """A bigram model that learns as it reads (one-count smoothing, Chen & Goodman 1996):
    P(w|h) = (c(hw) + a P(w)) / (c(h) + a), a = g (n1(h) + b), down to a unigram model
    smoothed the same way onto a Zipf prior. `surprise` scores a word before learning it,
    so a score is conditioned only on what came before it."""

    def __init__(self, beta: float = 1.0, gamma: float = 1.0) -> None:
        self.beta, self.gamma = beta, gamma
        self.uni: Counter = Counter()
        self.total = 0
        self.uni_once = 0
        self.bi: dict = defaultdict(Counter)
        self.ctx: Counter = Counter()
        self.ctx_once: Counter = Counter()

    def prior(self, w: str) -> float:
        rest = 0.15       # mass for words the prior does not list
        return (1 - rest) * ZIPF[w] / ZIPF_MASS if w in ZIPF else rest / UNSEEN_VOCAB

    def p_uni(self, w: str) -> float:
        a = self.gamma * (self.uni_once + self.beta)
        return (self.uni[w] + a * self.prior(w)) / (self.total + a)

    def p(self, w: str, h: str | None) -> float:
        if h is None or self.ctx[h] == 0:
            return self.p_uni(w)
        a = self.gamma * (self.ctx_once[h] + self.beta)
        return (self.bi[h][w] + a * self.p_uni(w)) / (self.ctx[h] + a)

    def learn(self, w: str, h: str | None) -> None:
        c = self.uni[w]
        self.uni_once += 1 if c == 0 else (-1 if c == 1 else 0)
        self.uni[w] += 1
        self.total += 1
        if h is not None:
            c = self.bi[h][w]
            self.ctx_once[h] += 1 if c == 0 else (-1 if c == 1 else 0)
            self.bi[h][w] += 1
            self.ctx[h] += 1

    def surprise(self, w: str, h: str | None) -> float:
        bits = -math.log2(self.p(w, h))
        self.learn(w, h)
        return bits


@dataclass
class Unit:
    tokens: list
    info: float
    text: str = ""       # as written, spacing and all
    gap: bool = True     # whitespace before it where it was written
    sent: int = 0        # which sentence of its segment it belongs to
    line: int = 0        # and which line
    code: bool = False   # a plain line of code or log: it earns its place, never protected
    keep: bool = False


SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z`\"'(\[])")


def sentences(text: str) -> list[tuple]:
    """(line, sentence) pairs: prose split into sentences, code and logs line by line."""
    return [(n, s.strip()) for n, line in enumerate(text.split("\n"))
            for s in SENTENCE.split(line) if s.strip()]


def units(text: str, lm: AdaptiveLM, prev: list) -> list[Unit]:
    """Tokens scored by surprise and grouped into phrases, sentence by sentence: a run of
    up to four content words is one unit; a stop word or a mark is a unit of its own."""
    out: list[Unit] = []
    code, fence = set(), False          # lines inside a fence, bar the ones that matter
    for i, ln in enumerate(text.split("\n")):
        if ln.lstrip().startswith("```"):
            fence = not fence
        elif fence and not KEY_LINE.search(ln):
            code.add(i)
    for n, (line, sentence) in enumerate(sentences(text)):
        def unit(ms, info):
            a = ms[0].start()
            return Unit([m.group() for m in ms], info, sentence[a:ms[-1].end()],
                        a == 0 or sentence[a - 1].isspace(), n, line, line in code)
        run: list = []
        run_info = 0.0
        for m in TOKEN.finditer(sentence):
            tok = m.group()
            key = tok.lower().strip("`")
            bits = lm.surprise(key, prev[0])
            prev[0] = key
            if key in STOP or not re.match(r"[\w`$@#]", tok):
                if run:
                    out.append(unit(run, run_info))
                    run, run_info = [], 0.0
                out.append(unit([m], bits))
                continue
            run.append(m)
            run_info += bits
            if len(run) == 4:
                out.append(unit(run, run_info))
                run, run_info = [], 0.0
        if run:
            out.append(unit(run, run_info))
    return out


def select(us: list[Unit], ratio: float) -> str:
    """Keep the most informative units, in order, up to `ratio` of the words; protected
    ones always (LLMLingua-2: the top N = ratio x N words by score, order kept). What is
    kept keeps its own spacing and lines, and a sentence cut short keeps its last mark."""
    for u in us:
        u.keep = False
    n = sum(len(u.tokens) for u in us)
    budget = math.ceil(ratio * n)
    for u in us:
        if not u.code and any(protected(t) for t in u.tokens):
            u.keep = True
            budget -= len(u.tokens)
    for u in sorted((u for u in us if not u.keep), key=lambda u: -u.info / len(u.tokens) ** 0.5):
        if budget <= 0:
            break
        u.keep = True
        budget -= len(u.tokens)
    ends = {u.sent: (i, u.text[-1]) for i, u in enumerate(us)}   # each sentence's last unit
    out, p = "", None
    for i, u in enumerate(us):
        if not u.keep:
            continue
        if p is not None and u.sent != us[p].sent:
            out = close(out, p, us, ends) + ("\n" if u.line != us[p].line else " ")
        elif p is not None and (u.gap or p != i - 1) and u.text[0] not in ".,;:!?)]}":
            out += " "
        out += u.text
        p = i
    return "" if p is None else close(out, p, us, ends)


def close(out: str, p: int, us: list, ends: dict) -> str:
    """End a kept sentence with its own last mark when the words kept stop short of it."""
    i, mark = ends[us[p].sent]
    return out + mark if p != i and mark in ".!?:" and not out.endswith(mark) else out


# LLMLingua's budget controller: instructions near-whole, the latest question whole, the
# rest for the replies and tool output; their dynamic share by rank (LongLLMLingua eq. 5)
USER_RATIO = 0.85
SPREAD = 0.3          # LongLLMLingua's delta-tau: how far rank moves a segment's share
# The adaptive model's smoothing, tuned by cross-entropy on held-out generated threads
# (tools/bench_compact.py --tune), as Chen & Goodman tune theirs: 4.18 bits a word.
BETA, GAMMA = 0.25, 2.0


def similarity(a: set, b: set) -> float:
    """TextRank's sentence similarity: shared words over log |A| + log |B|."""
    if len(a) < 2 or len(b) < 2:
        return float(bool(a & b))
    return len(a & b) / (math.log(len(a)) + math.log(len(b)))


def words(text: str) -> set:
    return {w for w in re.findall(r"\w+", text.lower()) if w not in STOP and len(w) > 2}


@dataclass
class Compact:
    text: str
    segments: list = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0

    @property
    def ratio(self) -> float:
        return self.tokens_out / max(1, self.tokens_in)


def count(text: str) -> int:
    return len(TOKEN.findall(text))


def compact(thread_or_segments, ratio: float = 0.35, beta: float = BETA,
            gamma: float = GAMMA) -> Compact:
    """The whole pipeline: a thread (or its segments) to compact text at about `ratio`
    of its words."""
    segs = thread_or_segments if isinstance(thread_or_segments, list) else \
        segments(thread_or_segments)
    tokens_in = sum(count(s.text) for s in segs)
    segs = structure([Segment(s.turn, s.role, s.text, s.agent) for s in segs])
    if not segs:
        return Compact("", [], tokens_in, 0)
    budget = ratio * tokens_in
    last_user = max((i for i, s in enumerate(segs) if s.role == "user"), default=-1)
    fixed = {i: (1.0 if i == last_user else USER_RATIO if s.role == "user" else
                 0.9 if s.role in ("error", "change") else None)
             for i, s in enumerate(segs)}
    rest = [i for i, f in fixed.items() if f is None]
    lm = AdaptiveLM(beta, gamma)
    prev = [None]
    scored = [units(s.text, lm, prev) for s in segs]       # scores in reading order
    size = [sum(len(u.tokens) for u in us) for us in scored]
    fixed_cost = sum(fixed[i] * size[i] for i in fixed if fixed[i] is not None)
    rest_len = sum(size[i] for i in rest) or 1
    base = max(0.03, min(1.0, (budget - fixed_cost) / rest_len))
    # the rest, ranked by closeness to the latest ask, then by recency
    ask = words(segs[last_user].text) if last_user >= 0 else set()
    last_turn = max(1, segs[-1].turn)
    order = sorted(rest, key=lambda i: -(similarity(words(segs[i].text), ask)
                                         + 0.5 * segs[i].turn / last_turn))
    for _ in range(5):      # protected words overshoot a share: lower the base to fit
        share = dict(fixed)
        for r, i in enumerate(order):
            share[i] = max(0.02, min(1.0, (1 - 2 * r / max(1, len(order))) * SPREAD * base + base))
        for i, s in enumerate(segs):
            s.ratio = share[i]
            s.kept = s.text if s.ratio >= 0.999 else select(scored[i], s.ratio)
        out = sum(count(s.kept) for s in segs)
        if out <= budget * 1.03 or base <= 0.03:
            break
        base = max(0.03, base * budget / out)
    lines = [f"[{s.turn + 1} {label(s)}] {s.kept}" for s in segs if s.kept.strip()]
    text = "\n".join(lines)
    return Compact(text, segs, tokens_in, count(text))


def label(s: Segment) -> str:
    return {"user": "you", "reply": s.agent or "agent", "tools": "tools", "error": "error",
            "change": "changed"}[s.role]


# --- stage C: storage -----------------------------------------------------------------------

# The preset dictionary: strings transcripts repeat, the commonest last (DEFLATE reaches the
# end of the window most cheaply).
ZDICT = (" ".join(sorted(set(COMMON), key=len)) +
         " Traceback (most recent call last): File line in Error: Exception assert "
         "def class return import from self None True False function const let var async "
         "await export interface public private static void int str bool dict list "
         "tests/ src/ .py .ts .js .md .json .yaml .toml README pytest npm run git commit "
         "diff push pull branch main edited ran read wrote changed files +1 −1 "
         "[1 you] [1 agent] [1 tools] [1 changed] [1 error] ").encode("utf-8")


def pack(text: str) -> bytes:
    """Compact text to bytes: DEFLATE with the preset dictionary, one version byte first."""
    c = zlib.compressobj(9, zlib.DEFLATED, 15, 9, zlib.Z_DEFAULT_STRATEGY, zdict=ZDICT)
    return b"\x01" + c.compress(text.encode("utf-8")) + c.flush()


def unpack(blob: bytes) -> str:
    if not blob or blob[0] != 1:
        raise ValueError("not a ccsm compact blob")
    d = zlib.decompressobj(15, zdict=ZDICT)
    return (d.decompress(blob[1:]) + d.flush()).decode("utf-8")
