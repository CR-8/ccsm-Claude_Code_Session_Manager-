"""Benchmark ccsm's compaction against simple baselines, on threads with planted facts.

    python tools/bench_compact.py              # the table, on 60 generated threads
    python tools/bench_compact.py --tune       # also tune the LM's beta and gamma

Each generated thread is a coding task as agents actually run one: a goal and
constraints from you, then turns of chatty replies, repeated test runs, long logs and
code, plans restated almost word for word - and, scattered through it, the facts the
next agent needs: file paths, names, numbers, errors, your constraints, the agent's
decisions and its next step. A method is scored on how many of those facts survive at
the same budget of words. Nothing here reads your own threads.
"""

from __future__ import annotations

import random
import re
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ccsm import compact as cp  # noqa: E402
from ccsm.threads import Thread, Turn  # noqa: E402

SCENARIOS = [
    dict(goal="Add a CSV export to the reports page",
         paths=["src/reports/export.py", "tests/test_export.py", "src/reports/views.py"],
         names=["ReportService.stream_rows", "export_csv", "MAX_BATCH"],
         numbers=["500", "200MB"],
         constraint="keep it compatible with Python 3.9 and never load all rows into memory",
         decision="use csv.writer over a generator so rows stream in batches of MAX_BATCH",
         error="TypeError: 'NoneType' object is not iterable in export_csv",
         next="add pagination to the API and a test for empty reports"),
    dict(goal="Move authentication from server sessions to JWT",
         paths=["auth/middleware.ts", "auth/tokens.ts", "test/auth.spec.ts"],
         names=["verifyToken", "SESSION_COOKIE", "refreshTokens"],
         numbers=["15m", "7d"],
         constraint="old sessions must keep working until they expire",
         decision="issue access tokens for 15m and refresh tokens for 7d, checked in verifyToken",
         error="JsonWebTokenError: invalid signature in verifyToken",
         next="rotate refreshTokens on use and add a revocation list"),
    dict(goal="Fix the flaky checkout test",
         paths=["shop/checkout.py", "tests/test_checkout.py", "shop/payments/client.py"],
         names=["PaymentClient.charge", "retry_after", "CHECKOUT_TIMEOUT"],
         numbers=["3", "2.5s"],
         constraint="do not mock the payment client in the integration tests",
         decision="wait on the order event instead of sleeping, with CHECKOUT_TIMEOUT 2.5s",
         error="AssertionError: expected status PAID, got PENDING",
         next="run the suite 50 times in CI to confirm the flake is gone"),
    dict(goal="Speed up the dashboard query",
         paths=["api/dashboard.go", "db/migrations/0042_add_index.sql", "api/dashboard_test.go"],
         names=["LoadDashboard", "idx_events_user_created", "cacheTTL"],
         numbers=["1800ms", "120ms"],
         constraint="no schema change may lock the events table",
         decision="add idx_events_user_created concurrently and cache LoadDashboard for cacheTTL",
         error="ERROR: canceling statement due to statement timeout",
         next="watch p95 latency for a day before removing the old query path"),
    dict(goal="Port the parser to the new stream format",
         paths=["parser/stream.rs", "parser/legacy.rs", "tests/stream_fixtures.rs"],
         names=["StreamDecoder::next_frame", "FrameKind", "BUF_CAP"],
         numbers=["64KiB", "0x7f"],
         constraint="keep the legacy format readable for one more release",
         decision="decode frames lazily in StreamDecoder::next_frame with a BUF_CAP of 64KiB",
         error="thread 'main' panicked at 'index out of bounds' in next_frame",
         next="fuzz the decoder with the corrupted fixtures"),
]
CHATTER = [
    "Great question! Let me take a look at the codebase to understand how this works.",
    "I'll start by exploring the relevant files to get a sense of the structure.",
    "Here's a summary of what I found after reviewing the code carefully.",
    "This should work well, but let me double check a few things before moving on.",
    "I've made the changes and everything looks good from my side.",
    "Let me know if you'd like me to adjust anything or take a different approach.",
    "That makes sense. I'll keep that in mind as I continue with the implementation.",
    "Now let me run the tests to make sure nothing else is broken.",
]


def log_block(rnd: random.Random, n: int) -> str:
    lines = [f"tests/test_mod_{i}.py::test_case_{i} PASSED" for i in range(n)]
    lines.insert(rnd.randrange(n), "collected 412 items")
    return "```\n" + "\n".join(lines) + "\n```"


def code_block(rnd: random.Random, name: str, n: int) -> str:
    body = [f"def {name.split('.')[-1].lower()}_{i}(x):" if i % 6 == 0 else f"    y = x + {i}"
            for i in range(n)]
    return "```python\n" + "\n".join(body) + "\n```"


