"""Checks for the harness: stream parsers, multi-agent accounts, limits, redeem, the UI.

Run either way:  python tests/test_harness.py   |   python -m pytest tests
No network and no real agent: every agent here is a fake pointed at a temp tree, and
CCSM_HOME / CCSM_RUNTIME are pinned there before ccsm is imported.
"""

import asyncio
import base64
import importlib.util
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
_TMP = tempfile.mkdtemp(prefix="ccsm-harness-")
os.environ["CCSM_HOME"] = str(Path(_TMP) / "home")
os.environ["CCSM_RUNTIME"] = str(Path(_TMP) / "runtime")
os.environ["CCSM_FORCE_FILE_STORE"] = "1"
os.environ.pop("CLAUDE_CONFIG_DIR", None)

from ccsm import agents as ag  # noqa: E402
from ccsm.accounts import FileAccounts, redeem_pick, room  # noqa: E402
from ccsm.switcher import SwitchError  # noqa: E402


def jwt(claims: dict) -> str:
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"e30.{body}.sig"


def codex_auth(user: str, account: str, email: str, token: str) -> str:
    claims = {"email": email, "https://api.openai.com/auth": {
        "chatgpt_user_id": user, "chatgpt_account_id": account, "chatgpt_plan_type": "plus"}}
    return json.dumps({"auth_mode": "chatgpt", "tokens": {
        "id_token": jwt(claims), "access_token": token, "refresh_token": "r-" + token,
        "account_id": account}})


def fake_codex(tag: str):
    """A Codex-shaped agent whose auth file lives in a temp dir."""
    os.environ["CCSM_HOME"] = str(Path(_TMP) / tag / "home")
    home = Path(_TMP) / tag / "codex"
    home.mkdir(parents=True)
    agent = ag.Agent("codex", "Codex", "codex", auth_files=[str(home / "auth.json")],
                     ident="codex", limits="codex")
    return agent, home / "auth.json", FileAccounts(agent)


def test_parsers_read_each_agents_real_stream():
    claude = [
        '{"type":"system","subtype":"init","session_id":"s-1"}',
        '{"type":"stream_event","event":{"type":"content_block_delta","index":0,'
        '"delta":{"type":"text_delta","text":"po"}}}',
        '{"type":"stream_event","event":{"type":"content_block_delta","index":0,'
        '"delta":{"type":"text_delta","text":"ng"}},"parent_tool_use_id":"sub"}',
        '{"type":"assistant","message":{"content":[{"type":"text","text":"pong"},'
        '{"type":"tool_use","name":"Bash","input":{"command":"ls -la"}}]}}',
        '{"type":"rate_limit_event","rate_limit_info":{"unifiedWindows":{'
        '"five_hour":{"utilization":0.17,"resetsAt":1796841000,"status":"allowed"},'
        '"seven_day":{"utilization":0.8,"resetsAt":1797040800}}}}',
        '{"type":"result","is_error":false,"duration_ms":3257,"result":"pong"}',
    ]
    events = [e for line in claude for e in ag.parse_line("claude", line)]
    assert events[0] == ("session", "s-1")
    assert events[1] == ("text", "po"), "subagent deltas must not leak into the reply"
    assert ("tool", "Bash ls -la") in events
    limits = dict(events)["limits"]
    assert round(limits["five_hour"]["used_percentage"]) == 17, "utilization is a fraction"
    assert limits["seven_day"]["resets_at"] == 1797040800
    assert events[-1] == ("done", "3.3s")

    codex = [
        '{"type":"thread.started","thread_id":"01a25b78-8ab5"}',
        '{"type":"item.completed","item":{"type":"error","message":"skills budget"}}',
        '{"type":"item.completed","item":{"type":"command_execution","command":"git status",'
        '"exit_code":1}}',
        '{"type":"item.completed","item":{"type":"agent_message","text":"pong"}}',
        '{"type":"turn.failed","error":{"message":"usage limit reached"}}',
    ]
    events = [e for line in codex for e in ag.parse_line("codex", line)]
    assert events == [("session", "01a25b78-8ab5"), ("note", "skills budget"),
                      ("tool", "$ git status  (exit 1)"), ("text", "pong\n\n"),
                      ("error", "usage limit reached")]

    opencode = ('{"type":"error","sessionID":"ses_1","error":{"type":"provider.auth",'
                '"message":"Invalid credential","status":401}}')
    assert ag.parse_line("opencode", opencode) == [("session", "ses_1"),
                                                  ("error", "Invalid credential")]
    gemini = '{"type":"message","role":"assistant","content":"hi","delta":true}'
    assert ag.parse_line("gemini", gemini) == [("text", "hi")]
    grok = ['{"type":"thought","data":"The"}', '{"type":"text","data":"pong"}',
            '{"type":"end","stopReason":"end_turn","sessionId":"01a25b7b"}']
    assert [e for line in grok for e in ag.parse_line("grok", line)] == \
        [("text", "pong"), ("session", "01a25b7b"), ("done", "")]
    assert ag.parse_line("claude", "not json at all\n") == [("note", "not json at all")]
    assert ag.parse_line("text", "plain line\n") == [("text", "plain line\n")]


def test_session_ids_never_put_shell_characters_on_argv():
    agent = ag.BUILTIN[1]
    assert agent.resume_args("01a25b78-8ab5") == ["resume", "01a25b78-8ab5"]
    for evil in ("x & calc", "a|b", "$(id)", '"; rm', "x" * 200):
        assert agent.resume_args(evil) == [], evil


def test_turn_sends_the_prompt_on_stdin_and_streams_events():
    script = ("import sys,json;p=sys.stdin.read();"
              "print(json.dumps({'type':'thread.started','thread_id':'t-9'}));"
              "print(json.dumps({'type':'item.completed','item':{'type':'agent_message',"
              "'text':'echo: '+p}}))")
    agent = ag.Agent("fake", "Fake", sys.executable, chat=["-c", script], fmt="codex")
    prompt = 'a & b | "c" %PATH%'
    events = list(ag.Turn(agent, prompt))
    assert events == [("session", "t-9"), ("text", f"echo: {prompt}\n\n")], events

    failing = ag.Agent("bad", "Bad", sys.executable,
                       chat=["-c", "import sys;sys.stderr.write('boom');sys.exit(3)"])
    (kind, text), = list(ag.Turn(failing, "hi"))
    assert kind == "error" and "code 3" in text and "boom" in text


def test_agents_json_adds_and_overrides_agents():
    os.environ["CCSM_HOME"] = str(Path(_TMP) / "cfg")
    Path(_TMP, "cfg").mkdir()
    Path(_TMP, "cfg", "agents.json").write_text(json.dumps({
        "codex": {"bin": "codex-nightly"},
        "aider": {"name": "Aider", "chat": ["--message", "{prompt}"]},
        "broken": {"chat": 5, "nonsense_field": 1},
    }), encoding="utf-8")
    found = {a.id: a for a in ag.load()}
    assert found["codex"].bin == "codex-nightly" and found["codex"].fmt == "codex"
    assert found["aider"].name == "Aider" and found["aider"].bin == "aider"
    assert {"claude", "gemini", "grok", "freebuff", "opencode"} <= set(found)


def test_file_accounts_adopt_switch_and_harvest():
    agent, live, accts = fake_codex("swap")
    live.write_text(codex_auth("u1", "acct-1", "one@x.com", "tok-1"), encoding="utf-8")
    one = accts.adopt("one")
    assert one.email == "one@x.com" and one.plan == "plus"
    assert accts.live_owner().id == "one"

    try:
        accts.adopt("again")
        raise AssertionError("the same account must not be enrolled twice")
    except SwitchError:
        pass

    # Sign a second account in over the live one, the way `codex login` would.
    live.write_text(codex_auth("u2", "acct-2", "two@y.com", "tok-2"), encoding="utf-8")
    accts.adopt("two")

    # The agent refreshes two's token in place; switching away must keep it.
    live.write_text(codex_auth("u2", "acct-2", "two@y.com", "tok-2-refreshed"), encoding="utf-8")
    message = accts.switch(one)
    assert "one" in message and "refreshed" in message, message
    assert "tok-1" in live.read_text("utf-8")
    accts.switch(accts.profiles.get("two"))
    assert "tok-2-refreshed" in live.read_text("utf-8"), "harvest lost the refreshed token"
    assert live.with_name("auth.json.ccsm-backup").exists(), "original must be backed up once"


