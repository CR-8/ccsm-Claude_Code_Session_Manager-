<div align="center">

# ccsm

**One terminal harness for every coding agent, and all of their accounts.**

Chat with Claude Code, Codex, opencode, Gemini CLI or Grok from one UI. Keep several accounts
per agent, see how much of each usage window is left, and redeem a reset with one key.

[![tests](https://github.com/CR-8/ccsm-Claude_Code_Session_Manager-/actions/workflows/tests.yml/badge.svg)](https://github.com/CR-8/ccsm-Claude_Code_Session_Manager-/actions/workflows/tests.yml)
[![license](https://img.shields.io/badge/license-MIT-0B6E5F)](LICENSE)
[![python](https://img.shields.io/badge/python-3.9%2B-0B6E5F)](pyproject.toml)
[![dependencies](https://img.shields.io/badge/dependencies-textual-0B6E5F)](pyproject.toml)

[Documentation](https://cr-8.github.io/ccsm-Claude_Code_Session_Manager-/) ·
[The harness](#the-harness) ·
[Install](#installation) ·
[Commands](#command-reference) ·
[Security](SECURITY.md)

</div>

<p align="center"><a href="https://cr-8.github.io/ccsm-Claude_Code_Session_Manager-/ccsm-1.0.mp4"><img src="docs/ccsm-1.0.gif" alt="ccsm 1.0 in 21 seconds: the work account hits its 5-hour limit, /redeem moves to the personal account at 0%, five coding agents in one terminal, a turn rewound with esc esc, a reply compacted from 78 to 33 tokens for handoff, and the ccsm wordmark built from pixel cells" width="900"></a><br><sub>21 seconds. Click for the video with sound.</sub></p>

<p align="center"><img src="docs/harness.png" alt="ccsm: threads, agents and accounts on the left; a new thread's overview with a 24-hour usage chart on the right" width="900"></p>
<p align="center"><img src="docs/harness-thread.png" alt="A thread: the prompt, Claude Code's reply, folded tool calls, the turn's diff stat, and the @ file menu open in the composer" width="900"></p>

## New in 1.1

- **Handoff, compacted, not cut.** Switching agent, `/compact` and rewinding carry the whole
  conversation, compacted to its key words. Paths, names, numbers, errors, function calls
  and every word that turns an instruction around (`not`, `don't`, `only`, `unless`) are
  always kept.
- **83 pets**, from DungeonTileset II and Ninja Adventure (both CC0), up from 25.
- **Skills, a text browser, and automatic effort and model** per message, from a small
  local decision model.
- **Tested on Windows, macOS and Linux**, Python 3.9 and 3.12, on every push.
- [Release notes](https://github.com/CR-8/ccsm-Claude_Code_Session_Manager-/releases/tag/v1.1.0)

## What's in 1.0

- **One harness for every agent.** Claude Code, Codex, opencode, Gemini CLI and Grok run
  headless from one UI; Freebuff opens in its own. Threads persist, several run at once, and
  a thread can hand its conversation to another agent mid-way.
- **Every turn is undoable.** Hidden git checkpoints before and after each turn give a
  diff, undo / redo, and rewind to before any message (code, conversation or both).
- **Several accounts per agent.** Adopt, add, switch, remove; usage windows per account;
  redeem a reset by moving to the account with the most left.
- **An account per thread.** `/bind` runs a thread as one account while the live one stays;
  `/rule` sets a default per project and agent.
- **The keys you already know**, from Claude Code and opencode, and a new look: segmented
  meters, a stacked usage chart, a composer with an Ask / Edit / Full / Plan toggle.

## The harness

`ccsm` with no arguments opens it in the current folder. It is modelled on T3 Code's
control-surface idea, in a terminal: **threads** on the left, the conversation on the right,
and every agent you have installed behind it.

- **Threads persist, per project.** Each thread keeps its agent, model, permission mode, the
  agent's own session (your next message resumes it), and every turn. Several threads can
  work at once: they show under **WORKING** with a live timer, and you get a notification
  when a background one finishes. Pin, rename and archive them.
- **Every turn is checkpointed in git.** Before and after each turn ccsm snapshots the
  working tree into a hidden ref (`refs/ccsm/checkpoints/…`), through a private index, so
  your staging area is never touched and ignored files never enter it. The turn's footer
  shows `1 file +1 −1`. `ctrl+b` opens the diff pane (latest turn that changed something,
  then everything uncommitted). `/revert` puts the files back and returns the prompt to
  the composer to edit.
- **Worktrees, commit, push, PR.** `/worktree` gives a new thread its own branch and folder.
  `/commit [msg]`, `/push` and `/pr` (via `gh`) ship it.
- **Per-thread agent, model and permissions.** `ctrl+g` agent · `ctrl+f` model (Claude
  aliases, Codex's model cache, `opencode models`, `grok models`, or type any name) ·
  `ctrl+t` cycles **Supervised → Auto-accept edits → Full access → Plan**. Switch agent
  mid-thread and your next message hands the new agent the transcript so far.
- **Composer.** Messages sent while a turn runs are **queued**. `↑` `↓` recall earlier
  prompts. `!<command>` runs a shell command in the thread's folder.
- **Activity.** Tool calls fold into one collapsible line per run of tools. Each turn shows
  its duration, tokens and diff stat; the top bar shows the thread's tokens and context.
- **Accounts and limits.** The selected thread's agent's accounts sit under the threads,
  with their usage windows. `/limits` (`ctrl+l`) prints every account's windows. **Redeem**
  (`ctrl+r`) switches to the account with the most of its window left, counting a window
  whose reset time has passed as full. It only happens when you press it.
- **An account per thread.** `/bind <name>` runs this thread as that account while the
  live one stays as it is, so two threads can work as two accounts at the same time.
  `/rule <name>` makes an account the default for this project and agent; `/rules` lists
  them. Which account a turn uses: the thread's binding, else the first matching rule in
  `<ccsm home>/rules.json`, else the live account. Rules take globs:

  ```json
  [{"project": "D:/work/*", "agent": "claude", "account": "work"},
   {"project": "*", "agent": "codex", "account": "personal"}]
  ```

  Claude Code and Codex run a bound turn in a config folder of the account's own
  (`CLAUDE_CONFIG_DIR` / `CODEX_HOME` under `<ccsm home>/homes`). Everything in it except
  the sign-in links back to your real `~/.claude` or `~/.codex`, so sessions, settings,
  plugins and history stay shared, and a token the agent refreshes there goes back to
  ccsm's store. Gemini, Grok and Freebuff have no such folder, so a bound turn switches
  their live account first. Redeem on a bound thread moves the binding, not the live account.

| Agent | Chat | Accounts | Usage windows |
|---|---|---|---|
| Claude Code | `claude -p` stream-json | adopt · add · switch · remove (the proven path below) | 5h + week, live from every reply and from `/usage` |
| Codex | `codex exec --json` | adopt · add (scratch `CODEX_HOME`, live account untouched) · switch · remove | Codex's own reading per account, from its session logs |
| opencode | `opencode run --format json` | its own `opencode auth switch` / `login`, from the palette | - |
| Gemini CLI | `gemini -o stream-json` | adopt · add · switch · remove | - |
| Grok | `grok -p` streaming-json | adopt · add · switch · remove | - |
| Freebuff | launch only (no headless mode) | adopt · add · switch · remove | - |

**Keys** are the ones the agents already taught you: Claude Code's for composing and
running, opencode's `ctrl+p` palette and `ctrl+x` leader. `?` on an empty prompt shows them.

| key | does | from |
|---|---|---|
| `enter` · `shift+enter` `ctrl+j` `alt+enter` `\`+`enter` | send (queues while busy) · new line | Claude Code, opencode |
| `esc` · `esc esc` | stop the reply · rewind to before an earlier message (clears a draft) | Claude Code, Codex |
| `shift+tab` (`alt+m`) | permission mode: Ask → Edit → Full → Plan | Claude Code, opencode |
| `↑` `↓` · `ctrl+r` | earlier prompts · search them | Claude Code |
| `ctrl+g` · `ctrl+s` | write the prompt in `$EDITOR` · stash the draft | Claude Code |
| `ctrl+o` | expand every tool call | Claude Code |
| `alt+p` | model | Claude Code |
| `ctrl+c` · `ctrl+d` ×2 | stop, then clear, then press again to quit · quit | Claude Code |
| `ctrl+p` · `ctrl+n` · `pgup` `pgdn` | command palette · new thread · scroll | opencode |
| `/` `@` `!` | command menu · file mention (tab completes) · shell | all of them |

`ctrl+x`, then: `n` new · `l` threads · `g` rewind · `1`-`9` jump to a thread · `p` pin ·
`x` export · `b` sidebar · `a` agent · `m` model · `c` compact · `e` editor · `o` open in the
agent's own UI · `y` copy reply · `u` undo turn · `r` redo · `d` diff · `w` worktree ·
`s` status · `R` redeem · `h` help · `q` quit.

**Slash commands** (type `/` for the menu): `/new` `/clear` `/resume` `/rewind` `/undo`
`/redo` `/compact` · `/model` `/agent` `/mode` `/plan` · `/review` `/init` · `/diff` ·
`/status` `/usage` `/redeem` · `/bind` `/unbind` `/rule` `/rules` · `/switch` `/adopt` `/add`
`/remove` `/rename-account` · `/effort` `/skills` `/browse` `/theme` `/pet` · `/worktree` `/commit` `/push` `/pr` · `/export` `/copy` `/editor` · `/rename`
`/pin` `/archive` · `/open` · `/help` `/exit`. `/clear` starts a new thread, as in Claude
Code; `/compact` keeps the thread and starts a fresh agent session that carries the
conversation. Undo and rewind keep what they replaced, so `/redo` brings it back.

**Handing a thread over.** `/compact`, switching agent, and rewinding the conversation all
start a fresh session, and your next message carries the conversation so far. Up to 12,000 characters go
across whole. Longer threads are compacted, not cut (`ccsm/compact.py`): your messages stay
near whole and the latest one whole; paths, names, numbers and errors are always kept;
repeated paragraphs, long logs and filler words go. `python tools/bench_compact.py` scores
it against cutting to the tail on 60 generated threads with planted facts. At 15% of the
words it keeps every path, name, error and constraint, 97% of numbers, 80% of decisions
and 90% of next steps. Cutting to the tail keeps 17% of errors and 43% of constraints.

**Themes.** `/theme` (or `ctrl+x t`) opens the theme picker; moving the cursor previews
each one live and `esc` goes back. Built in: `ember` (default), `mono`, `phosphor`, `tide`,
`crimson`, `notebook` and `paper` (light). Make your own: `/theme new <name>` copies the
current one to `<ccsm home>/themes/<name>.json`; `/theme set accent #ff4fa3` changes one
colour (on a built-in theme it saves a `<name>-custom` copy first); `/theme edit` opens the
file in `$EDITOR`. A theme file only needs the keys it changes:
`{"base": "tide", "accent": "#ff4fa3", "ramp": ["#...", "#...", "#...", "#...", "#..."]}`.
Keys: `bg surface panel raised line text muted faint accent ok warn err empty ramp`.

**Your pet.** `/pet` (or `ctrl+x z`) hatches a pet drawn from how you use Claude Code. The
pets are 83 creatures from 0x72's [DungeonTileset II](https://0x72.itch.io/dungeontileset-ii)
and Pixel-boy & AAA's [Ninja Adventure](https://pixel-boy.itch.io/ninja-adventure-asset-pack) (both CC0), with their own idle animations, in four tiers: common, uncommon, rare, legendary.
ccsm reads counts from Claude Code's session logs (`~/.claude/projects`: replies, models,
tools, hours - never the text) and your ccsm threads; the more you use it, the better the
odds of a rare draw, and your habits tilt it - night work toward the undead, a Bash-heavy
terminal toward orcs and goblins, lots of edits toward knights, the biggest models toward
wizards, many projects toward elves. One in sixteen is shiny. The same use always draws the
same pet. It gains XP from every finished turn, gets hungry and sleepy over time, and lives
at the bottom of the sidebar and on the new-thread screen. In its screen: `f` feed · `p` pat
· `g` play · `t` talk · `r` rename · `h` hatch a new one from your use as it is now.
The pet is drawn at 128 x 128 real pixels in terminals with Kitty graphics or Sixel
(Ghostty, Kitty, WezTerm, Windows Terminal 1.22+) once the optional extra is installed:
`pip install "ccsm[pixels]"` (or `pip install "textual-image[textual]"`). Without it, or
in other terminals, it is drawn as 32 x 32 half-block text.

**Models** are shown by their real ids (`claude-opus-5-5`, `gpt-6-luna`…). "Default" shows
the model a default turn actually runs: as the agent last reported it, else from the
agent's own settings. Each turn's footer names the model it ran on.

**Auto: effort and model per message.** Pick `auto` in the model picker or `/effort auto`,
and a small decision model (2.4 MB, `ccsm/decider.bin`, plain Python) reads each message
and picks the effort (`low` … `max`, passed as Claude Code's `--effort` or Codex's
`model_reasoning_effort`) and a model tier (Claude: haiku, sonnet, opus, fable). The turn
says what it picked and which words decided it. Change what it picked and it learns:
your corrections are kept in `<ccsm home>/decider-personal.json`. It is a two-headed
softmax over hashed words, word pairs and the message's shape, trained on a generated set
of labelled coding requests (`tools/train_decider.py`): on held-out data it lands within
one effort level 96% of the time, and 12 of 13 hand-written requests within one level on
both heads.

**Skills.** `/skills` (or `ctrl+x k`) opens [ruledrop](https://github.com/CR-8/ruledrop)'s
manager, now a Python library in this repo (`ruledrop/`, also `python -m ruledrop`): browse
the community marketplace, install a skill into every agent the project uses (Claude Code's
`CLAUDE.md`, Codex's `AGENTS.md`, Gemini's `GEMINI.md`, Cursor's rules and 13 more),
install community sets, make your own sets and your own skills, and remove them again.

**Browser.** `/browse <address or search>` (or `ctrl+x i`) opens a text browser: pages
become Markdown with the site's menus and sidebars left out, searches go to DuckDuckGo's
lite page, links are listed and numbered, `b` / `f` go back and forward, and `s` puts the
page into your message as context, marked as untrusted.

**Look.** A new thread opens on an overview: tokens per hour for the last day, stacked by
agent, and the room left on each agent's account. Accounts in the sidebar show segmented
meters per usage window.

**What a headless agent can't do:** ask you to approve a single action mid-turn. Pick the
permission mode up front instead; in Supervised, anything needing approval is refused and
the agent says so.

**Your prompt never goes on a command line.** It is written to the agent's stdin. On Windows
the npm shims (`codex.cmd`, `gemini.cmd`…) pass argv through `cmd.exe`, where a `&` or `|` in
a prompt would run as a command.

### Adding an agent

Any CLI with a print mode works. Add it, or override a built-in, in
`<ccsm home>/agents.json` (`ccsm where` shows the folder):

```json
{
  "aider": {"name": "Aider", "bin": "aider", "chat": ["--yes", "--message", "{prompt}"]},
  "codex": {"bin": "codex-nightly"}
}
```

| Field | Meaning |
|---|---|
| `chat` | argv for one headless turn. The prompt goes to stdin unless an arg contains `{prompt}` (refused for `.cmd` shims on Windows) |
| `fmt` | output parser: `claude`, `codex`, `opencode`, `gemini`, `grok`, or `text` (default: stream stdout as is) |
| `resume` | args that continue a session, with `{session}` filled in |
| `modes` | extra args for the `edit` and `yolo` permission modes |
| `auth_files` | the files that hold the signed-in account; listing them enables adopt / switch |
| `login` | args that sign an account in; `home_env` relocates `auth_files` for a scratch sign-in |

---

## Claude Code account switching

The harness grew out of this, and it is still the most careful path: it switches which
Claude subscription account a **running** Claude Code session uses. Same process, same
conversation, no `/login`, no `/logout`, no restart. `ccsm classic` opens the original
Claude-only manager:

```
  ccsm  claude code session manager                                                         v1.1.0
  ────────────────────────────────────────────────────────────────────────────────────────────────
  live Personal · runtime ~/.claude

       PROFILE         IDENTITY                PLAN     AUTH      5H LEFT  WEEK LEFT  VERIFIED

  ▸ ●  Personal        m•••••e@gmail.com       Max      OK        58%      69%        2m ago
       Company         m•••••y@acme.com        Max      OK        reset    12%        1h ago
       Friend          Unavailable             —        UNKNOWN   —        —          never

       5h resets 21:15 · week resets Tue 19:05 · read 2m ago · claude.ai · id personal

  ↑↓ move   ⏎ switch   l run   a add   A adopt   r reverify   u usage   ? help   q quit
```

Sign in to each account **once**. After that `A → B → A → C` costs no browser. Measured
switch latency: **~360 ms**.

---

## ⚠️ Read this before installing

ccsm stores your Claude OAuth credentials and **writes into Claude Code's own config**. It
depends on undocumented behaviour, reverse-engineered from **Claude Code 2.1.259 on
Windows**.

| | |
|---|---|
| **Windows** | Verified |
| **Linux / WSL** | Expected to work — **not validated** |
| **macOS** | **Not supported.** Refuses rather than guessing at the Keychain |
| **Billing attribution** | **Unproven.** Switching changes the credential; that Anthropic *bills* the other account has never been demonstrated end to end |

A switch modifies `~/.claude.json` — your project history, trust settings and MCP config
live there. ccsm changes only the `oauthAccount` key and writes `~/.claude.json.ccsm-backup`
before its first modification, but that is the blast radius if something is wrong. ccsm
warns when your Claude Code version differs from the one it was verified against.

Full threat model: **[SECURITY.md](SECURITY.md)**.

---

## Installation

Requires **Python 3.9+** and the **Claude Code CLI** on your `PATH`.

```bash
git clone https://github.com/CR-8/ccsm-Claude_Code_Session_Manager-
cd ccsm-Claude_Code_Session_Manager-

./install.sh          # Linux / WSL
.\install.ps1         # Windows PowerShell
```

This installs the `ccsm` command and the `/ccsm` skill, so the slash commands work in every
Claude Code session. If `ccsm` is not on your `PATH` afterwards, the installer prints the
exact directory to add.

**Uninstall** — removes stored credentials, the command and the skill. Your Claude Code
config directory is left alone.

```bash
./install.sh --uninstall        # Windows:  .\install.ps1 -Uninstall
```

## Quick start

**1. Enrol the account you are already signed in as.** No browser needed.

```bash
ccsm adopt personal
```

**2. Enrol a second account.** This one does need a browser — open the manager and press
`a`. Use a private window, or claude.ai will hand back the account you are already signed
in as.

```bash
ccsm
```

**3. Confirm both are stored.**

```console
$ ccsm list
* personal      s*****0@gmail.com       pro      OK        2m ago
  work          w*****k@acme.com        max      OK        1m ago
```

**4. Switch.** Run it in a second terminal while a Claude Code session is open and that
session changes account on its next request — or type `/ccsm switch work` inside the
session itself.

```bash
ccsm switch work
```

## Command reference

| Command | Description |
|---|---|
| `ccsm` | Open the harness |
| `ccsm classic` | Open the original Claude-only profile manager |
| `ccsm list` | Profiles with masked identity, plan, auth state, last verification |
| `ccsm switch <name>` | Make `<name>` active — applies to the next model request |
| `ccsm adopt <name>` | Enrol the account already signed in, no browser |
| `ccsm rename <name> <new name> [--agent <id>]` | Change an account's display name; its id, stored sign-in, thread bindings and rules stay |
| `ccsm where` | Claude Code version, target config dir, store location |
| `ccsm run [args]` | Start Claude Code as the active profile; args pass through |
| `ccsm statusline [-- cmd]` | A `statusLine` command that records the live account's limits; `-- cmd` keeps yours |
| `ccsm uninstall [--yes]` | Delete all ccsm data including stored credentials |
| `ccsm --version` / `--help` | |

**Inside Claude Code:** `/ccsm`, `/ccsm list`, `/ccsm add <name>`, `/ccsm switch <name>`,
`/ccsm where`.

**Classic manager keys:** `↑↓` / `j` `k` move · `⏎` switch · `l` run · `a` add · `A` adopt ·
`r` reverify · `d` remove · `u` usage · `R` refresh · `?` help · `q` quit. Digits move to a
row and never switch. On a narrow terminal the keybar shows what fits; `?` lists every key.

**Limits.** The manager shows how much of each account's 5-hour and weekly limit is left, and
when each window resets. The numbers are Claude Code's own: ccsm never estimates them.
- **On open, and on `R`:** ccsm runs `claude -p /usage` for every account in the
  background. That takes a few seconds and spends no quota.
- **Between opens:** the live account's numbers stay current if you set ccsm as your
  statusline. Put your existing command after `--`:

```json
"statusLine": { "type": "command", "command": "ccsm statusline -- <your existing command>" }
```

ccsm shows limits and nothing more. It never switches for you when an account runs low.

**Environment:** `CCSM_HOME` (data dir) · `CCSM_RUNTIME` (force the target config dir) ·
`CCSM_CLAUDE_BIN` (Claude Code executable) · `NO_COLOR`

Full reference, including where every file lives:
**[the docs site](https://cr-8.github.io/ccsm-Claude_Code_Session_Manager-/)**.

## How it works

Claude Code reads its OAuth credential **while it builds each model request**, not once at
startup. Replace the credential and the next request goes out as a different account, in
the same process, on the same conversation.

The catch is that **an account is two files, not one**:

| File | Holds |
|---|---|
| `~/.claude/.credentials.json` | the OAuth token — what authenticates requests |
| `~/.claude.json` → `oauthAccount` | the identity — `accountUuid`, email, org, tier |

Publish one without the other and you get a session whose requests go to one account while
everything identity-shaped reports another. ccsm stores and publishes both together, or
neither.

### What a switch does

```
1  take ccsm's switch lock
2  wait out Claude Code's OAuth refresh lock, if held
3  read the live credential
4  save it back to the profile it belongs to        ← harvest
5  read the target profile's stored bundle
6  publish credential AND oauthAccount atomically
7  verify the runtime reports the target accountUuid
8  mark the target active
9  release the lock
```

**Step 3–4 is the one that is easy to skip.** Claude Code refreshes OAuth tokens in place,
so the live credential drifts ahead of the store. Publish over it without harvesting and
the outgoing profile keeps a stale token — sending you back to a browser you did not need.

Anything after step 6 that fails rolls **both** files back exactly as they were, leaves the
previous profile active, and fails closed.

### Race conditions

- **In-flight requests are safe.** A request's credential is fixed into its headers when the
  request is built, so publishing mid-flight cannot corrupt one — it takes effect on the
  next request.
- **Claude Code's refresh lock is respected.** ccsm waits on `<credentials path>.lock`
  rather than publishing over a refresh in progress.
- **ccsm serialises its own switches** with `switch.lock`, with a 120-second staleness break
  so a killed process cannot wedge it.

## Platform support

The credential backend sits behind one interface, so macOS lands as a second implementation
rather than a rewrite:

```
CredentialStore
├── FileCredentialStore       Windows, Linux/WSL   ← implemented
└── KeychainCredentialStore   macOS                ← contributions welcome
```

## Development

```bash
python tests/test_ccsm.py      # 32 tests · no network · no accounts · no Claude Code
python tests/test_harness.py   # 33 tests · fake agents and temp git repos · needs textual
python -m pyflakes ccsm tests
```

The suite pins `CCSM_RUNTIME` into a temp tree **before importing ccsm**, so no test can
reach a real `~/.claude`.

`tests/acceptance_real_accounts.py` is separate and not part of CI — it spends real quota on
two real subscription accounts.

| Module | Responsibility |
|---|---|
| `profiles.py` | Profile metadata, atomic JSON, 5-profile cap, identity masking, paths |
| `credentials.py` | `CredentialStore` backends, account bundles, `.claude.json` surgery |
| `switcher.py` | The nine-step switch, locking, harvest, verification, rollback |
| `auth.py` | `claude auth` wrappers, state classification, version guard |
| `launcher.py` | Preflight and launching into the runtime |
| `usage.py` | Claude Code's own stats and limits (`/usage`, statusline), `Unavailable` otherwise |
| `tui.py` | The classic manager: raw ANSI, keyboard, warm palette |
| `agents.py` | Every agent as data, one stream parser per format, headless turns, Codex's limits |
| `accounts.py` | adopt / add / switch / remove / redeem for every agent; per-thread account homes and rules |
| `threads.py` | Persistent threads and turns, per project |
| `compact.py` | Handoff compaction: dedupe, keep the informative words, never drop a protected token or a negation |
| `gitops.py` | Hidden per-turn checkpoints, diff, revert, worktrees, commit / push / PR |
| `app.py` | The harness UI (Textual): layout, keys, threads, accounts |
| `cli.py` | The `ccsm` command and its subcommands |
| `pet.py` | The pet: drawn from your Claude Code use, CC0 sprites (`sprites.json`), moods, its screen |
| `decide.py` | The decision model: effort and model tier per message; `decider.bin` holds its weights |
| `browser.py` | The text browser: fetch, HTML to Markdown, search, history |
| `ruledrop/` | ruledrop in Python: marketplace, `skills.json`, 17 agent adapters, sets, CLI, dashboard |
| `ui.py` | Its look and themes: palette, meters, the usage chart, the composer and overlays; gauge, line gauge, sparkline and table ported from [terminui](https://github.com/ahmadawais/terminui) |

Textual is the one runtime dependency, for the harness. The classic manager and every
subcommand are standard library only, and `ccsm` falls back to the classic manager if
Textual is missing.

## Known limitations

- **Billing attribution is unproven.** A proven `A → B → A` round trip exists — one process,
  one session id, credential and identity moving together — but that Anthropic bills the
  switched account has not been demonstrated. `tests/acceptance_real_accounts.py` is that
  test; it needs two paid accounts.
- **Switching is undocumented behaviour.** Claude Code does not promise the credential file
  is re-read per request. It is today, and ccsm depends on it. The supported equivalent is
  typing `/login`.
- **Expect a cache cost on switch.** Prompt caches are scoped per organization, so the first
  request after a switch re-reads the whole conversation uncached.
- **Enrolling a second account needs a browser**, in a logged-out or private window.
  `ccsm adopt` only captures the account already signed in.
- **The runtime is shared across profiles**, which is what makes the conversation survive.
  Session history and local stats are therefore not per-account.
- **Limits depend on `/usage` staying a local command.** It is in print mode today
  (verified on 2.1.220). If a later Claude Code sent it to the model instead, each read
  would cost one small request per account, and the columns would show that no limits
  were reported rather than a wrong number.
- **No rotation, ever.** Switching, redeem included, is a key the user presses. ccsm will
  not react to a rate limit or schedule anything.
- **Gemini resume is unverified.** ccsm passes Gemini's session id to `--resume`; Gemini's
  help only promises `latest` or an index. If it refuses, `/new` starts a fresh session.
- **Agents don't share sessions.** Switching agent mid-chat starts that agent's own
  session. It gets the conversation as text (compacted when long), not the previous
  agent's tool results or what it had read.

## Credits

Pet sprites: [DungeonTileset II](https://0x72.itch.io/dungeontileset-ii) by 0x72 and
[Ninja Adventure](https://pixel-boy.itch.io/ninja-adventure-asset-pack) by Pixel-boy & AAA, both released
under CC0 (public domain); rebuilt into `ccsm/sprites.json` by `tools/build_sprites.py`.
Widget ideas ported from [terminui](https://github.com/ahmadawais/terminui) (Apache-2.0).
Skills and sets: the [ruledrop community](https://github.com/CR-8/ruledrop-community).

## Contributing

See **[CONTRIBUTING.md](CONTRIBUTING.md)**. The three most useful things right now:

1. **A macOS Keychain backend** — unblocks every macOS user.
2. **Validating Linux/WSL** — the architecture should hold; nobody has confirmed it.
3. **Running the real-account acceptance test** — the one claim still unproven.

Security issues: please open a private GitHub advisory rather than a public issue, and never
paste a credential file into a report.

## License

[MIT](LICENSE). Not affiliated with Anthropic.
