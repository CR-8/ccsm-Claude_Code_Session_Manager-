"""Train ccsm's decision model (ccsm/decider.bin): effort and model tier for a message.

    python tools/train_decider.py            # needs numpy; writes ccsm/decider.bin

The corpus is generated: coding requests in five bands of difficulty, built from many
verbs, objects, settings and framings, with filler, pasted logs and code mixed in so the
model learns what the task is rather than how long the message is. Each band carries an
effort and a model tier, with some spread between neighbours. The model is a two-headed
softmax regression over ccsm.decide.features, trained with Adagrad; a held-out set built
from a different seed, and a hand-written set it never saw, are scored at the end.
"""

import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ccsm.decide import DIM, EFFORTS, OUT, TIERS, WEIGHTS, features, index, save  # noqa: E402

FILES = ["app.py", "src/index.ts", "utils/date.js", "README.md", "server/routes.go",
         "lib/parser.rs", "models/user.py", "components/Button.tsx", "Makefile",
         "config.yaml", "tests/test_api.py", "pkg/cache/cache.go", "build.gradle",
         "main.c", "scripts/deploy.sh", "styles.css", "schema.sql", "Dockerfile"]
THINGS = ["the login form", "the payment service", "the CLI", "our API client",
          "the cache layer", "the user model", "the build script", "the dashboard",
          "the parser", "the scheduler", "the auth middleware", "the search endpoint",
          "the notification worker", "the settings page", "the data pipeline",
          "the websocket server", "the ORM layer", "the job queue", "the image uploader"]
LANGS = ["Python", "TypeScript", "Go", "Rust", "Java", "C++", "JavaScript", "Kotlin", "Ruby"]
OPEN = ["", "", "", "hey, ", "can you ", "please ", "quick one: ", "I need you to ",
        "could you ", "help me ", "ok so ", "next: "]
CLOSE = ["", "", "", " thanks", " please", " asap", ".", " - keep it short",
         " and run the tests", " without breaking anything"]

