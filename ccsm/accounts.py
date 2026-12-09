"""Accounts - the same adopt / add / switch / remove / redeem verbs for every agent.

Claude Code keeps its proven path (switcher.py: two files, harvest, verify, roll back).
Every other agent's account is just the auth files it reads at startup, so a FileAccounts
switch is the same shape, smaller:

  lock -> harvest the live files back to their owner -> refuse to overwrite an account
  ccsm does not hold -> publish the target's files -> re-read to confirm -> roll back on
  any failure -> mark active

Redeem is a switch the user asks for: to whichever account has the most of its window
left, counting a window whose reset time has passed as full. ccsm never does it alone.
"""

from __future__ import annotations

import json
import os
import shutil
import time

from . import auth, usage
from .agents import IDENTITY, Agent, codex_limits
from .credentials import (BACKUP_SUFFIX, _write_private, account_uuid, bundle_credentials,
                          clean_env, open_store, read_account)
from .profiles import OK, REVERIFY, Profile, ProfileStore, ccsm_home, runtime_dir, slugify
from .switcher import SwitchError, adopt, capture, ccsm_lock, owner_of, switch

BUNDLE_VERSION = 1


def _read(paths) -> dict:
    files = {}
    for path in paths:
        try:
            files[path.name] = path.read_text("utf-8")
        except OSError:
            files[path.name] = None
    return files