def thread(seed: int, turns: int | None = None):
    """One generated thread and the facts planted in it: (thread, {kind: [strings]})."""
    rnd = random.Random(seed)
    sc = rnd.choice(SCENARIOS)
    n = turns or rnd.randint(8, 30)
    t = Thread(id=f"bench{seed}", project="/p", agent="claude")
    facts = {"path": list(sc["paths"]), "name": list(sc["names"]), "number": list(sc["numbers"]),
             "constraint": [sc["constraint"]], "decision": [sc["decision"]],
             "error": [sc["error"]], "next": [sc["next"]]}
    plan = (f"My plan: first read {sc['paths'][0]}, then change {sc['names'][0]}, then update "
            f"the tests in {sc['paths'][1]}, and finally run the whole suite to confirm it.")
    when = {"decision": rnd.randint(1, max(1, n // 3)), "error": rnd.randint(n // 3, max(n // 3, 2 * n // 3)),
            "constraint2": rnd.randint(1, n - 1), "next": n - 1}
    for i in range(n):
        if i == 0:
            prompt = f"{sc['goal']}. Please {sc['constraint']}."
        elif i == when["constraint2"]:
            prompt = f"Also remember: {sc['constraint']}. Carry on."
        elif i == n - 1:
            prompt = "Where are we? Summarise and tell me what's next."
        else:
            prompt = rnd.choice(["continue", "ok go on", "looks good, keep going",
                                 "can you check the tests too?", "what about edge cases?",
                                 f"take a look at {rnd.choice(sc['paths'])}"])
        turn = Turn(prompt, "claude")
        reply = [rnd.choice(CHATTER)]
        if i % 4 == 1:
            reply.append(plan)                         # restated, almost word for word
        if i == when["decision"]:
            reply.append(f"I decided to {sc['decision']}.")
        if rnd.random() < 0.5:
            reply.append(f"I updated {rnd.choice(sc['paths'])} and {rnd.choice(sc['names'])} "
                         f"accordingly.")
        if rnd.random() < 0.35:
            reply.append(code_block(rnd, rnd.choice(sc["names"]), rnd.randint(15, 40)))
        if i == when["error"]:
            reply.append(f"The tests failed with:\n```\n{sc['error']}\n```\nI'll fix that next.")
        if rnd.random() < 0.3:
            reply.append(f"The limit is {rnd.choice(sc['numbers'])}, so we stay within budget.")
        if i == n - 1:
            reply.append(f"Next step: {sc['next']}.")
        reply += rnd.sample(CHATTER, 2)
        turn.events.append(["text", "\n\n".join(reply)])
        for _ in range(rnd.randint(1, 4)):
            turn.events.append(["tool", rnd.choice([
                "Bash pytest -q", "Bash git status", f"Read {rnd.choice(sc['paths'])}",
                f"Edit {rnd.choice(sc['paths'])}", "Grep TODO"])])
        if rnd.random() < 0.4:
            turn.events.append(["text", "\n\n" + log_block(rnd, rnd.randint(30, 90))])
        if i == when["error"]:
            turn.events.append(["error", sc["error"]])
        if rnd.random() < 0.3:
            turn.events.append(["diffstat", f"{rnd.randint(1, 3)} files +{rnd.randint(2, 60)} "
                                            f"−{rnd.randint(0, 20)}"])
        t.turns.append(turn)
    return t, facts


KEY = re.compile(r"[\w./:\\-]+")


def kept(fact: str, text: str) -> float:
    """How much of a fact survives: the share of its key words found in the text."""
    keys = [k for k in KEY.findall(fact) if len(k) > 3 and k.lower() not in cp.STOP]
    if not keys:
        return 1.0
    low = text.lower()
    return sum(k.lower() in low for k in keys) / len(keys)


def flat(t) -> str:
    """The thread as plain text, the way a transcript hand-off sends it."""
    parts = []
    for turn in t.turns:
        reply = "".join(v for k, v in turn.events if k == "text")
        tools = "; ".join(v for k, v in turn.events if k == "tool")
        errors = " ".join(v for k, v in turn.events if k == "error")
        parts.append(f"You: {turn.prompt}\nAgent: {reply}\nTools: {tools}\n{errors}")
    return "\n\n".join(parts)


def join(tokens: list) -> str:
    """Tokens back into text, for the baselines, which keep no spacing."""
    out = ""
    for t in tokens:
        if out and not re.match(r"[.,;:!?)\]}%]", t) and not out.endswith(("(", "[", "{", "/")):
            out += " "
        out += t
    return out


def by_tokens(text: str, n: int, where: str, rnd: random.Random) -> str:
    toks = cp.TOKEN.findall(text)
    if len(toks) <= n:
        return text
    if where == "tail":
        return join(toks[-n:])
    if where == "head+tail":
        return join(toks[: n // 3] + toks[-(n - n // 3):])
    keep = sorted(rnd.sample(range(len(toks)), n))
    return join([toks[i] for i in keep])


def selective_only(t, ratio: float) -> str:
    """Selective Context alone: the same scores, one ratio everywhere, no structure,
    budget controller or protected words."""
    lm = cp.AdaptiveLM()
    prev = [None]
    out = []
    for s in cp.segments(t):
        us = cp.units(s.text, lm, prev)
        n = sum(len(u.tokens) for u in us)
        budget = ratio * n
        for u in sorted(us, key=lambda u: -u.info / len(u.tokens) ** 0.5):
            if budget <= 0:
                break
            u.keep = True
            budget -= len(u.tokens)
        out.append(join([tok for u in us if u.keep for tok in u.tokens]))
    return "\n".join(out)


KINDS = ["path", "name", "number", "error", "constraint", "decision", "next"]


def score(text: str, facts: dict, last_ask: str, original: str) -> dict:
    """The share of each kind of fact kept, counting only facts the thread really has."""
    row = {}
    for k in KINDS:
        there = [f for f in facts[k] if kept(f, original) == 1.0]
        row[k] = sum(kept(f, text) for f in there) / len(there) if there else 1.0
    row["latest ask"] = float(last_ask.lower() in text.lower())
    return row


def run(seeds, ratio: float = 0.3, beta: float = cp.BETA, gamma: float = cp.GAMMA) -> dict:
    methods = ["ccsm compact", "selective context only", "tail (today)", "head + tail",
               "random drop"]
    totals = {m: {k: 0.0 for k in KINDS + ["latest ask", "words kept"]} for m in methods}
    ms = 0.0
    sizes = {"text": 0, "zlib": 0, "zlib + dictionary": 0}
    for seed in seeds:
        t, facts = thread(seed)
        rnd = random.Random(seed)
        start = time.perf_counter()
        c = cp.compact(t, ratio, beta, gamma)
        ms += (time.perf_counter() - start) * 1000
        n = c.tokens_out
        texts = {"ccsm compact": c.text,
                 "selective context only": selective_only(t, c.tokens_out / max(1, c.tokens_in)),
                 "tail (today)": by_tokens(flat(t), n, "tail", rnd),
                 "head + tail": by_tokens(flat(t), n, "head+tail", rnd),
                 "random drop": by_tokens(flat(t), n, "random", rnd)}
        original = flat(t)
        for m, text in texts.items():
            row = score(text, facts, t.turns[-1].prompt, original)
            row["words kept"] = len(cp.TOKEN.findall(text)) / max(1, c.tokens_in)
            for k, v in row.items():
                totals[m][k] += v
        raw = c.text.encode()
        sizes["text"] += len(raw)
        sizes["zlib"] += len(zlib.compress(raw, 9))
        sizes["zlib + dictionary"] += len(cp.pack(c.text))
    n = len(seeds)
    return {"methods": {m: {k: v / n for k, v in row.items()} for m, row in totals.items()},
            "ms per thread": ms / n, "bytes": sizes}


def tune(dev) -> tuple:
    """Pick beta and gamma by the adaptive model's cross-entropy on held-out threads,
    as Chen & Goodman tune theirs."""
    best = None
    for beta in (0.25, 0.5, 1, 2, 4):
        for gamma in (0.25, 0.5, 1, 2):
            bits = toks = 0
            for seed in dev:
                t, _ = thread(seed)
                lm = cp.AdaptiveLM(beta, gamma)
                prev = None
                for s in cp.segments(t):
                    for tok in cp.TOKEN.findall(s.text):
                        key = tok.lower().strip("`")
                        bits += lm.surprise(key, prev)
                        prev = key
                        toks += 1
            h = bits / toks
            if best is None or h < best[0]:
                best = (h, beta, gamma)
    return best


def table(result: dict) -> str:
    cols = KINDS + ["latest ask", "words kept"]
    head = "| method | " + " | ".join(cols) + " |"
    rule = "|---|" + "---|" * len(cols)
    rows = [f"| {m} | " + " | ".join(f"{row[c]:.0%}" for c in cols) + " |"
            for m, row in result["methods"].items()]
    return "\n".join([head, rule, *rows])


if __name__ == "__main__":
    if "--tune" in sys.argv:
        h, beta, gamma = tune(range(1000, 1010))
        print(f"tuned on 10 held-out threads: beta={beta}, gamma={gamma}, {h:.2f} bits/word")
    for ratio in (0.15, 0.25, 0.35):
        result = run(range(60), ratio)
        print(f"\nasked for {ratio:.0%} of the words:")
        print(table(result))
    b = result["bytes"]
    print(f"\n{result['ms per thread']:.0f} ms per thread; stored: {b['text']:,} B of compact "
          f"text, {b['zlib']:,} B with zlib, {b['zlib + dictionary']:,} B with the preset "
          f"dictionary")
