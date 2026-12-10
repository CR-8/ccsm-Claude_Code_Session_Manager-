# ccsm site: design notes

## Brief
- Subject: ccsm 1.0, an open-source terminal harness (Python, Textual) that runs Claude Code,
  Codex, opencode, Gemini CLI and Grok, with every account you hold for each of them.
- Audience: developers who live in coding agents and keep hitting 5-hour usage windows.
- Job: make them install it today (clone, run the installer), and star the repo.
- Assets: two real screenshots of the harness (docs/harness.png, docs/harness-thread.png),
  the CC0 pet sprites ccsm ships (0x72, DungeonTileset II), real benchmark numbers.
- Constraint: GitHub Pages serves docs/ as is. No build step. Relative URLs only (the
  site lives under /ccsm-Claude_Code_Session_Manager-/).

## Stack
Plain static HTML, CSS and one ES module, because Pages serves the folder directly and
the repo is a Python project. GSAP + ScrollTrigger + Lenis vendored into docs/vendor (no CDN).
No WebGL: a product page earns craft in type and motion, not GL.

## Concepts
| | Idea | Anchor | Signature | O/F/Fe/P |
|---|---|---|---|---|
| A. Material | Reading the page spends a usage window. A meter fills as you scroll; at the wall the page redeems onto the next account and its colour changes | ccsm's accounts, 5-hour windows and /redeem | the meter hits 100%, the account chip snaps to the next account, the meter drains | 4 / 5 / 5 / 1 |
| B. Process | A thread is handed from agent to agent like a baton, shrinking at each handoff | handoff compaction | a paragraph drops its filler words as it passes | 4 / 4 / 4 / 2 |
| C. Formal | The whole site is an 80x24 terminal grid at one size | it is a TUI | type snapping cell by cell | 2 / 3 / 4 / 4 |

Pick A: it is the reason ccsm exists, and no other product could carry it. Steal B for the
handoff section (the real compactor's output, word by word) and C's cell grid for the 404.

## Concept card
```
Idea:        reading this page spends a usage window, and ccsm redeems you onto the next account
Metaphor:    a usage meter (the harness's own ACCOUNTS panel)
Signature:   at 100% the corner chip snaps to the next account, the meter drains,
             the accent colour (one variable on <html>) turns to the new account's colour
Emotion:     the relief of not waiting for a reset
Motion verb: tick and snap, like a meter (linear fills, expo.out snaps)
Screenshot:  the hero with the meter at 97% in the corner, about to redeem
```

## System (ASCII / pixel direction, after the owner's references: Tribe Capital's halftone,
Baby Adult Protection Agency's numbered pixel landscape, Orryx Ops' dithered field and data box)
- Palette: ground #e8e8e4 (grey paper) · ink #0d0d0d (cells) · muted #55554e (AA on ground) ·
  line #c6c6c0 · panel #f1f1ee · accent = the account being spent: work #f0803c,
  personal #3fcf8e, side #f4c430, used only as fills (hot cells, chips, buttons), never as text.
- Type: Switzer 500 for display (-0.05em, word-spacing 0.1em, leading 0.88), Martian Mono for
  everything else (14.5px / 1.7, 87.5% width). One word per headline set in hatched mono.
- The field: a canvas of 12px cells (14px on phones). Terrain height = 0.3 + 0.55 x spend,
  sloped up to the right, three sine waves drifting on the ticker. Spent cells are solid ink;
  the edge carries minesweeper digits (spent neighbours); above it, an ASCII density ramp
  `.:-=+*#` dithered with a 4x4 Bayer matrix; a few hot cells in the accent. The pointer
  lights the cells under it. The footer's field is the word ccsm rasterised to cells.
- Grid: 12 columns, 24px gutter, 4vw margins. Radius 0 everywhere.
- Motion: expo.out for moves, steps() for fills (buttons flood in 8 steps, the page
  transition fills the screen with cells in dither order). The field runs at 30 fps (20 on
  phones) on GSAP's ticker, paused off screen, still under reduced motion.

## Genericness check
A generic model would land on a dark hero with a terminal mock-up and three feature cards.
Changed: no mock-up (real screenshots only), no cards (an index list, a sticky panel, a
timeline, a definition list), and the page itself behaves like the product (the meter).