class FileAccounts:
    """Accounts for an agent whose sign-in is a few files on disk."""

    def __init__(self, agent: Agent) -> None:
        self.agent = agent
        self.profiles = ProfileStore(ccsm_home() / "agents" / agent.id)
        self.slots = self.profiles.home / "store"
        self._limits, self._limits_at = {}, 0.0

    # -- reading

    def live(self, home=None) -> dict:
        return {"version": BUNDLE_VERSION, "files": _read(self.agent.auth_paths(home))}

    def who(self, bundle) -> dict | None:
        files = (bundle or {}).get("files") or {}
        if not any(files.values()):
            return None
        return IDENTITY.get(self.agent.ident, IDENTITY["email"])(files)

    def stored(self, profile: Profile):
        return _load(self.slots / f"{profile.id}.json")

    def owner(self, bundle) -> Profile | None:
        me = self.who(bundle)
        if not me:
            return None
        for p in self.profiles.profiles:
            them = self.who(self.stored(p))
            if them and them["uid"] == me["uid"]:
                return p
        return None

    def live_owner(self) -> Profile | None:
        return self.owner(self.live())

    def live_present(self) -> bool:
        return self.who(self.live()) is not None

    def windows(self, profile: Profile) -> list:
        if self.agent.limits != "codex":
            return []
        if time.time() - self._limits_at > 5:      # one scan per sidebar redraw, not per row
            self._limits, self._limits_at = codex_limits(), time.time()
        me = self.who(self.stored(profile))
        rec = self._limits.get(me["uid"]) if me else None
        return rec["windows"] if rec else []

    # -- writing

    def _keep(self, profile: Profile, bundle: dict) -> None:
        _write_private(self.slots / f"{profile.id}.json", bundle)

    def _publish(self, bundle: dict) -> None:
        """Make the live files exactly what `bundle` says, including absent ones."""
        for path in self.agent.auth_paths():
            text = bundle["files"].get(path.name)
            backup = path.with_name(path.name + BACKUP_SUFFIX)
            if path.exists() and not backup.exists():
                shutil.copy2(path, backup)      # the pre-ccsm original, taken once
            if text is None:
                path.unlink(missing_ok=True)
            else:
                _write_private(path, text)

    def _harvest(self) -> str | None:
        """Agents refresh tokens in place, so the live copy is newer than the stored one."""
        live = self.live()
        owner = self.owner(live)
        if owner is None or self.stored(owner) == live:
            return None
        self._keep(owner, live)
        return f"kept {owner.name}'s refreshed sign-in"

    def _guard(self) -> None:
        if self.live_present() and self.live_owner() is None:
            raise SwitchError(f"the {self.agent.name} account signed in now is not enrolled "
                              f"in ccsm - adopt it first, or its sign-in would be lost")

    def _enrol(self, name: str, bundle: dict, make_active: bool) -> Profile:
        me = self.who(bundle)
        if not me:
            raise SwitchError(f"no {self.agent.name} account is signed in "
                              f"({', '.join(str(p) for p in self.agent.auth_paths())})")
        existing = self.profiles.get(name)
        already = self.owner(bundle)
        if already is not None and already is not existing:
            raise SwitchError(f"that account is already enrolled as '{already.id}'")
        if existing is not None and already is None and self.stored(existing):
            raise SwitchError(f"'{existing.id}' already holds a different account - "
                              f"remove it first or pick another name")
        profile = existing or self.profiles.add(name)
        self._keep(profile, bundle)
        profile.email, profile.plan = me.get("email"), me.get("plan") or profile.plan
        profile.auth_state, profile.last_verified = OK, time.time()
        if make_active:
            self.profiles.set_active(profile.id)
        self.profiles.save()
        return profile

    # -- verbs

    def adopt(self, name: str) -> Profile:
        with ccsm_lock(self.profiles.home):
            return self._enrol(name, self.live(), make_active=True)

    def switch(self, target: Profile) -> str:
        with ccsm_lock(self.profiles.home):
            note = self._harvest()
            self._guard()
            bundle = self.stored(target)
            want = self.who(bundle)
            if want is None:
                raise SwitchError(f"'{target.id}' has no stored sign-in - add it again")
            previous = self.live()
            if (self.who(previous) or {}).get("uid") == want["uid"]:
                self.profiles.set_active(target.id)
                self.profiles.save()
                return f"{target.name} is already active"
            try:
                self._publish(bundle)
                if (self.who(self.live()) or {}).get("uid") != want["uid"]:
                    raise SwitchError("the published sign-in did not land")
            except BaseException:
                self._publish(previous)
                raise
            target.auth_state = OK
            self.profiles.set_active(target.id)
            self.profiles.save()
        return f"{self.agent.name} now runs as {target.name}" + (f" ({note})" if note else "")

    def remove(self, profile: Profile) -> None:
        """Forget a stored sign-in. The live files are never touched."""
        (self.slots / f"{profile.id}.json").unlink(missing_ok=True)
        self.profiles.remove(profile)
        self.profiles.save()

    def add_plan(self, name: str):
        """(argv, env, finish) - run argv in the foreground, then finish() enrols it."""
        exe = self.agent.exe()
        if exe is None or self.agent.login is None:
            raise SwitchError(f"ccsm knows no sign-in command for {self.agent.name} - sign in "
                              f"with it yourself, then adopt")
        if self.agent.home_env:
            # A scratch home: the agent signs in there and the live account is untouched.
            scratch = self.profiles.home / "enroll" / slugify(name)
            scratch.mkdir(parents=True, exist_ok=True)

            def finish() -> Profile:
                try:
                    with ccsm_lock(self.profiles.home):
                        return self._enrol(name, self.live(scratch), make_active=False)
                finally:
                    shutil.rmtree(scratch, ignore_errors=True)   # never leave a token copy
            return [exe, *self.agent.login], {**os.environ, self.agent.home_env: str(scratch)}, \
                finish
        # The agent signs in over the live account, so keep that one first.
        with ccsm_lock(self.profiles.home):
            self._harvest()
            self._guard()
        return [exe, *self.agent.login], None, lambda: self.adopt(name)