BANDS = {
    # band: (efforts with weights, tiers with weights, templates)
    "trivial": ({"low": 9, "medium": 1}, {"fast": 8, "balanced": 2}, [
        "fix the typo in {file}", "rename {var} to {var2} in {file}",
        "add a comment above the main function in {file}", "format {file}",
        "what does {var} mean", "what is the default port", "list the files in this folder",
        "change the button text to '{word}'", "bump the version to 1.2.{n}",
        "remove the unused import in {file}", "sort the imports in {file}",
        "make the heading bold", "what time is it in UTC", "print the current git branch",
        "delete the trailing whitespace in {file}", "update the copyright year",
        "change the log level to debug", "show me the last commit message",
        "what does this regex match", "rename the file {file} to {file2}",
        "spell check the docs", "fix the indentation in {file}",
        "add a newline at the end of {file}", "which node version is this using",
        "what's the difference between {concept} and {concept2}", "how do I {howto}",
        "explain {concept} in one paragraph", "is {concept} faster than {concept2}",
        "when should I use {concept}", "what does {concept} do", "remind me how {howto}"]),
    "simple": ({"low": 3, "medium": 6, "high": 1}, {"fast": 2, "balanced": 7, "strong": 1}, [
        "write a function that {small_task} in {lang}", "add a unit test for {var} in {file}",
        "fix the lint errors in {file}", "explain how {thing} works",
        "add input validation to {thing}", "write a docstring for every function in {file}",
        "add a --verbose flag to the CLI", "convert {file} from callbacks to async/await",
        "add a loading spinner to {thing}", "add an index on the email column",
        "write a bash script that backs up the database", "handle the empty list case in {var}",
        "add type hints to {file}", "make {thing} return 404 when the item is missing",
        "add pagination to the list endpoint", "write a regex that {small_task}",
        "add retry with backoff to the http call in {file}", "update the README with setup steps",
        "add a dark mode toggle to {thing}", "parse the config from env vars instead of a file",
        "write a SQL query that {small_task}", "fix the off by one error in {var}",
        "write a helper that {small_task}", "write a small utility to {small_task}",
        "add a util function that {small_task}", "create a component that shows {thing}"]),
    "moderate": ({"medium": 4, "high": 5, "xhigh": 1}, {"balanced": 5, "strong": 5}, [
        "refactor {thing} into smaller modules", "implement {feature} with tests",
        "debug why the test {test} fails intermittently", "add an endpoint for {feature}",
        "migrate {thing} from {lib} to {lib2}", "add caching to {thing} and invalidate it "
        "on writes", "split {file} into a package and keep the public API the same",
        "find out why {thing} is slow and fix it", "add role based permissions to {thing}",
        "write integration tests for {thing}", "implement {feature} in {lang}",
        "upgrade the project to the next major version of {lib} and fix what breaks",
        "add structured logging across {thing}", "replace the polling in {thing} with "
        "websockets", "make {thing} work offline and sync later",
        "track down the memory growth in {thing}", "add i18n to {thing}",
        "set up CI that runs lint, tests and builds the docker image"]),
    "complex": ({"high": 4, "xhigh": 5, "max": 1}, {"strong": 8, "frontier": 2}, [
        "design the architecture for {big_feature}", "find the race condition in {thing} "
        "that corrupts data under load", "audit {thing} for security vulnerabilities and fix "
        "them", "debug the deadlock between {thing} and {thing2}",
        "redesign the data model for {big_feature} and write the migration",
        "make {thing} horizontally scalable", "plan and execute the migration of {thing} from "
        "a monolith to services", "find why the distributed cache returns stale reads",
        "rewrite {thing} for performance, it must handle 50k requests per second",
        "implement end to end encryption for {thing}", "design a plugin system for {thing}",
        "investigate the production incident: {thing} timed out across regions",
        "build {big_feature} across the frontend, backend and database",
        "refactor the whole codebase to remove the global state in {thing}",
        "implement a CRDT based sync for {thing}", "design the rate limiter for a multi "
        "tenant API with fairness guarantees", "design the partitioning scheme for {thing}",
        "there is a data race in {thing} when traffic spikes", "fix the split brain in "
        "{thing}"]),
    "extreme": ({"xhigh": 3, "max": 7}, {"strong": 2, "frontier": 8}, [
        "prove that {algo} is correct and implement it", "design a new consensus protocol "
        "for {thing} and argue its safety", "write a compiler for a small language with type "
        "inference", "find a novel algorithm that beats {algo} on {thing}",
        "formally verify the concurrency in {thing}", "rewrite the entire system from scratch "
        "in {lang} with the same behaviour", "build a database engine with MVCC and crash "
        "recovery", "research and implement state of the art {research} for {thing}",
        "reverse engineer the binary protocol of {thing} and write a compatible server",
        "design a garbage collector for our runtime with sub millisecond pauses",
        "solve this open problem in {algo} and write the proof", "prove {algo} terminates",
        "prove that the {ds} is wait free", "verify linearizability of our {ds}",
        "derive a tight complexity bound for {algo}", "design a lock free {ds}",
        "prove the {ds} never loses an update"]),
}
FILL = {
    "var": ["userId", "total", "cfg", "retries", "maxSize", "handler", "count", "items",
            "timeout", "token", "buf", "result"],
    "word": ["Save", "Continue", "Sign in", "Submit", "Done"],
    "small_task": ["reverses a string", "checks if a number is prime", "dedupes a list",
                   "parses an ISO date", "validates an email", "groups items by key",
                   "flattens a nested list", "counts word frequency", "finds the median"],
    "feature": ["password reset", "file uploads", "two factor auth", "CSV export",
                "search with filters", "webhooks", "an audit log", "invite links",
                "rate limiting", "soft delete"],
    "big_feature": ["multi tenant billing", "real time collaboration", "a recommendation "
                    "engine", "offline first sync", "a workflow engine", "event sourcing"],
    "test": ["test_checkout", "test_login_flow", "test_parallel_upload", "test_sync"],
    "lib": ["Redux", "Express", "Flask", "jQuery", "Moment", "requests", "Webpack", "MySQL"],
    "algo": ["Dijkstra", "Raft", "Paxos", "quicksort", "the scheduler", "consistent hashing"],
    "research": ["retrieval", "speculative decoding", "vector search", "compression"],
    "concept": ["closures", "promises", "goroutines", "async await", "generics", "mutexes",
                "a hash map", "recursion", "REST", "GraphQL", "var", "let", "const", "props",
                "interfaces", "decorators", "pointers", "a monad", "CORS", "a JWT"],
    "howto": ["undo the last commit", "install a package", "run one test", "read a file",
              "center a div", "rebase onto main", "check the python version",
              "squash commits", "set an env var"],
    "ds": ["queue", "stack", "hash map", "skip list", "ring buffer", "B tree", "log"],
}
LOG = ["\n```\nTraceback (most recent call last):\n  File \"app.py\", line 42, in main\n"
       "KeyError: 'user'\n```", "\nError: connect ECONNREFUSED 127.0.0.1:5432\n    at "
       "TCPConnectWrap.afterConnect (net.js:1141:16)", "\n```\npanic: runtime error: index "
       "out of range [3] with length 3\n```"]