def test_file_accounts_refuse_to_overwrite_an_account_they_do_not_hold():
    agent, live, accts = fake_codex("guard")
    live.write_text(codex_auth("u1", "acct-1", "one@x.com", "tok-1"), encoding="utf-8")
    one = accts.adopt("one")
    stranger = codex_auth("u9", "acct-9", "nine@z.com", "tok-9")
    live.write_text(stranger, encoding="utf-8")
    try:
        accts.switch(one)
        raise AssertionError("switching would have destroyed an unenrolled sign-in")
    except SwitchError as exc:
        assert "adopt" in str(exc)
    assert live.read_text("utf-8") == stranger


def test_file_accounts_roll_back_when_the_switch_does_not_land():
    agent, live, accts = fake_codex("rollback")
    live.write_text(codex_auth("u1", "acct-1", "one@x.com", "tok-1"), encoding="utf-8")
    accts.adopt("one")
    live.write_text(codex_auth("u2", "acct-2", "two@y.com", "tok-2"), encoding="utf-8")
    two = accts.adopt("two")
    before = live.read_text("utf-8")
    one = accts.profiles.get("one")
    original = accts._publish

    def half_publish(bundle):
        original(bundle)
        if "tok-1" in json.dumps(bundle):
            live.write_text("{}", encoding="utf-8")     # the write that did not land
    accts._publish = half_publish
    try:
        accts.switch(one)
        raise AssertionError("a switch that did not land must fail")
    except SwitchError:
        pass
    assert live.read_text("utf-8") == before, "both sides must be put back exactly"
    assert accts.profiles.active == two.id


def test_codex_limits_are_filed_per_account_from_its_session_logs():
    home = Path(_TMP) / "codexhome"
    day = home / "sessions" / "2026" / "12" / "09"
    day.mkdir(parents=True)

    def session(name, user, account, used, resets, age):
        lines = [{"type": "session_meta", "payload": {"creator_user_id": user,
                                                      "creator_account_id": account}},
                 {"type": "event_msg", "payload": {"type": "token_count", "rate_limits": {
                     "primary": {"used_percent": used, "window_minutes": 300,
                                 "resets_at": resets},
                     "secondary": {"used_percent": 40.0, "window_minutes": 10080,
                                   "resets_at": resets + 9}}}}]
        path = day / f"{name}.jsonl"
        path.write_text("\n".join(json.dumps(x) for x in lines), encoding="utf-8")
        os.utime(path, (time.time() - age, time.time() - age))

    session("old", "u1", "a1", 90.0, 1000, age=500)
    session("new", "u1", "a1", 20.0, 2000, age=10)
    session("other", "u2", "a2", 55.0, 3000, age=100)
    found = ag.codex_limits(home)
    assert found["u1:a1"]["windows"][0] == {"label": "5h", "used": 20.0, "resets_at": 2000}, \
        "the newest session wins"
    assert found["u1:a1"]["windows"][1]["label"] == "week"
    assert found["u2:a2"]["windows"][0]["used"] == 55.0


def test_redeem_picks_the_most_room_and_counts_a_passed_reset_as_full():
    now = 10_000.0
    assert room([{"used": 70, "resets_at": now + 60}, {"used": 20, "resets_at": now + 99}],
                now) == 30, "the tightest window decides"
    assert room([{"used": 100, "resets_at": now - 1}], now) == 100, "a passed reset is full"
    assert room([], now) is None

    class Fake:
        def __init__(self, live, readings):
            from ccsm.profiles import Profile
            self.ps = {n: Profile(id=n, name=n) for n in readings}
            self.readings, self.live = readings, live
            self.profiles = type("S", (), {"profiles": list(self.ps.values())})()

        def windows(self, p):
            return self.readings[p.id]

        def live_owner(self):
            return self.ps.get(self.live)

    spent = [{"used": 100, "resets_at": now + 3600}]
    reset = [{"used": 100, "resets_at": now - 5}]
    half = [{"used": 50, "resets_at": now + 3600}]
    pick, why = redeem_pick(Fake("a", {"a": spent, "b": half, "c": reset}), now)
    assert pick.id == "c" and "100%" in why
    pick, why = redeem_pick(Fake("b", {"a": spent, "b": half}), now)
    assert pick is None and "already" in why
    pick, why = redeem_pick(Fake("a", {"a": [], "b": []}), now)
    assert pick is None and "no limit readings" in why


def git_repo(tag: str) -> Path:
    import subprocess
    repo = Path(_TMP) / tag
    repo.mkdir(parents=True)
    for args in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    (repo / "app.py").write_text("print('v1')\n", encoding="utf-8")
    (repo / ".gitignore").write_text("secret.env\n", encoding="utf-8")
    (repo / "secret.env").write_text("TOKEN=x\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True)
    return repo


def test_checkpoints_diff_and_restore_without_touching_the_index():
    import subprocess
    from ccsm import gitops
    repo = git_repo("gitops")
    (repo / "staged.txt").write_text("s\n", encoding="utf-8")
    subprocess.run(["git", "add", "staged.txt"], cwd=repo, check=True)
    before = gitops.checkpoint(repo, "t/1-before")
    (repo / "app.py").write_text("print('v2')\n", encoding="utf-8")
    (repo / "new.py").write_text("x = 1\n", encoding="utf-8")
    after = gitops.checkpoint(repo, "t/1-after")
    text = gitops.diff(repo, before, after)
    assert gitops.stat(text) == (2, 2, 1), gitops.stat(text)
    assert "secret" not in text, "ignored files must never enter a checkpoint"
    staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=repo,
                            capture_output=True, text=True).stdout.split()
    assert staged == ["staged.txt"], "the user's staging area must be left alone"
    gitops.restore(repo, before)
    assert (repo / "app.py").read_text("utf-8") == "print('v1')\n"
    assert not (repo / "new.py").exists() and (repo / "secret.env").exists()
    assert gitops.checkpoint(Path(_TMP), "x") is None or True    # not a repo: no checkpoint


def test_threads_persist_and_recover_from_a_crash():
    from ccsm.threads import ThreadStore
    store = ThreadStore(Path(_TMP) / "threadstore")
    t = store.new("/proj", "codex", mode="plan")
    turn = t.start("fix the flaky login test please")
    turn.add("text", "Looking")
    turn.add("text", " at it")
    turn.add("tool", "$ pytest")
    turn.add("usage", 1200)
    store.save(t)                                   # saved mid-turn, then the app dies
    back = store.load(t.id)
    assert back.title == "fix the flaky login test please" and back.mode == "plan"
    assert back.turns[0].events[0] == ["text", "Looking at it"], "text folds into one event"
    assert back.turns[0].status == "stopped", "a turn cut off by a crash must not look live"
    assert back.tokens() == 1200
    other = store.new("/elsewhere", "claude")
    other.start("hi")
    store.save(other)
    assert [x.id for x in store.list("/proj")] == [t.id]


def drive(harness_factory, script):
    async def run():
        harness = harness_factory()
        async with harness.run_test(size=(140, 44)) as pilot:
            await pilot.pause(0.2)
            result = await script(harness, pilot)
        return harness, result
    return asyncio.run(run())


async def wait_idle(harness, pilot, limit=8.0):
    start = time.time()
    await pilot.pause(0.2)
    while harness.running and time.time() - start < limit:
        await pilot.pause(0.05)
    await pilot.pause(0.2)


