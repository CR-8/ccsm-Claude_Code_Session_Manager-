<div align="center">

# ccsm

**One terminal for every coding agent, and every account you have for them.**

Chat with Claude Code, Codex, opencode, Gemini CLI or Grok from one UI. Keep several accounts
per agent, see how much of each usage window is left, and move to the one with the most left
in one key. Every turn can be undone, and a thread can move to another agent without losing
the conversation.

[![tests](https://github.com/CR-8/ccsm-Claude_Code_Session_Manager-/actions/workflows/tests.yml/badge.svg)](https://github.com/CR-8/ccsm-Claude_Code_Session_Manager-/actions/workflows/tests.yml)
[![release](https://img.shields.io/github/v/release/CR-8/ccsm-Claude_Code_Session_Manager-?color=0B6E5F)](https://github.com/CR-8/ccsm-Claude_Code_Session_Manager-/releases/latest)
[![license](https://img.shields.io/badge/license-MIT-0B6E5F)](LICENSE)
[![python](https://img.shields.io/badge/python-3.9%2B-0B6E5F)](pyproject.toml)
[![dependencies](https://img.shields.io/badge/dependencies-textual-0B6E5F)](pyproject.toml)

[Website](https://cr-8.github.io/ccsm-Claude_Code_Session_Manager-/) ·
[Guide](https://cr-8.github.io/ccsm-Claude_Code_Session_Manager-/guide.html) ·
[Install](#install) ·
[Keys](#keys-and-commands) ·
[Release notes](https://github.com/CR-8/ccsm-Claude_Code_Session_Manager-/releases/latest) ·
[Security](SECURITY.md)

</div>

<table>
<tr>
<td width="50%"><a href="https://cr-8.github.io/ccsm-Claude_Code_Session_Manager-/ccsm-1.1.mp4"><img src="docs/ccsm-1.1.gif" alt="ccsm 1.1 in 20 seconds: a handoff that drops filler words but keeps every not, don't, only and unless; 83 pixel pets filling a grid; skills, a text browser and auto model; tested on Windows, macOS and Linux" width="100%"></a><br><sub><b>What's new in 1.1</b> · 20 s · click for sound</sub></td>
<td width="50%"><a href="https://cr-8.github.io/ccsm-Claude_Code_Session_Manager-/ccsm-1.0.mp4"><img src="docs/ccsm-1.0.gif" alt="ccsm 1.0 in 21 seconds: the work account hits its 5-hour limit, /redeem moves to the personal account at 0%, five coding agents in one terminal, a turn rewound with esc esc, a reply compacted for handoff, and the ccsm wordmark built from pixel cells" width="100%"></a><br><sub><b>The tour</b> · 21 s · click for sound</sub></td>
</tr>
</table>

## Why

If you live in coding agents you know the moment: the 5-hour window runs out mid-task. You
have another account, or another agent, but moving means a new terminal, a `/login`, and
explaining the whole task again. ccsm puts every agent and every account behind one UI, so
that move is one key, and the conversation comes with you.

## What it does

- **Every agent, one UI.** Claude Code, Codex, opencode, Gemini CLI and Grok run headless
  behind one set of threads; Freebuff opens in its own UI. Threads persist per project and
  several run at once. Any other CLI with a print mode can be added in a few lines of JSON.
- **Every account, with its limits.** Adopt, add, switch and remove accounts for each agent,
  and see each one's usage windows. `/redeem` moves you to the account with the most left.
  You press it; ccsm never switches on its own.
- **An account per thread.** `/bind` runs one thread as one account while the live account
  stays as it is, and `/rule` sets a default per project and agent.
- **Every turn undoable.** Hidden git checkpoints before and after each turn give a diff,
  undo and redo, and `esc esc` rewinds to before any message: code, conversation or both.
- **Hand a thread to another agent.** Switching agent, `/compact` and rewinding carry the
  conversation, compacted to its key words, not cut. Paths, names, numbers, errors and every
  `not` survive.
- **Auto effort and model.** A small local model reads each message and picks how hard the
  agent thinks and which model tier it uses, and learns from your corrections.
- **Skills and a browser.** `/skills` installs skills into every agent a project uses
  (17 agents supported); `/browse` reads the web as text and can hand a page to the agent.
- **Your keys.** Claude Code's keys for composing and running, opencode's palette and
  `ctrl+x` leader. Seven themes, or your own. And a pet, hatched from how you code.

<p align="center"><img src="docs/harness.png" alt="ccsm: threads, agents and accounts on the left; a new thread's overview with a 24-hour usage chart on the right" width="900"></p>
<p align="center"><img src="docs/harness-thread.png" alt="A thread: the prompt, Claude Code's reply, folded tool calls, the turn's diff stat, and the @ file menu open in the composer" width="900"></p>

## New in 1.1

- **Handoff, compacted, not cut.** Long threads used to be cut to their last 12,000
  characters when they moved. Now they're compacted, and the compactor never drops a word
  that turns an instruction around (`not`, `don't`, `only`, `unless`, `never`…).
- **83 pets**, up from 25, from DungeonTileset II and Ninja Adventure (both CC0).
- **Skills, a text browser, and auto effort and model** per message.
- **Tested on Windows, macOS and Linux**, Python 3.9 and 3.12, on every push.

[All release notes](https://github.com/CR-8/ccsm-Claude_Code_Session_Manager-/releases)

## Install

Needs **Python 3.9+** and at least one agent CLI on your `PATH` (Claude Code, Codex,
opencode, Gemini CLI, Grok). Account switching for Claude Code needs the Claude Code CLI.

```bash
git clone https://github.com/CR-8/ccsm-Claude_Code_Session_Manager-
cd ccsm-Claude_Code_Session_Manager-

./install.sh          # macOS, Linux, WSL
.\install.ps1         # Windows PowerShell
```

This installs the `ccsm` and `ruledrop` commands (with pipx if you have it) and the `/ccsm`
skill for Claude Code. If `ccsm` isn't on your `PATH` afterwards, the installer prints the
folder to add. Optional: `pip install "ccsm[pixels]"` draws the pet in real pixels in
terminals with Kitty graphics or Sixel.

**Uninstall** removes stored credentials, the commands and the skill, and leaves your agents'
own config alone: `./install.sh --uninstall` (Windows: `.\install.ps1 -Uninstall`).

> [!IMPORTANT]
> ccsm stores your agents' sign-ins and, to switch a Claude Code account, writes into
> Claude Code's own config. Read [before you switch accounts](#before-you-switch-accounts)
> and [SECURITY.md](SECURITY.md) first.

## Quick start

```bash
cd your-project
ccsm                      # open the harness here
```

Type a message and press `enter`. `ctrl+x a` picks the agent, `alt+p` the model, `shift+tab`
the permission mode (Ask → Edit → Full → Plan). `?` on an empty prompt shows every key.

**Add your accounts.** Keep the account you're already signed in as, without a browser:

```bash
ccsm adopt personal
```

Add another with `/add work` in the harness (it opens the agent's own sign-in; use a private
window, or the site hands back the account you're already in). Then `/usage` shows every
account's windows, `/redeem` moves to the one with the most left, and `/bind work` runs just
this thread as `work`.

## Using the harness

`ccsm` opens in the current folder: **threads** on the left, the conversation on the right,
your accounts and their meters under the threads.

**Threads** keep their agent, model, permission mode, the agent's own session (your next
message resumes it) and every turn. Threads that are working show under **WORKING** with a
live timer, and you're notified when a background one finishes. Pin, rename and archive
them. A new thread opens on an overview: tokens per hour for the last day, stacked by agent,
and the room left on each account.

**Checkpoints.** Before and after each turn ccsm snapshots the working tree into a hidden ref
(`refs/ccsm/checkpoints/…`) through a private index, so your staging area is never touched
and ignored files never enter it. Each turn shows its diff stat. `/diff` (or `ctrl+x d`)
opens the diff; `/undo` puts the last turn's files back and returns its prompt to the
composer; `esc esc` or `/rewind` goes back to before any message, for the code, the
conversation or both. `/redo` brings back whatever undo or rewind removed.

**Shipping.** `/worktree` gives a thread its own branch and folder. `/commit [msg]`, `/push`
and `/pr` (through `gh`) ship it. `/review` has the agent review uncommitted changes.

**Composer.** Messages sent while a turn runs are queued. `↑` `↓` recall earlier prompts and
`ctrl+r` searches them. `@` mentions a file (tab completes), `!<command>` runs a shell
command in the thread's folder, `ctrl+g` writes the prompt in `$EDITOR`. Your prompt is
written to the agent's stdin, never put on a command line (on Windows the npm shims would
pass a `&` or `|` in it to `cmd.exe`).

**Activity.** Tool calls fold into one line per run of tools (`ctrl+o` expands them). Each
turn shows its duration, tokens, diff stat and the model it ran on; models show by their
real ids.

**Permissions.** A headless agent can't stop mid-turn to ask you to approve one action, so
pick the mode up front. In Ask, anything that needs approval is refused and the agent says
so.

### Keys and commands

| key | does |
|---|---|
| `enter` · `shift+enter` `ctrl+j` `\`+`enter` | send (queues while busy) · new line |
| `esc` · `esc esc` | stop the reply · rewind (clears a draft first) |
| `shift+tab` (`alt+m`) | permission mode: Ask → Edit → Full → Plan |
| `alt+p` | model |
| `↑` `↓` · `ctrl+r` | earlier prompts · search them |
| `ctrl+g` · `ctrl+s` | write in `$EDITOR` · stash the draft |
| `ctrl+o` | expand tool calls |
| `ctrl+n` · `ctrl+p` · `ctrl+x` | new thread · command palette · leader key |
| `pgup` `pgdn` · `ctrl+l` | scroll · redraw |
| `ctrl+c` · `ctrl+d` ×2 | stop, then clear, then quit · quit |
| `/` `@` `!` | commands · files · shell |

**`ctrl+x`, then:** `n` new · `l` threads · `g` rewind · `1`-`9` jump to a thread · `p` pin ·
`x` export · `b` sidebar · `a` agent · `m` model · `c` compact · `e` editor · `o` open in the
agent's own UI · `y` copy reply · `u` undo · `r` redo · `d` diff · `w` worktree · `s` status ·
`R` redeem · `h` help · `q` quit · `t` themes · `z` pet · `k` skills · `i` browser.

**Slash commands** (type `/` for the menu):

| | |
|---|---|
| Threads | `/new` `/clear` `/resume` `/rename` `/pin` `/archive` `/export` `/copy` |
| Turns | `/rewind` `/undo` `/redo` `/compact` `/diff` |
| Agent | `/agent` `/model` `/mode` `/plan` `/effort` `/review` `/init` `/editor` `/open` |
| Accounts | `/status` `/usage` `/redeem` `/bind` `/unbind` `/rule` `/rules` `/switch` `/adopt` `/add` `/remove` `/rename-account` |
| Git | `/worktree` `/commit` `/push` `/pr` |
| More | `/skills` `/browse` `/theme` `/pet` `/help` `/exit` |

`/clear` starts a new thread, as in Claude Code; `/compact` keeps the thread and starts a
fresh agent session that carries the conversation. Every command and key is also in the
[guide](https://cr-8.github.io/ccsm-Claude_Code_Session_Manager-/guide.html).

### Accounts and limits

Each agent's accounts sit under the threads with their usage windows; `/usage` prints them
all. `/redeem` (`ctrl+x R`) switches to the account with the most of its window left,
counting a window whose reset time has passed as full.

| Agent | Chat | Accounts | Usage windows |
|---|---|---|---|
| Claude Code | `claude -p` stream-json | adopt · add · switch · remove | 5h + week, from every reply and `/usage` |
| Codex | `codex exec --json` | adopt · add · switch · remove | Codex's own reading, from its session logs |
| opencode | `opencode run --format json` | its own `opencode auth`, from the palette | - |
| Gemini CLI | `gemini -o stream-json` | adopt · add · switch · remove | - |
| Grok | `grok -p` streaming-json | adopt · add · switch · remove | - |
| Freebuff | launch only (no headless mode) | adopt · add · switch · remove | - |

**An account per thread.** `/bind <name>` runs this thread as that account while the live
one stays, so two threads can work as two accounts at once. `/rule <name>` makes an account
the default for this project and agent; `/rules` lists them. A turn uses the thread's
binding, else the first matching rule in `<ccsm home>/rules.json`, else the live account.
Rules take globs:

```json
[{"project": "D:/work/*", "agent": "claude", "account": "work"},
 {"project": "*", "agent": "codex", "account": "personal"}]
```

Claude Code and Codex run a bound turn in a config folder of the account's own
(`CLAUDE_CONFIG_DIR` / `CODEX_HOME` under `<ccsm home>/homes`). Everything in it except the
sign-in links back to your real `~/.claude` or `~/.codex`, so sessions, settings, plugins
and history stay shared, and a token the agent refreshes there goes back to ccsm's store.
Gemini, Grok and Freebuff have no such folder, so a bound turn switches their live account
first. Redeem on a bound thread moves the binding, not the live account.

### Handing a thread over

`/compact`, switching agent and rewinding all start a fresh agent session, and your next
message carries the conversation so far. Up to 12,000 characters go across whole. Longer
threads are compacted, not cut (`ccsm/compact.py`): repeated paragraphs, long logs and
filler words go; your messages stay near whole and the latest one whole; paths, names,
numbers, errors, function calls and negations are always kept.

`python tools/bench_compact.py` scores it against cutting to the tail on 60 generated
threads with planted facts. At 15% of the words it keeps every path, name, error and
constraint, 97% of numbers, 80% of decisions and 90% of next steps. Cutting to the tail
keeps 17% of errors and 43% of constraints.

### Auto effort and model

Pick `auto` in the model picker or `/effort auto`, and a small decision model (2.4 MB,
`ccsm/decider.bin`, plain Python) reads each message and picks the effort (`low` … `max`,
passed as Claude Code's `--effort` or Codex's `model_reasoning_effort`) and a model tier
(Claude: haiku, sonnet, opus, fable). The turn says what it picked and which words decided
it. Change what it picked and it learns: your corrections stay in
`<ccsm home>/decider-personal.json`. It's a two-headed softmax over hashed words, word pairs
and the message's shape, trained on generated labelled coding requests
(`tools/train_decider.py`). On held-out data it lands within one effort level 96% of the
time.

### Skills, browser, themes, pet

**Skills.** `/skills` (`ctrl+x k`) opens [ruledrop](https://github.com/CR-8/ruledrop)'s
manager, a Python library in this repo (`ruledrop/`, also the `ruledrop` command): browse
the community marketplace and install a skill into every agent the project uses (Claude
Code's `CLAUDE.md`, Codex's `AGENTS.md`, Gemini's `GEMINI.md`, Cursor's rules and 13 more),
install community sets, and make your own.

**Browser.** `/browse <address or search>` (`ctrl+x i`) opens a text browser: pages become
Markdown without the site's menus and sidebars, searches go to DuckDuckGo's lite page, links
are numbered, `b` / `f` go back and forward, and `s` puts the page into your message as
context, marked as untrusted.

**Themes.** `/theme` (`ctrl+x t`) previews each theme live as you move; `esc` goes back.
Built in: `ember` (default), `mono`, `phosphor`, `tide`, `crimson`, `notebook` and `paper`
(light). `/theme new <name>` copies the current one to `<ccsm home>/themes/<name>.json`,
`/theme set accent #ff4fa3` changes one colour, `/theme edit` opens the file. A theme file
only needs the keys it changes: `{"base": "tide", "accent": "#ff4fa3"}`. Keys:
`bg surface panel raised line text muted faint accent ok warn err empty ramp`.

**Pet.** `/pet` (`ctrl+x z`) hatches one of 83 CC0 pixel creatures, drawn from how you use
Claude Code. ccsm reads counts from Claude Code's session logs (replies, models, tools,
hours, never the text) and your ccsm threads. More use means better odds of a rare draw,
and habits tilt it: night work toward the undead and the owls, a Bash-heavy terminal toward
orcs and ninjas, lots of edits toward knights and dwarves, the biggest models toward wizards
and dragons. One in sixteen is shiny. It gains XP from finished turns, gets hungry and
sleepy over time, and lives at the bottom of the sidebar. In its screen: `f` feed · `p` pat
· `g` play · `t` talk · `r` rename · `h` hatch again. With `ccsm[pixels]` installed it's
drawn at 128 × 128 real pixels in Ghostty, Kitty, WezTerm or Windows Terminal 1.22+;
elsewhere as 32 × 32 half-block text.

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

## Command line

| Command | Does |
|---|---|
| `ccsm` | Open the harness in this folder |
| `ccsm classic` | Open the original Claude-only account manager |
| `ccsm list` | Every stored account: masked identity, plan, sign-in state, last check |
| `ccsm adopt <name>` | Keep the account you're signed in as, no browser |
| `ccsm switch <name>` | Make an account the live one; applies to the next model request |
| `ccsm rename <name> <new name> [--agent <id>]` | Rename an account; its sign-in, bindings and rules stay |
| `ccsm run [args]` | Start Claude Code as the active account; args pass through |
| `ccsm statusline [-- cmd]` | A Claude Code `statusLine` that records the live account's limits; `-- cmd` keeps yours |
| `ccsm where` | Claude Code version, target config folder, store location |
| `ccsm uninstall [--yes]` | Delete all ccsm data, stored credentials included |
| `ruledrop` | The skills dashboard on its own |

**Inside Claude Code:** `/ccsm`, `/ccsm list`, `/ccsm add <name>`, `/ccsm switch <name>`,
`/ccsm where`.

**Environment:** `CCSM_HOME` (data folder) · `CCSM_RUNTIME` (force the target config folder)
· `CCSM_CLAUDE_BIN` (Claude Code executable) · `NO_COLOR`.

## Switching a running Claude Code session

The harness grew out of this, and it's still the most careful path: it switches which Claude
subscription account a **running** Claude Code session uses. Same process, same
conversation, no `/login`, no `/logout`, no restart. Sign in to each account once; after that
`A → B → A → C` costs no browser, and a switch takes about 360 ms. Run `ccsm switch work` in
a second terminal, or `/ccsm switch work` inside the session, and it changes account on its
next request. `ccsm classic` opens the original manager:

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

**Limits** are Claude Code's own numbers; ccsm never estimates them. On open and on `R` it
runs `claude -p /usage` for every account in the background (a few seconds, no quota).
Between opens, set ccsm as your statusline to keep the live account current:
`"statusLine": {"type": "command", "command": "ccsm statusline -- <your existing command>"}`.

<details>
<summary><b>How a switch works</b></summary>

Claude Code reads its OAuth credential **while it builds each model request**, not once at
startup. Replace the credential and the next request goes out as a different account, in
the same process, on the same conversation. But **an account is two files, not one**:

| File | Holds |
|---|---|
| `~/.claude/.credentials.json` | the OAuth token, which authenticates requests |
| `~/.claude.json` → `oauthAccount` | the identity: `accountUuid`, email, org, tier |

Publish one without the other and requests go to one account while everything
identity-shaped reports another. ccsm stores and publishes both together, or neither:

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

**Steps 3–4 are the easy ones to skip.** Claude Code refreshes tokens in place, so the live
credential drifts ahead of the store; publishing over it without harvesting leaves the
outgoing profile with a stale token and sends you back to a browser. Anything after step 6
that fails rolls **both** files back, leaves the previous profile active, and fails closed.

- **In-flight requests are safe.** A request's credential is fixed into its headers when it
  is built, so a switch takes effect on the next request.
- **Claude Code's refresh lock is respected.** ccsm waits on `<credentials path>.lock`.
- **ccsm serialises its own switches** with `switch.lock`, with a 120-second staleness break.

</details>

### Before you switch accounts

ccsm depends on undocumented behaviour, reverse-engineered from **Claude Code 2.1.259 on
Windows**, and warns when your version differs.

| | |
|---|---|
| **Windows** | Verified |
| **Linux / WSL** | Expected to work, **not validated** |
| **macOS** | The harness runs and is tested in CI. Claude Code account switching **refuses** rather than guess at the Keychain |
| **Billing** | **Unproven.** Switching changes the credential; that Anthropic *bills* the other account has not been shown end to end |

A switch modifies `~/.claude.json`, where your project history, trust settings and MCP
config live. ccsm changes only the `oauthAccount` key and writes `~/.claude.json.ccsm-backup`
before its first change, but that is the blast radius if something goes wrong. Full threat
model: **[SECURITY.md](SECURITY.md)**.

## Known limitations

- **No rotation, ever.** Switching, redeem included, is a key you press. ccsm never reacts
  to a rate limit or schedules anything.
- **Agents don't share sessions.** A thread that moves to another agent carries the
  conversation as text (compacted when long), not the previous agent's tool results or what
  it had read.
- **Billing attribution is unproven** (above). `tests/acceptance_real_accounts.py` is the
  test; it needs two paid accounts.
- **Switching is undocumented behaviour.** Claude Code doesn't promise to re-read the
  credential per request. It does today; the supported equivalent is `/login`.
- **Expect a cache cost on switch.** Prompt caches are per organization, so the first
  request after a switch re-reads the conversation uncached.
- **Adding a second account needs a browser**, in a logged-out or private window.
- **Sessions and local stats aren't per account**: the runtime is shared, which is what
  keeps the conversation alive across a switch.
- **Limits depend on `/usage` staying a local command.** If a later Claude Code sent it to
  the model, each read would cost one small request and ccsm would show no limits rather
  than a wrong number.
- **Gemini resume is unverified.** ccsm passes Gemini's session id to `--resume`; if Gemini
  refuses it, `/new` starts a fresh session.

## Development

```bash
pip install textual pyflakes
python tests/test_ccsm.py      # 32 tests · no network · no accounts · no Claude Code
python tests/test_harness.py   # 33 tests · fake agents and temp git repos
python -m pyflakes ccsm tests
```

CI runs both on Windows, macOS and Linux with Python 3.9 and 3.12. The suites pin
`CCSM_RUNTIME` into a temp tree **before importing ccsm**, so no test can reach a real
`~/.claude`. Textual is the one runtime dependency; the classic manager and every subcommand
are standard library only, and `ccsm` falls back to the classic manager without Textual.

<details>
<summary><b>Module map</b></summary>

| Module | Responsibility |
|---|---|
| `app.py` | The harness UI (Textual): layout, keys, threads, accounts |
| `ui.py` | Look and themes: palette, meters, usage chart, composer, overlays; widgets ported from [terminui](https://github.com/ahmadawais/terminui) |
| `agents.py` | Every agent as data, one stream parser per format, headless turns, Codex's limits |
| `accounts.py` | adopt / add / switch / remove / redeem for every agent; per-thread homes and rules |
| `threads.py` | Persistent threads and turns, per project |
| `compact.py` | Handoff compaction: dedupe, keep the informative words, never drop a protected token or a negation |
| `gitops.py` | Hidden per-turn checkpoints, diff, revert, worktrees, commit / push / PR |
| `decide.py` | The decision model: effort and model tier per message (`decider.bin`) |
| `browser.py` | The text browser: fetch, HTML to Markdown, search, history |
| `pet.py` | The pet: drawn from your Claude Code use, CC0 sprites (`sprites.json`), moods, its screen |
| `cli.py` | The `ccsm` command and its subcommands |
| `profiles.py` | Profile metadata, atomic JSON, identity masking, paths |
| `credentials.py` | `CredentialStore` backends, account bundles, `.claude.json` surgery |
| `switcher.py` | The nine-step switch: locking, harvest, verification, rollback |
| `auth.py` | `claude auth` wrappers, state classification, version guard |
| `launcher.py` | Preflight and launching into the runtime |
| `usage.py` | Claude Code's own limits (`/usage`, statusline) |
| `tui.py` | The classic manager: raw ANSI, keyboard |
| `ruledrop/` | ruledrop in Python: marketplace, `skills.json`, 17 agent adapters, sets, CLI, dashboard |

Tools: `tools/bench_compact.py` (handoff benchmark), `tools/train_decider.py` (decision
model), `tools/build_sprites.py` (pet sprites).

</details>

## Contributing

See **[CONTRIBUTING.md](CONTRIBUTING.md)**. Most useful right now: a macOS Keychain backend
for Claude Code account switching, validation on Linux/WSL, and running the real-account
acceptance test. Security issues: open a private GitHub advisory, and never paste a
credential file into a report.

## Credits

Pet sprites: [DungeonTileset II](https://0x72.itch.io/dungeontileset-ii) by 0x72 and
[Ninja Adventure](https://pixel-boy.itch.io/ninja-adventure-asset-pack) by Pixel-boy & AAA,
both CC0. Widgets ported from [terminui](https://github.com/ahmadawais/terminui)
(Apache-2.0). Skills and sets: the [ruledrop community](https://github.com/CR-8/ruledrop-community).
Type on the site: Switzer and Martian Mono (OFL).

## License

[MIT](LICENSE). Not affiliated with Anthropic, OpenAI, Google or xAI.