CODE = ["\n```python\ndef total(items):\n    return sum(i.price for i in items)\n```",
        "\n```ts\nexport const add = (a: number, b: number) => a + b\n```"]
EXTRA = [" The code is in {file}.", " We use {lang}.", " Context: it's for {thing}.",
         " This blocks the release.", " Keep the public API the same.",
         " Don't change the tests.", " It used to work last week."]


def fill(template: str, rnd: random.Random) -> str:
    def pick(key):
        if key in ("file", "file2"):
            return rnd.choice(FILES)
        if key in ("thing", "thing2"):
            return rnd.choice(THINGS)
        if key == "lang":
            return rnd.choice(LANGS)
        if key in ("var2", "lib2", "concept2"):
            return rnd.choice(FILL[key[:-1]])
        if key == "n":
            return str(rnd.randint(1, 30))
        return rnd.choice(FILL[key])
    out = template
    for key in ("file2", "file", "thing2", "thing", "lang", "var2", "var", "lib2", "lib",
                "word", "small_task", "big_feature", "feature", "test", "algo", "research",
                "concept2", "concept", "howto", "ds", "n"):
        while "{" + key + "}" in out:
            out = out.replace("{" + key + "}", pick(key), 1)
    return out


def sample(rnd: random.Random):
    band = rnd.choices(list(BANDS), weights=[3, 4, 4, 3, 2])[0]
    efforts, tiers, templates = BANDS[band]
    text = rnd.choice(OPEN) + fill(rnd.choice(templates), rnd) + rnd.choice(CLOSE)
    for _ in range(rnd.choice((0, 1, 2, 3))):       # length must not give the band away
        text += fill(rnd.choice(EXTRA), rnd)
    if band in ("moderate", "complex") and rnd.random() < 0.25:
        text += rnd.choice(LOG)
    if rnd.random() < 0.15:
        text += rnd.choice(CODE)
    if rnd.random() < 0.5:
        text = text[0].upper() + text[1:]
    effort = rnd.choices(list(efforts), weights=list(efforts.values()))[0]
    tier = rnd.choices(list(tiers), weights=list(tiers.values()))[0]
    turns = rnd.choice((0, 0, 1, 2, 4, 8, 16))
    agent = rnd.choice(("claude", "claude", "codex", "gemini", "opencode"))
    return features(text, turns, agent), EFFORTS.index(effort), TIERS.index(tier), band


HANDWRITTEN = [   # (prompt, effort it should be near, tier it should be near)
    ("fix the typo in the error message", "low", "fast"),
    ("what's the difference between let and const", "low", "fast"),
    ("rename getUser to fetchUser everywhere", "low", "fast"),
    ("add a test for the empty cart case", "medium", "balanced"),
    ("write a helper that converts celsius to fahrenheit", "low", "balanced"),
    ("make the settings page responsive on mobile", "medium", "balanced"),
    ("refactor the order service, it's a 2000 line file", "high", "strong"),
    ("our checkout test fails one run in ten, find out why", "high", "strong"),
    ("migrate auth from sessions to JWT and keep old sessions working", "high", "strong"),
    ("design the sharding strategy for our postgres cluster", "xhigh", "strong"),
    ("we have a data race in the order matching engine under load", "xhigh", "strong"),
    ("prove the lock free queue is linearizable", "max", "frontier"),
    ("build a query planner with cost based optimisation from scratch", "max", "frontier"),
]