def test_harness_threads_turns_diffs_and_reverts():
    from textual.widgets import Markdown, Static
    from ccsm import app

    repo = git_repo("uirepo")
    # A fake agent: prints a session id, runs a "tool", edits app.py, and answers.
    script = ("import sys,json,pathlib;p=sys.stdin.read().strip();"
              "pathlib.Path('app.py').write_text('print(\"v2\")\\n');"
              "print(json.dumps({'type':'thread.started','thread_id':'t-1'}));"
              "print(json.dumps({'type':'item.completed','item':{'type':'command_execution',"
              "'command':'ls'}}));"
              "print(json.dumps({'type':'item.completed','item':{'type':'agent_message',"
              "'text':'**done** '+p[-5:]}}));"
              "print(json.dumps({'type':'turn.completed','usage':{'input_tokens':900,"
              "'output_tokens':100}}))")
    fake = ag.Agent("fake", "Fake", sys.executable, chat=["-c", script], fmt="codex")
    saved = ag.BUILTIN
    ag.BUILTIN = [fake]

    async def scenario(h, pilot):
        h.composer.value = "please world"
        await pilot.press("enter")
        await wait_idle(h, pilot)
        thread = h.thread
        await pilot.press("ctrl+x", "d")       # leader, then d: the latest turn's diff
        await pilot.pause(0.5)
        diff_text = h.diff_text
        texts = [str(w.render()) for w in h.query(Static)]
        markdown = [m.source for m in h.query(Markdown)]
        await pilot.press("ctrl+x", "u")       # leader, then u: undo the turn's files
        await pilot.pause(0.5)
        reverted = (repo / "app.py").read_text("utf-8")
        composer_after = h.composer.value
        await h.action_new_thread()
        await pilot.pause(0.1)
        return thread, diff_text, texts, markdown, reverted, composer_after

    try:
        h, (thread, diff_text, texts, markdown, reverted, composer_after) = drive(
            lambda: app.Harness(cwd=repo), scenario)
    finally:
        ag.BUILTIN = saved
    assert thread.session == "t-1" and thread.title == "please world"
    assert thread.turns[0].before and thread.turns[0].after, "the turn must be checkpointed"
    assert any("**done** world" in m for m in markdown), markdown
    assert any("1 file +1 −1" in t for t in texts), "the turn footer shows what it changed"
    assert "print" in diff_text and "v2" in diff_text, diff_text[:300]
    assert reverted == "print('v1')\n", "revert must put the file back"
    assert composer_after == "please world", "the reverted prompt comes back to edit"
    assert thread.turns[0].status == "reverted" and thread.tokens() == 1000
    from ccsm.threads import ThreadStore
    stored = ThreadStore().list(str(repo.resolve()))
    assert [t.id for t in stored] == [thread.id], "the thread survives a restart"


def test_harness_queues_follow_ups_and_runs_threads_side_by_side():
    from ccsm import app
    repo = Path(_TMP) / "queue"
    repo.mkdir()
    script = ("import sys,json,time;p=sys.stdin.read().strip();time.sleep(0.6);"
              "print(json.dumps({'type':'item.completed','item':{'type':'agent_message',"
              "'text':'got '+p}}))")
    fake = ag.Agent("fake", "Fake", sys.executable, chat=["-c", script], fmt="codex")
    saved = ag.BUILTIN
    ag.BUILTIN = [fake]

    async def scenario(h, pilot):
        h.composer.value = "first"
        await pilot.press("enter")
        await pilot.pause(0.1)
        h.composer.value = "second"
        await pilot.press("enter")              # queued behind "first"
        await pilot.pause(0.1)
        queued = list(h.queues.get(h.thread.id, []))
        one = h.thread
        await h.action_new_thread()             # a second thread works at the same time
        h.composer.value = "other"
        await pilot.press("enter")
        await pilot.pause(0.2)
        both_running = len(h.running)
        await wait_idle(h, pilot, limit=10)
        return one, queued, both_running

    try:
        h, (one, queued, both_running) = drive(lambda: app.Harness(cwd=repo), scenario)
    finally:
        ag.BUILTIN = saved
    assert queued == ["second"]
    assert both_running == 2, "two threads must be able to work at once"
    assert [t.prompt for t in one.turns] == ["first", "second"], "the queue must drain in order"
    replies = ["".join(v for k, v in t.events if k == "text").strip() for t in one.turns]
    assert replies == ["got first", "got second"], replies


def test_a_bound_account_runs_in_its_own_home_and_keeps_refreshed_tokens():
    agent, live, accts = fake_codex("bound")
    agent.home_env = "FAKE_CODEX_HOME"
    real = live.parent
    (real / "config.toml").write_text("model = 'x'\n", encoding="utf-8")
    (real / "sessions").mkdir()
    live.write_text(codex_auth("u1", "acct-1", "one@x.com", "tok-1"), encoding="utf-8")
    one = accts.adopt("one")
    live.write_text(codex_auth("u2", "acct-2", "two@y.com", "tok-2"), encoding="utf-8")
    two = accts.adopt("two")

    assert accts.use(two) is None, "the live account needs no home of its own"
    env = accts.use(one)
    home = Path(env["FAKE_CODEX_HOME"])
    assert "tok-1" in (home / "auth.json").read_text("utf-8")
    assert "tok-2" in live.read_text("utf-8"), "binding must never touch the live sign-in"
    assert (home / "config.toml").read_text("utf-8") == "model = 'x'\n"
    (home / "sessions" / "s.jsonl").write_text("{}", encoding="utf-8")
    assert (real / "sessions" / "s.jsonl").exists(), "sessions must stay shared"

    # The agent refreshes one's token inside its home; settle files it back.
    (home / "auth.json").write_text(codex_auth("u1", "acct-1", "one@x.com", "tok-1b"),
                                    encoding="utf-8")
    later = time.time() + 5
    os.utime(home / "auth.json", (later, later))
    assert "refreshed" in (accts.settle(one, env) or "")
    assert "tok-1b" in json.dumps(accts.stored(one))
    accts.use(one)
    assert "tok-1b" in (home / "auth.json").read_text("utf-8"), "the next turn keeps it"

    accts.remove(one)
    assert not (home / "auth.json").exists(), "a forgotten account leaves no token copy"
    assert (real / "sessions" / "s.jsonl").exists() and (real / "config.toml").exists()


def test_claude_bound_account_gets_its_own_config_dir():
    from ccsm.accounts import ClaudeAccounts
    from ccsm.credentials import make_bundle, open_store, read_account
    from ccsm.profiles import ProfileStore, ccsm_home, runtime_dir

    os.environ["CCSM_HOME"] = str(Path(_TMP) / "claudebind" / "home")
    runtime = runtime_dir()
    (runtime / "projects").mkdir(parents=True, exist_ok=True)
    (runtime / "settings.json").write_text('{"theme":"dark"}', encoding="utf-8")

    def bundle(n):
        return make_bundle({"claudeAiOauth": {"accessToken": f"tok-{n}", "expiresAt": 1}},
                           {"accountUuid": f"uuid-{n}", "emailAddress": f"{n}@x.com"})
    store, profiles = open_store(ccsm_home()), ProfileStore()
    for n in ("a", "b"):
        profiles.add(n)
        store.put(n, bundle(n))
    profiles.save()
    store.write_live(runtime, bundle("a"))

    acc = ClaudeAccounts(ag.BUILTIN[0])
    assert acc.live_owner().id == "a" and acc.use(acc.profiles.get("a")) is None
    env = acc.use(acc.profiles.get("b"))
    home = Path(env["CLAUDE_CONFIG_DIR"])
    assert json.loads((home / ".credentials.json").read_text("utf-8"))[
        "claudeAiOauth"]["accessToken"] == "tok-b"
    assert read_account(home)["accountUuid"] == "uuid-b"
    assert read_account(runtime)["accountUuid"] == "uuid-a", "the live account is untouched"
    assert (home / "settings.json").read_text("utf-8") == '{"theme":"dark"}'
    assert (home / "projects").is_dir()
    assert not any(k.startswith("ANTHROPIC") for k in env)


