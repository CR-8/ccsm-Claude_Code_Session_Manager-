"""Checks for the harness: stream parsers, multi-agent accounts, limits, redeem, the UI.

Run either way:  python tests/test_harness.py   |   python -m pytest tests
No network and no real agent: every agent here is a fake pointed at a temp tree, and
CCSM_HOME / CCSM_RUNTIME are pinned there before ccsm is imported.
"""

import asyncio
import base64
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


def test_harness_streams_a_reply_into_the_chat():
    from textual.widgets import Input, Markdown, Static

    from ccsm import app

    script = ("import sys,json;p=sys.stdin.read().strip();"
              "print(json.dumps({'type':'thread.started','thread_id':'t-1'}));"
              "print(json.dumps({'type':'item.completed','item':{'type':'command_execution',"
              "'command':'ls'}}));"
              "print(json.dumps({'type':'item.completed','item':{'type':'agent_message',"
              "'text':'**hello** '+p}}))")
    fake = ag.Agent("fake", "Fake", sys.executable, chat=["-c", script], fmt="codex")
    saved = ag.BUILTIN
    ag.BUILTIN = [fake]
    try:
        async def drive():
            harness = app.Harness()
            async with harness.run_test(size=(120, 40)) as pilot:
                harness.query_one("#prompt", Input).value = "world"
                await pilot.press("enter")
                for _ in range(100):
                    await pilot.pause(0.05)
                    if harness.turn is None and harness.sessions:
                        break
                await pilot.pause(0.1)
                texts = [str(w.render()) for w in harness.query(Static)]
                markdown = [m.source for m in harness.query(Markdown)]
                return harness, texts, markdown

        harness, texts, markdown = asyncio.run(drive())
    finally:
        ag.BUILTIN = saved
    assert harness.sessions == {"fake": "t-1"}, "the session id must be kept for the next turn"
    assert any("› world" in t for t in texts)
    assert any("⚙ $ ls" in t for t in texts)
    assert any("**hello** world" in m for m in markdown), markdown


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