def train(seed: int = 7, n: int = 24000, epochs: int = 6, lr: float = 0.25) -> None:
    rnd = random.Random(seed)
    data = [sample(rnd) for _ in range(n)]
    test_rnd = random.Random(seed + 1000)
    test = [sample(test_rnd) for _ in range(3000)]
    W = np.zeros((DIM, len(OUT)), dtype=np.float32)
    b = np.zeros(len(OUT), dtype=np.float32)
    G = np.full((DIM, len(OUT)), 1e-6, dtype=np.float32)
    gb = np.full(len(OUT), 1e-6, dtype=np.float32)
    ne = len(EFFORTS)

    def forward(idx):
        s = W[idx].sum(axis=0) + b
        pe = np.exp(s[:ne] - s[:ne].max())
        pt = np.exp(s[ne:] - s[ne:].max())
        return pe / pe.sum(), pt / pt.sum()

    encoded = [(np.array([index(f) for f in feats]), e, t) for feats, e, t, _ in data]
    for epoch in range(epochs):
        rnd.shuffle(encoded)
        loss = 0.0
        for idx, e, t in encoded:
            pe, pt = forward(idx)
            loss -= np.log(pe[e] + 1e-9) + np.log(pt[t] + 1e-9)
            grad = np.concatenate([pe, pt])
            grad[e] -= 1.0
            grad[ne + t] -= 1.0
            grad /= np.sqrt(len(idx))
            g = grad[None, :] + 1e-4 * W[idx]               # a little L2
            np.add.at(G, idx, g * g)
            np.add.at(W, idx, -lr * g / np.sqrt(G[idx]))
            gb += grad * grad
            b -= lr * grad / np.sqrt(gb)
        print(f"epoch {epoch + 1}: loss {loss / len(encoded):.3f}")

    def score(rows):
        ok_e = ok_t = near_e = 0
        for feats, e, t, _ in rows:
            pe, pt = forward(np.array([index(f) for f in feats]))
            ok_e += int(pe.argmax() == e)
            near_e += int(abs(int(pe.argmax()) - e) <= 1)
            ok_t += int(pt.argmax() == t)
        n = len(rows)
        return ok_e / n, near_e / n, ok_t / n

    exact_e, near_e, exact_t = score(test)
    print(f"held-out (generated, other seed): effort {exact_e:.0%} exact, {near_e:.0%} within "
          f"one level; tier {exact_t:.0%}  - labels are sampled, so 100% is not reachable")
    hits = 0
    for prompt, e, t in HANDWRITTEN:
        pe, pt = forward(np.array([index(f) for f in features(prompt, 0, "claude")]))
        got_e, got_t = EFFORTS[int(pe.argmax())], TIERS[int(pt.argmax())]
        close = abs(EFFORTS.index(got_e) - EFFORTS.index(e)) <= 1 and \
            abs(TIERS.index(got_t) - TIERS.index(t)) <= 1
        hits += close
        print(f"  {'ok ' if close else 'off'} {got_e:>6} {got_t:<9} {prompt}")
    print(f"hand-written: {hits}/{len(HANDWRITTEN)} within one level on both heads")
    meta = {"version": 1, "trained_on": n, "epochs": epochs, "seed": seed,
            "held_out": {"effort_exact": round(exact_e, 3), "effort_within_one": round(near_e, 3),
                         "tier_exact": round(exact_t, 3)},
            "handwritten_within_one": f"{hits}/{len(HANDWRITTEN)}"}
    save(WEIGHTS, W.ravel().tolist(), b.tolist(), meta)
    print(f"wrote {WEIGHTS} ({WEIGHTS.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    train()