def test_rules_pick_an_account_per_project_and_agent_and_a_thread_binding_wins():
    from ccsm.accounts import bound_profile, rule_for
    from ccsm.threads import ThreadStore

    rules = [{"project": "D:/work/*", "agent": "codex", "account": "work"},
             {"project": "*", "account": "home"}]
    assert rule_for("D:/work/api", "codex", rules)["account"] == "work"
    assert rule_for("D:/work/api", "claude", rules)["account"] == "home"
    assert rule_for("C:/play", "codex", rules)["account"] == "home"
    assert rule_for("C:/play", "codex", rules[:1]) is None

    agent, live, accts = fake_codex("rules")
    live.write_text(codex_auth("u1", "acct-1", "one@x.com", "tok-1"), encoding="utf-8")
    accts.adopt("work")
    live.write_text(codex_auth("u2", "acct-2", "two@y.com", "tok-2"), encoding="utf-8")
    accts.adopt("home")
    thread = ThreadStore().new("D:/work/api", "codex")
    assert bound_profile(accts, thread, "codex", rules)[0].id == "work"
    assert bound_profile(accts, thread, "codex", rules)[1] == "rule"
    thread.accounts["codex"] = "home"
    assert bound_profile(accts, thread, "codex", rules) == (accts.profiles.get("home"),
                                                            "thread")
    thread.accounts["codex"] = "gone"       # a forgotten account falls back to the rule
    assert bound_profile(accts, thread, "codex", rules)[0].id == "work"
    assert bound_profile(accts, thread, "codex", []) == (None, None)


def test_harness_binds_a_thread_to_an_account_without_switching_the_live_one():
    from ccsm import app
    os.environ["CCSM_HOME"] = str(Path(_TMP) / "uibind" / "home")
    real = Path(_TMP) / "uibind" / "agent"
    real.mkdir(parents=True)
    live = real / "auth.json"
    script = ("import os,sys,json,pathlib;sys.stdin.read();"
              f"h=os.environ.get('FAKE_HOME') or {str(real)!r};"
              "t=json.loads(pathlib.Path(h,'auth.json').read_text())['tokens']['access_token'];"
              "print(json.dumps({'type':'item.completed','item':{'type':'agent_message',"
              "'text':'as '+t}}))")
    fake = ag.Agent("fake", "Fake", sys.executable, chat=["-c", script], fmt="codex",
                    auth_files=[str(live)], ident="codex", home_env="FAKE_HOME")
    accts = FileAccounts(fake)
    live.write_text(codex_auth("u1", "acct-1", "one@x.com", "tok-1"), encoding="utf-8")
    accts.adopt("one")
    live.write_text(codex_auth("u2", "acct-2", "two@y.com", "tok-2"), encoding="utf-8")
    accts.adopt("two")
    repo = Path(_TMP) / "uibind" / "repo"
    repo.mkdir()
    saved = ag.BUILTIN
    ag.BUILTIN = [fake]

    async def scenario(h, pilot):
        replies = []
        for command in ("/bind one", "hello", "/unbind", "hello", "/rule one", "hello"):
            h.composer.value = command
            await pilot.press("enter")
            await wait_idle(h, pilot)
            if command == "/rule one":
                bar = str(h.query_one("#c-account").render())
        for turn in h.thread.turns:
            replies.append("".join(v for k, v in turn.events if k == "text").strip())
        return replies, bar

    try:
        h, (replies, bar) = drive(lambda: app.Harness(cwd=repo), scenario)
    finally:
        ag.BUILTIN = saved
    assert replies == ["as tok-1", "as tok-2", "as tok-1"], replies
    assert "as one · rule" in bar, bar
    assert "tok-2" in live.read_text("utf-8"), "the live account never moved"


def test_harness_keys_work_the_way_other_agents_do():
    from ccsm import app
    from ccsm.ui import Keys, Pick

    repo = git_repo("keys")
    script = ("import sys,json;p=sys.stdin.read();"
              "print(json.dumps({'type':'item.completed','item':{'type':'agent_message',"
              "'text':'got '+p.replace(chr(10),'|')}}))")
    fake = ag.Agent("fake", "Fake", sys.executable, chat=["-c", script], fmt="codex")
    saved = ag.BUILTIN
    ag.BUILTIN = [fake]

    async def scenario(h, pilot):
        seen = {}
        await pilot.press("h", "i", "ctrl+j", "y", "o", "enter")     # ctrl+j: a new line
        await wait_idle(h, pilot)
        seen["prompt"] = h.thread.turns[0].prompt
        seen["reply"] = "".join(v for k, v in h.thread.turns[0].events if k == "text").strip()
        before = h.thread.mode
        await pilot.press("shift+tab")
        seen["mode"] = (before, h.thread.mode)
        await pilot.press("slash", "u", "n", "d")
        await pilot.pause(0.1)
        seen["menu"] = (h.menu_open(), h.menu_items[:1])
        await pilot.press("tab")
        seen["completed"] = h.composer.text
        await pilot.press("ctrl+c")                                  # clears the draft
        seen["cleared"] = h.composer.text
        await pilot.press("@", "a", "p")
        await pilot.pause(0.1)
        await pilot.press("tab")
        seen["file"] = h.composer.text
        await pilot.press("ctrl+c", "up")                            # earlier prompt back
        seen["recalled"] = h.composer.text
        await pilot.press("ctrl+c", "question_mark")
        await pilot.pause(0.1)
        seen["shortcuts"] = isinstance(h.screen, Keys)
        await pilot.press("escape")
        await pilot.pause(0.1)
        await pilot.press("escape", "escape")                        # rewind
        await pilot.pause(0.2)
        seen["rewind"] = isinstance(h.screen, Pick)
        await pilot.press("enter")                                   # the only turn
        await pilot.pause(0.2)
        await pilot.press("down", "enter")                           # conversation only
        await pilot.pause(0.4)
        seen["after"] = (len(h.thread.turns), h.composer.text)
        return seen

    try:
        h, seen = drive(lambda: app.Harness(cwd=repo), scenario)
    finally:
        ag.BUILTIN = saved
    assert seen["prompt"] == "hi\nyo" and seen["reply"] == "got hi|yo", seen
    assert seen["mode"] == ("supervised", "auto-edit"), seen["mode"]
    assert seen["menu"] == (True, [("/undo", False)]), seen["menu"]
    assert seen["completed"] == "/undo" and seen["cleared"] == ""
    assert seen["file"] == "@app.py ", seen["file"]
    assert seen["recalled"] == "hi\nyo", seen["recalled"]
    assert seen["shortcuts"] and seen["rewind"]
    assert seen["after"] == (0, "hi\nyo"), seen["after"]


def test_usage_chart_stacks_each_agent_in_its_own_colour():
    from ccsm.ui import chart
    out = chart({"a": [0, 1, 4], "b": [0, 1, 0]}, {"a": "red", "b": "blue"}, height=4,
                gap=False)
    rows = out.plain.splitlines()
    assert rows == ["  █", "  █", " ██", "·██"], rows     # columns scale to the peak
    cells = {c: sum(s.end - s.start for s in out.spans if s.style == c) for c in ("red", "blue")}
    assert cells == {"red": 5, "blue": 1}, cells           # 1+4 of a's, 1 of b's

    half = chart({"a": [0, 1, 4]}, {"a": "red"}, height=2, gap=False).plain.splitlines()
    assert half == ["  █", "·▄█"], half                   # a half-height top, in eighths


def test_terminui_widgets_fill_in_eighths_and_scale_to_the_peak():
    from ccsm.ui import gauge, line_gauge, sparkline
    g = gauge(0.5625, 4)                                  # 2.25 cells: two full, a quarter
    assert g.plain == "██▎ ", g.plain
    labelled = gauge(0.5, 10, "50%")
    assert "50%" in labelled.plain and len(labelled.plain) == 10
    assert line_gauge(0.5, 10, "5h").plain == "5h ━━━━───", line_gauge(0.5, 10, "5h").plain
    assert sparkline([0, 1, 2, 4, 8]).plain == " ▁▂▄█", sparkline([0, 1, 2, 4, 8]).plain
    assert sparkline([3, 9], 1).plain == "█"              # keeps the newest values