class ClaudeAccounts:
    """Claude Code, through the existing switcher - same verbs as FileAccounts."""

    def __init__(self, agent: Agent) -> None:
        self.agent = agent
        self.profiles = ProfileStore()
        self.store = open_store(ccsm_home())
        if self.store.available()[0]:
            for profile in self.profiles.profiles:
                auth.quick_refresh(profile, self.store)
            self.profiles.save()

    def live_owner(self) -> Profile | None:
        if not self.store.available()[0]:
            return None
        return owner_of(self.store, self.profiles, self.store.read_live(runtime_dir()))

    def live_present(self) -> bool:
        return self.store.available()[0] and \
            bundle_credentials(self.store.read_live(runtime_dir())) is not None

    def windows(self, profile: Profile) -> list:
        rec = usage.load_limits().get(account_uuid(self.store.get(profile.id)) or "")
        found = rec.get("windows", {}) if isinstance(rec, dict) else {}
        return [{"label": label, "used": found[key]["used_percentage"],
                 "resets_at": found[key].get("resets_at")}
                for key, label in usage.WINDOWS if isinstance(found.get(key), dict)]

    def record(self, windows: dict) -> None:
        """File a reading Claude Code streamed during a turn under the live account."""
        live = read_account(runtime_dir())
        if live and windows:
            usage._file(live["accountUuid"], windows, "stream")

    def refresh_limits(self) -> None:
        usage.fetch_limits(self.profiles, self.store, runtime_dir())

    def adopt(self, name: str) -> Profile:
        return adopt(self.profiles, self.store, runtime_dir(), name)

    def switch(self, target: Profile) -> str:
        result = switch(self.profiles, target, self.store, runtime_dir())
        note = "; ".join(result["notes"])
        if result["already_active"]:
            return f"{target.name} is already active"
        return f"Claude Code now runs as {target.name}" + (f" ({note})" if note else "")

    def remove(self, profile: Profile) -> None:
        auth.logout(profile.enroll_dir)
        shutil.rmtree(profile.enroll_dir, ignore_errors=True)
        self.store.drop(profile.id)
        self.profiles.remove(profile)
        self.profiles.save()

    def add_plan(self, name: str):
        """Sign in (or re-sign in) one account in its own enrol dir, then store it."""
        ok, why = self.store.available()
        if not ok:
            raise SwitchError(why)
        profile = self.profiles.get(name) or self.profiles.add(name)
        self.profiles.save()

        def finish() -> Profile:
            auth.refresh(profile, profile.enroll_dir)
            if profile.auth_state == OK and capture(self.store, profile, profile.enroll_dir):
                self.profiles.save()
                if self.profiles.active is None:
                    switch(self.profiles, profile, self.store, runtime_dir())
                return profile
            profile.auth_state = REVERIFY
            self.profiles.save()
            raise SwitchError(f"{profile.name} was not stored - sign in again to retry")
        return auth.login_argv(profile.email), clean_env(profile.enroll_dir), finish


def accounts_for(agent: Agent):
    """The account manager for an agent, or None when ccsm cannot hold its accounts."""
    if agent.id == "claude":
        return ClaudeAccounts(agent)
    if agent.auth_files:
        return FileAccounts(agent)
    return None


def room(windows: list, now: float | None = None) -> float | None:
    """Percent left in the tightest window; a window past its reset time counts as full."""
    if not windows:
        return None
    now = time.time() if now is None else now
    return min(100.0 if w.get("resets_at") and w["resets_at"] <= now
               else max(0.0, 100.0 - w["used"]) for w in windows)


def redeem_pick(accounts, now: float | None = None):
    """(profile to switch to or None, why). Prefers staying put on a tie."""
    scored = [(room(accounts.windows(p), now), p) for p in accounts.profiles.profiles]
    known = [(s, p) for s, p in scored if s is not None]
    if not known:
        return None, "no limit readings yet - send a message or refresh limits first"
    best_score, best = max(known, key=lambda sp: sp[0])
    current = accounts.live_owner()
    mine = next((s for s, p in known if current is not None and p.id == current.id), None)
    if mine is not None and mine >= best_score:
        return None, f"{current.name} already has the most room ({mine:.0f}% left)"
    return best, f"{best.name} has {best_score:.0f}% left"


def _load(path):
    try:
        value = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None