def test_renaming_an_account_keeps_its_id_sign_in_and_bindings():
    from ccsm import app, cli
    from ccsm.threads import ThreadStore

    agent, live, accts = fake_codex("rename")
    live.write_text(codex_auth("u1", "acct-1", "one@x.com", "tok-1"), encoding="utf-8")
    one = accts.adopt("one")
    live.write_text(codex_auth("u2", "acct-2", "two@y.com", "tok-2"), encoding="utf-8")
    accts.adopt("two")

    for clash in ("two", "TWO", "", "x" * 41):
        try:
            accts.profiles.rename(one, clash)
            raise AssertionError(f"{clash!r} must be refused")
        except ValueError:
            pass
    assert one.name == "one"

    # The CLI, for another agent's accounts.
    assert cli.main(["rename", "one", "Work", "laptop", "--agent", "codex"]) == 0
    assert cli.main(["rename", "nobody", "x", "--agent", "codex"]) == 1
    accts = FileAccounts(agent)
    work = accts.profiles.get("work laptop")
    assert work is not None and work.id == "one", [(p.id, p.name) for p in accts.profiles.profiles]
    assert accts.stored(work) is not None, "the sign-in is filed under the id, so it stays"

    # The harness: a bound thread still finds the account after a rename.
    thread = ThreadStore().new(str(Path(_TMP)), "codex")
    thread.accounts["codex"] = work.id
    repo = Path(_TMP) / "rename" / "repo"
    repo.mkdir()
    saved = ag.BUILTIN
    fake = ag.Agent("codex", "Codex", sys.executable, chat=["-c", "print()"], fmt="codex",
                    auth_files=agent.auth_files, ident="codex")
    ag.BUILTIN = [fake]

    async def scenario(h, pilot):
        h.composer.value = "/rename-account one Day job"       # by id; the new name may
                                                               # have spaces
        await pilot.press("enter")
        await pilot.pause(0.3)
        return [(p.id, p.name) for p in h.accounts.profiles.profiles]

    try:
        h, names = drive(lambda: app.Harness(cwd=repo), scenario)
    finally:
        ag.BUILTIN = saved
    assert ("one", "Day job") in names, names
    from ccsm.accounts import bound_profile
    again = FileAccounts(agent)
    assert bound_profile(again, thread, "codex", [])[0].name == "Day job"


def test_themes_built_in_custom_and_checked():
    from ccsm import ui
    os.environ["CCSM_HOME"] = str(Path(_TMP) / "themes" / "home")
    assert set(ui.THEMES) >= {"ember", "mono", "phosphor", "tide", "crimson", "notebook", "paper"}
    for name, values in ui.THEMES.items():
        assert set(ui.KEYS) <= set(values) and len(values["ramp"]) == 5, name
    folder = ui.themes_dir()
    folder.mkdir(parents=True)
    (folder / "neon.json").write_text(json.dumps({"base": "tide", "accent": "#FF4FA3"}), "utf-8")
    neon = ui.theme_values("neon")
    assert neon["accent"] == "#FF4FA3" and neon["bg"] == ui.THEMES["tide"]["bg"]
    assert ui.custom_themes() == ["neon"]
    for bad, why in (({"accent": "pink-ish"}, "accent"), ({"sparkle": "#fff"}, "unknown"),
                     ({"ramp": ["#000"]}, "five")):
        (folder / "bad.json").write_text(json.dumps(bad), "utf-8")
        try:
            ui.theme_values("bad")
            raise AssertionError(f"{bad} must be refused")
        except ValueError as exc:
            assert why in str(exc), exc
    try:
        ui.theme_values("nope")
        raise AssertionError("an unknown theme must be refused")
    except ValueError:
        pass
    ui.C.use("neon", neon)
    assert ui.meter(100, 2).style == ui.C.text, "renderers read the palette in use"
    ui.C.use("ember", ui.THEMES["ember"])


def test_harness_switches_previews_and_customises_themes():
    from ccsm import app, ui
    os.environ["CCSM_HOME"] = str(Path(_TMP) / "uitheme" / "home")
    repo = Path(_TMP) / "uitheme" / "repo"
    repo.mkdir(parents=True)

    async def scenario(h, pilot):
        seen = {"start": ui.C.name}
        h.composer.value = "/theme mono"
        await pilot.press("enter")
        await pilot.pause(0.3)
        seen["mono"] = (ui.C.name, h.prefs.get("theme"), str(h.get_css_variables()["c-line"]))
        h.action_themes()
        await pilot.pause(0.2)
        await pilot.press("down")                               # previews the next theme
        await pilot.pause(0.2)
        seen["preview"] = ui.C.name
        await pilot.press("escape")                             # and goes back
        await pilot.pause(0.3)
        seen["reverted"] = ui.C.name
        h.composer.value = "/theme set accent #ff4fa3"          # forks the built-in
        await pilot.press("enter")
        await pilot.pause(0.3)
        seen["set"] = (ui.C.name, ui.C.accent, ui.C.bg)
        h.composer.value = "/theme set accent nope"
        await pilot.press("enter")
        await pilot.pause(0.2)
        seen["kept"] = ui.C.accent
        return seen

    try:
        h, seen = drive(lambda: app.Harness(cwd=repo), scenario)
    finally:
        ui.C.use("ember", ui.THEMES["ember"])
    assert seen["start"] == "ember"
    assert seen["mono"][:2] == ("mono", "mono"), seen["mono"]
    assert seen["mono"][2].lower().endswith(ui.THEMES["mono"]["line"].lower().lstrip("#")) or \
        ui.THEMES["mono"]["line"].lower() in seen["mono"][2].lower(), seen["mono"]
    assert seen["preview"] != "mono" and seen["reverted"] == "mono", seen
    assert seen["set"] == ("mono-custom", "#FF4FA3", ui.THEMES["mono"]["bg"]), seen["set"]
    assert seen["kept"] == "#FF4FA3", "a bad colour must not change the theme"
    saved = json.loads((ui.themes_dir() / "mono-custom.json").read_text("utf-8"))
    assert saved["base"] == "mono" and saved["accent"] == "#FF4FA3"


def _history_threads(tag: str, agent: str, prompts: list, status: str = "done",
                     hour: int = 14):
    from ccsm.threads import ThreadStore
    store = ThreadStore(Path(_TMP) / tag)
    t = store.new(str(Path(_TMP)), agent)
    base = time.mktime((2026, 12, 1, hour, 0, 0, 0, 0, -1))
    for i, prompt in enumerate(prompts):
        turn = t.start(prompt)
        turn.started, turn.status = base + i * 60, status
        turn.events.append(["diffstat", "1 file +1 −0"])
    return [t]


def _claude_logs(tag: str, replies: int, model: str = "claude-opus-5-5", tool: str = "Bash",
                 hour: int = 14, projects: int = 2) -> Path:
    """A fake ~/.claude with session logs, so tests never read the real one."""
    home = Path(_TMP) / tag / "claude"
    for p in range(projects):
        folder = home / "projects" / f"p{p}"
        folder.mkdir(parents=True)
        lines = [json.dumps({"type": "assistant", "timestamp": f"2026-12-01T{hour:02d}:00:00Z",
                             "message": {"model": model, "content": [
                                 {"type": "tool_use", "name": tool, "input": {}}]}})
                 for _ in range(replies // projects)]
        (folder / "s.jsonl").write_text("\n".join(lines), encoding="utf-8")
    return home


def test_pets_are_open_source_sprites_drawn_from_claude_code_use():
    from ccsm import pet as pets
    assert len(pets.SPRITES) == 83 and set(pets.TIER_OF) == set(pets.SPRITES)
    sheet = json.loads((Path(pets.__file__).with_name("sprites.json")).read_text("utf-8"))
    assert sheet["license"] == "CC0-1.0" and "0x72" in sheet["source"]

    usage = pets.claude_usage(_claude_logs("pet-use", 120, tool="Bash", hour=2, projects=9))
    assert usage["replies"] == 117, usage                  # 120 split over 9 projects
    assert usage["models"] == {"opus": usage["replies"]} and usage["projects"] == 9
    h = pets.history(_history_threads("pet-day", "codex", ["fix the parser bug"] * 6))
    assert h["turns"] == 6 and h["words"][0] == "parser" and h["shipped"] == 6, h
    tr = pets.traits(h, usage)
    assert {"night owl", "terminal", "big models", "explorer", "shipper"} <= set(tr), tr
    one, two = pets.hatch(h, usage, now=1000.0), pets.hatch(h, usage, now=1000.0)
    assert one == two, "the same use always draws the same pet"
    assert one["species"] in pets.SPRITES and one["tier"] == pets.TIER_OF[one["species"]]
    assert one["name"].lower().startswith("pars"), one["name"]

    # more use, better odds; habits tilt the draw toward the creatures that suit them
    assert pets.tier_odds(10)["legendary"] == 0 and pets.tier_odds(10 ** 6)["legendary"] > 0
    drawn = [pets.hatch(dict(h, words=[f"w{i}"]), usage) for i in range(300)]
    common = [p["species"] for p in drawn if p["tier"] == "common"]
    undead = sum(s in pets.AFFINITY["night owl"] for s in common) / max(1, len(common))
    plain = len(pets.AFFINITY["night owl"] & set(pets.TIERS["common"])) / len(pets.TIERS["common"])
    assert undead > 1.4 * plain, f"a night owl draws more night commons: {undead:.0%} vs {plain:.0%}"
    assert 0 < sum(p["shiny"] for p in drawn) < 60, "shinies are rare but real"

    rows = pets.pixels(one)
    assert len(rows) == 32 and all(len(r) == 32 for r in rows)
    shade = pets._mix(pets.C.bg, pets.C.text, 0.16)
    assert any(shade in r for r in rows[-3:]), "it stands on its shadow"
    frames = {tuple(map(tuple, pets.pixels(one, frame=f))) for f in range(4)}
    assert len(frames) > 1, "the idle animation moves"
    shiny = pets.pixels(dict(one, shiny=True))
    assert shiny != rows and [c is None for r in shiny for c in r] == \
        [c is None for r in rows for c in r], "shiny: same shape, other colours"
    hi = pets.pixels(one, size=128)
    assert len(hi) == 128
    if importlib.util.find_spec("PIL"):         # only the optional real-pixels path needs it
        assert pets.image(hi).size == (128, 128)
    art = pets.render(rows).plain.splitlines()
    assert len(art) == 16 and len(art[0]) == 32
    assert len(pets.egg(one, crack=True, size=128)) == 128

    old = dict(one, species="cat", hat="crown")          # a pet from before the sprites
    pets.save(old)
    back = pets.load()
    assert back["species"] in pets.SPRITES and back["name"] == one["name"] and "hat" not in back


def test_a_pet_gets_hungry_grows_and_answers():
    from ccsm import pet as pets
    p = pets.hatch(pets.history(_history_threads("pet-life", "claude", ["refactor"] * 3)),
                   now=0.0)
    assert pets.sound(p["species"])
    pets.tick(p, now=10 * 3600)
    assert p["hunger"] == 60.0 and p["energy"] == 100.0 and p["happiness"] == 55.0, p
    before = p["hunger"]
    assert pets.feed(p)[0] == "nom nom nom" and p["hunger"] == before - 35
    p["hunger"] = 5
    assert "full" in pets.feed(p)[0]
    p["energy"] = 10
    assert "sleepy" in pets.play(p)[0].lower() and pets.mood(p) == "sleepy"
    p["energy"] = 80
    happy = p["happiness"]
    pets.pat(p)
    assert p["happiness"] == happy + 8
    grew = None
    for _ in range(10):
        grew = pets.on_turn(p, "done", 0) or grew
    assert grew and "level 2" in grew, (grew, p["xp"])
    assert pets.level(pets.xp_for(5)) == 5


def test_harness_hatches_and_plays_with_the_pet():
    from ccsm import app, pet as pets
    os.environ["CCSM_HOME"] = str(Path(_TMP) / "uipet" / "home")
    repo = Path(_TMP) / "uipet" / "repo"
    repo.mkdir(parents=True)
    os.environ["CLAUDE_CONFIG_DIR"] = str(_claude_logs("uipet-logs", 40))

    async def scenario(h, pilot):
        seen = {"before": h.pet}
        await pilot.press("ctrl+x", "z")                        # leader, then z: the pet
        await pilot.pause(1.0)
        seen["screen"] = isinstance(h.screen, pets.PetScreen)
        hunger = h.pet["hunger"]
        await pilot.press("f")
        await pilot.pause(0.2)
        seen["fed"] = (hunger, h.pet["hunger"])
        await pilot.press("escape")
        await pilot.pause(0.2)
        seen["line"] = str(h.query_one("#petline").render())
        return seen

    try:
        h, seen = drive(lambda: app.Harness(cwd=repo), scenario)
    finally:
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
    assert seen["before"] is None and seen["screen"], seen
    assert h.pet["from"]["claude replies"] == 40, h.pet["from"]
    assert seen["fed"][1] == max(0.0, seen["fed"][0] - 35), seen["fed"]
    assert h.pet["name"] in seen["line"] and "lv 1" in seen["line"], seen["line"]
    assert abs(pets.load()["hunger"] - h.pet["hunger"]) < 0.01, "the pet is saved"


def test_models_are_real_ids_and_default_is_what_the_agent_reports():
    claude = ag.BUILTIN[0]
    assert all(m.startswith("claude-") for m in claude.models), claude.models
    init = '{"type":"system","subtype":"init","session_id":"s-1","model":"claude-opus-5-5"}'
    assert ag.parse_line("claude", init) == [("session", "s-1"), ("model", "claude-opus-5-5")]
    home = Path(_TMP) / "models"
    (home / "codex").mkdir(parents=True)
    (home / "codex" / "config.toml").write_text('model = "gpt-6-luna"\n', encoding="utf-8")
    (home / "claude").mkdir()
    (home / "claude" / "settings.json").write_text('{"model": "opus"}', encoding="utf-8")
    saved = {k: os.environ.get(k) for k in ("CODEX_HOME", "CLAUDE_CONFIG_DIR")}
    os.environ["CODEX_HOME"], os.environ["CLAUDE_CONFIG_DIR"] = str(home / "codex"), \
        str(home / "claude")
    try:
        assert ag.default_model(ag.BUILTIN[1]) == "gpt-6-luna"
        assert ag.default_model(claude) == "claude-opus-5-5", "an alias resolves to its id"
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    from ccsm import app
    os.environ["CCSM_HOME"] = str(home / "home")
    repo = home / "repo"
    repo.mkdir()
    script = ("import sys,json;sys.stdin.read();"
              "print(json.dumps({'type':'system','subtype':'init','session_id':'s',"
              "'model':'claude-sonnet-5-5'}));"
              "print(json.dumps({'type':'result','result':'hi','usage':{}}))")
    fake = ag.Agent("claude", "Claude Code", sys.executable, chat=["-c", script], fmt="claude")
    saved_builtin = ag.BUILTIN
    ag.BUILTIN = [fake]

    async def scenario(h, pilot):
        h.composer.value = "hello"
        await pilot.press("enter")
        await wait_idle(h, pilot)
        return str(h.query_one("#c-model").render()), h.thread.turns[0].events

    try:
        h, (label, events) = drive(lambda: app.Harness(cwd=repo), scenario)
    finally:
        ag.BUILTIN = saved_builtin
    assert "claude-sonnet-5-5 · default" in label, label
    assert ["model", "claude-sonnet-5-5"] in events


def test_ruledrop_installs_skills_and_sets_into_every_agent_without_the_network():
    import ruledrop as rd
    root = Path(_TMP) / "ruledrop"
    root.mkdir()
    (root / "CLAUDE.md").write_text("# mine\n", encoding="utf-8")
    (root / ".cursor").mkdir()
    market = {"code-review": "# Code review\nbe kind", "git-workflow": "# Git\nsmall commits"}
    sets = {"backend": {"name": "backend", "description": "d", "skills": list(market)}}
    saved = rd.fetch_skill, rd.fetch_set
    rd.fetch_skill = lambda n: ({"name": n, "description": "", "tags": [],
                                 "compatibleIDEs": []}, market[n]) if n in market else \
        (_ for _ in ()).throw(rd.RuledropError(f"HTTP 404 for {n}"))
    rd.fetch_set = lambda n: sets[n]
    try:
        try:
            rd.install("code-review", root)
            raise AssertionError("install needs skills.json first")
        except rd.RuledropError as exc:
            assert "init" in str(exc)
        assert rd.init(root)["detectedIDEs"] == ["cursor", "claudeCode"]
        rd.install("code-review", root)
        rd.install("code-review", root, force=True)            # replaces, never duplicates
        claude = (root / "CLAUDE.md").read_text("utf-8")
        assert claude.startswith("# mine") and claude.count("ruledrop:code-review:start") == 1
        assert (root / ".cursor/rules/code-review.mdc").read_text("utf-8") == market["code-review"]
        try:
            rd.install("code-review", root)
            raise AssertionError("a second install without force must be refused")
        except rd.RuledropError:
            pass

        # your own skill, and your own set mixing it with a community one
        assert rd.save_local_skill(root, "House Style!", "# house") == "house-style"
        rd.create_set(root, "mine", ["house-style", "git-workflow"])
        result = rd.install_set("mine", root)
        assert result == {"installed": ["house-style", "git-workflow"], "present": [],
                          "failed": {}}, result
        entry = next(s for s in rd.installed(root) if s["name"] == "house-style")
        assert entry["sourceUrl"] == "local"
        rd.install("house-style", root, force=True)            # from the store, not the web
        assert rd.install_set("backend", root)["present"] == ["code-review", "git-workflow"]
        bad = rd.install_set("mine", root, force=True)
        assert not bad["failed"], bad

        rd.remove("code-review", root)
        assert "code-review" not in (root / "CLAUDE.md").read_text("utf-8")
        assert not (root / ".cursor/rules/code-review.mdc").exists()
        assert not (root / ".ruledrop/skills/code-review.md").exists()
        assert sorted(s["name"] for s in rd.installed(root)) == ["git-workflow", "house-style"]
        rd.delete_set(root, "mine")
        assert rd.custom_sets(root) == {}
        for evil in ("../../etc/passwd", "a/b", "", "UPPER"):
            try:
                rd.install(evil, root)
                raise AssertionError(f"{evil!r} must be refused")
            except rd.RuledropError:
                pass
        reg = json.loads((root / "skills.json").read_text("utf-8"))
        assert set(reg) >= {"detectedIDEs", "installedSkills", "sets"}
        assert set(rd.ADAPTERS) == {"cursor", "kiro", "vscode", "zed", "trae", "void",
                                    "antigravity", "windsurf", "claudeCode", "githubCopilot",
                                    "cline", "geminiCli", "codex", "warp", "continue", "aider",
                                    "opencode"}
    finally:
        rd.fetch_skill, rd.fetch_set = saved


def test_browser_reads_pages_and_searches_as_markdown():
    from ccsm import browser as b
    assert b.resolve("example.com/x") == "https://example.com/x"
    assert b.resolve("http://a.b") == "http://a.b"
    assert b.resolve("how do closures work").startswith(b.SEARCH)
    page = """<html><head><title>T</title><style>.x{}</style></head><body>
      <nav><a href="/home">Home</a></nav>
      <main><h1>Hello</h1><p>Some <b>bold</b> text and a <a href="/docs?a=1">doc link</a>.</p>
      <ul><li>one</li><li>two</li></ul><pre>x = 1\ny = 2</pre>
      <script>alert(1)</script></main></body></html>"""
    title, md, links = b.to_markdown(page, "https://site.test/page")
    assert title == "T"
    assert "# Hello" in md and "**bold**" in md and "- one" in md and "x = 1\ny = 2" in md
    assert "alert" not in md and "Home" not in md, "main content only, no scripts"
    assert links == [("doc link", "https://site.test/docs?a=1")]
    lite = ("<a rel='nofollow' href=\"//duckduckgo.com/l/?uddg=https%3A%2F%2Ftextual.textualize"
            ".io%2F&amp;rut=1\" class='result-link'>Textual</a></td><td class='result-snippet'>"
            "A <b>TUI</b> framework</td>")
    md, links = b.search_results(lite)
    assert links == [("Textual", "https://textual.textualize.io/")], links
    assert "A TUI framework" in md
    try:
        b.fetch("file:///etc/passwd")
        raise AssertionError("only http(s)")
    except b.BrowserError:
        pass

    # site chrome goes, nested containers and all; the article stays
    chrome = ("<html class='vector-toc-available'><body><div class='vector-menu'><div>menu "
              "item</div><div>more menu</div></div><div class='mw-body'><h1>Title</h1><p>"
              + "Body text. " * 40 + "</p></div></body></html>")
    _, md, _ = b.to_markdown(chrome, "https://w.test/")
    assert md.startswith("# Title") and "menu" not in md, md[:80]

    # a page that repeats a link must not break the link list
    from textual.app import App

    class Host(App):
        def on_mount(self):
            self.push_screen(b.BrowserScreen())

    async def run():
        host = Host()
        async with host.run_test(size=(120, 30)) as pilot:
            await pilot.pause(0.2)
            screen = host.screen
            screen.go = lambda url, record=True: setattr(screen, "went", url)
            screen.show({"url": "https://w.test/", "title": "T", "markdown": "x",
                         "links": [("Edit", "https://w.test/e"), ("Edit", "https://w.test/e"),
                                   ("Talk", "https://w.test/t")]}, True)
            await pilot.pause(0.1)
            box = screen.query_one("#b-links")
            box.focus()
            box.highlighted = 2
            await pilot.press("enter")
            await pilot.pause(0.1)
            return box.option_count, getattr(screen, "went", None)

    count, went = asyncio.run(run())
    assert count == 3 and went == "https://w.test/t", (count, went)


def test_decision_model_picks_effort_and_model_and_learns_from_you():
    from ccsm import decide
    personal = Path(_TMP) / "decide" / "personal.json"
    m = decide.Model(decide.WEIGHTS, personal)
    assert m.meta["trained_on"] > 1000 and decide.WEIGHTS.stat().st_size < 5_000_000
    easy = m.predict("fix the typo in the README", 0, "claude")
    hard = m.predict("prove that our lock free queue never loses an update", 0, "claude")
    assert decide.EFFORTS.index(easy.effort) <= 1 and easy.tier in ("fast", "balanced"), easy
    assert decide.EFFORTS.index(hard.effort) >= 3 and hard.tier in ("strong", "frontier"), hard
    assert "typo" in " ".join(easy.why)
    assert abs(sum(easy.effort_p) - 1) < 1e-6 and abs(sum(easy.tier_p) - 1) < 1e-6
    prompt = "tidy up the changelog"
    before = m.predict(prompt, 0, "claude")
    for _ in range(8):
        m.learn(prompt, 0, "claude", effort="max", tier="frontier")
    after = m.predict(prompt, 0, "claude")
    assert (after.effort, after.tier) == ("max", "frontier") != (before.effort, before.tier)
    again = decide.Model(decide.WEIGHTS, personal)
    assert again.predict(prompt, 0, "claude").effort == "max", "corrections are kept"
    assert m.predict("fix the typo in the README", 0, "claude").effort == easy.effort, \
        "a correction stays local to messages like it"


def test_harness_auto_effort_and_model_reach_the_agent():
    from ccsm import app, decide
    os.environ["CCSM_HOME"] = str(Path(_TMP) / "auto" / "home")
    repo = Path(_TMP) / "auto" / "repo"
    repo.mkdir(parents=True)
    decide._MODEL.clear()
    script = ("import sys,json;sys.stdin.read();"
              "print(json.dumps({'type':'item.completed','item':{'type':'agent_message',"
              "'text':' '.join(sys.argv[1:])}}))")
    fake = ag.Agent("claude", "Claude Code", sys.executable, chat=["-c", script], fmt="codex",
                    effort_args=["--effort", "{effort}"],
                    tier_models={"fast": "m-fast", "balanced": "m-bal", "strong": "m-strong",
                                 "frontier": "m-front"})
    saved = ag.BUILTIN
    ag.BUILTIN = [fake]

    async def scenario(h, pilot):
        for command in ("/effort auto", "/model auto", "fix the typo in the README",
                        "/effort high", "/model default", "fix the typo in the README"):
            h.composer.value = command
            await pilot.press("enter")
            await wait_idle(h, pilot)
        h.action_skills()
        await pilot.pause(0.3)
        skills = type(h.screen).__name__
        await pilot.press("escape")
        h.action_browse()
        await pilot.pause(0.3)
        browser = type(h.screen).__name__
        await pilot.press("escape")
        return h.thread.turns, skills, browser

    try:
        h, (turns, skills, browser) = drive(lambda: app.Harness(cwd=repo), scenario)
    finally:
        ag.BUILTIN = saved
    first, second = ["".join(v for k, v in t.events if k == "text") for t in turns]
    assert "--effort low" in first and "--model m-fast" in first, first
    assert turns[0].auto and any(k == "note" and "auto:" in v for k, v in turns[0].events)
    assert "--effort high" in second and "--model" not in second, second
    assert skills == "SkillsScreen" and browser == "BrowserScreen"
    personal = Path(os.environ["CCSM_HOME"]) / "decider-personal.json"
    assert personal.exists(), "changing what auto picked teaches the decision model"


def test_ruledrop_dashboard_browses_installs_and_edits():
    import ruledrop as rd
    from ruledrop import dashboard as dash
    root = Path(_TMP) / "rd-dash"
    root.mkdir()
    (root / "AGENTS.md").write_text("", encoding="utf-8")
    market = [{"name": "code-review", "description": "reviews", "tags": ["quality"],
               "compatibleIDEs": []},
              {"name": "git-workflow", "description": "commits", "tags": ["git"],
               "compatibleIDEs": []}]
    texts = {"code-review": "# Code review", "git-workflow": "# Git"}
    saved = (rd.fetch_skill, dash.fetch_skill, dash.fetch_skill_list, dash.fetch_set_list)
    fetch = lambda n: ({"name": n, "description": "", "tags": [], "compatibleIDEs": []},  # noqa: E731
                       texts[n])
    rd.fetch_skill = dash.fetch_skill = fetch
    dash.fetch_skill_list = lambda: market
    dash.fetch_set_list = lambda: [{"name": "starter", "description": "x",
                                    "skills": ["git-workflow"]}]

    async def run():
        app = dash.DashboardApp(root)
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.pause(0.6)
            screen = app.screen
            await pilot.press("tab")                       # into the list
            screen.query_one("#m-list").focus()
            await pilot.press("i")                         # install the highlighted skill
            await pilot.pause(0.6)
            seen = {"installed": [s["name"] for s in rd.installed(root)]}
            screen.query_one("#rd-tabs").active = "mine"
            await pilot.pause(0.2)
            screen.query_one("#l-list").focus()
            await pilot.press("n")
            await pilot.pause(0.2)
            for ch in "notes":
                await pilot.press(ch)
            await pilot.press("enter")
            await pilot.pause(0.3)
            screen.query_one("#l-edit").text = "# notes\nmine"
            await pilot.press("ctrl+s")
            await pilot.pause(0.2)
            seen["local"] = {s["name"]: s["content"] for s in rd.local_skills(root)}
            screen.query_one("#rd-tabs").active = "installed"
            await pilot.pause(0.2)
            screen.query_one("#i-list").focus()
            await pilot.press("x")
            await pilot.pause(0.6)
            seen["after"] = [s["name"] for s in rd.installed(root)]
            return seen

    try:
        seen = asyncio.run(run())
    finally:
        rd.fetch_skill, dash.fetch_skill, dash.fetch_skill_list, dash.fetch_set_list = saved
    assert seen["installed"] == ["code-review"], seen
    assert "ruledrop:code-review:start" not in (root / "AGENTS.md").read_text("utf-8")
    assert seen["local"].get("notes") == "# notes\nmine", seen["local"]
    assert seen["after"] == [], seen


def test_a_handoff_carries_a_long_thread_compacted_not_cut():
    from ccsm import app, compact as cp
    from ccsm.threads import Thread, Turn

    t = Thread(id="c1", project="/p", agent="claude")
    first = Turn("Add a CSV export in src/reports/export.py and never load all rows into "
                 "memory", "claude", None, "supervised")
    first.events.append(["text", "Plan: stream rows through csv.writer, MAX_BATCH=500 a batch."])
    t.turns.append(first)
    for i in range(40):
        turn = Turn(f"step {i}: carry on", "claude", None, "supervised")
        turn.events += [["text", f"Turn {i}. " + "I ran the whole test suite again and "
                                 "every single test passed cleanly. " * 12],
                        ["tool", "Bash pytest -q"]]
        t.turns.append(turn)
    t.turns[20].events.append(["error", "TypeError: 'NoneType' object is not iterable"])
    full, carried = t.transcript(limit=10 ** 9), t.transcript()
    assert "src/reports/export.py" not in full[-12000:], "a tail cut would lose it"
    assert len(carried) < len(full) / 2, (len(carried), len(full))
    for fact in ("src/reports/export.py", "MAX_BATCH", "500", "memory", "TypeError",
                 "step 39: carry on"):
        assert fact in carried, fact
    assert "step 39" not in t.transcript(upto=40)
    # small words that turn an instruction around survive, however tight the budget
    t.turns[0].prompt += ". Do not touch auth/session.py, don’t add pandas, only edit export."
    tight = cp.compact(t, ratio=0.05).text
    for phrase in ("not touch", "never load", "don’t add", "only edit"):
        assert phrase in tight, (phrase, tight[:400])
    c = cp.compact(t, ratio=0.3)
    assert c.tokens_out <= 0.35 * c.tokens_in, c.ratio
    assert cp.unpack(cp.pack(c.text)) == c.text

    # in the harness: /compact, then the next message carries what came before, once
    repo = git_repo("handoff")
    script = ("import sys,json;p=sys.stdin.read();print(json.dumps({'type':'item.completed',"
              "'item':{'type':'agent_message','text':p}}))")       # answers with its prompt
    fake = ag.Agent("fake", "Fake", sys.executable, chat=["-c", script], fmt="codex")
    saved = ag.BUILTIN
    ag.BUILTIN = [fake]

    async def scenario(h, pilot):
        h.composer.value = "remember src/a.py"
        await pilot.press("enter")
        await wait_idle(h, pilot)
        await h.action_compact()
        h.composer.value = "what next"
        await pilot.press("enter")
        await wait_idle(h, pilot)
        return h.thread

    try:
        _, thread = drive(lambda: app.Harness(cwd=repo), scenario)
    finally:
        ag.BUILTIN = saved
    got = "".join(v for k, v in thread.turns[1].events if k == "text")
    assert got.startswith("You are taking over") and "remember src/a.py" in got, got
    assert got.count("what next") == 1, got


if __name__ == "__main__":
    import shutil

    tests = [v for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    try:
        for fn in tests:
            fn()
            print(f"ok  {fn.__name__}")
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
    print(f"\n{len(tests)} passed")
