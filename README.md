# I Hate Editing

[![Install](https://img.shields.io/badge/skills.sh-npx%20skills%20add-111111)](https://github.com/ranahaani/i-hate-editing#option-a--skillssh)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)
[![Local](https://img.shields.io/badge/transcription-local%20whisper.cpp-brightgreen)](./install.md)
[![No API key](https://img.shields.io/badge/cloud%20STT-not%20required-lightgrey)](./SECURITY.md)

Drop in raw talking-head takes. Get back something you can publish.

I named it after a note to myself: never hand back work that still needs fixing
by hand.

<p align="center">
  <img src="docs/demo.gif" alt="The same reel twice: the plain face-only cut on the left, the finished reel with proof cards, captions and sound on the right, pipeline log in a terminal below." width="820">
</p>

<p align="center">
  <em>Same reel on both phones, frame for frame. Left is the cut with nothing
  added; right is what shipped.
  <a href="https://www.instagram.com/ranahaani.me/reels/">More reels on Instagram</a>.</em>
</p>

The skill picks the take, decides the repo and the docs page were worth
capturing, where to zoom, which line gets the highlighter, what goes on each
card, and where every sound lands. You say "punchier." It owns the numbers.

## Reels made with it

<p align="center">
  <a href="docs/reels/strix.mp4"><img src="docs/reels/strix.jpg" alt="Strix reel" width="220"></a>
</p>

<p align="center">
  <em>Strix, straight out of <code>studio/out</code>. Click to play.
  More on <a href="https://www.instagram.com/ranahaani.me/reels/">Instagram</a>.</em>
</p>

## What it does

- Cuts from silence and word onsets, not from scrubbing the timeline
- Re-transcribes a short window around every seam so repeated words and
  mid-clause cuts get caught before you see a preview
- Writes captions that still read on a phone, with a proofread gate before
  they ship
- Captures real pages as tall stills, then scrolls, zooms, and highlights the
  line you said (no mocked screenshots)
- Places free-licensed SFX by intent and aligns peaks so a short window is
  actually audible
- Builds beats with structure as real motion graphics — Remotion components,
  previewed in Studio, composited under the captions
- Hands back a package: master, platform crops, ranked thumbnails, post lines
- Remembers corrections in `taste.md` so the tenth video is better than the first
- Runs transcription on your machine with `whisper.cpp`. No cloud STT key.

Built for talking-head reels and YouTube explainers.

## Quick start

### Option A — skills.sh

```bash
npx skills add ranahaani/i-hate-editing
```

That registers the skill with your agent. You still need the local tools
(`ffmpeg`, `whisper-cpp`, Playwright Chromium). Details in
[`install.md`](./install.md).

### Option B — paste this into your agent

Works in Claude Code, Cursor, Codex, and anything else with a shell:

```text
Set up https://github.com/ranahaani/i-hate-editing for me.

Read install.md first: clone the repo to a stable path, symlink it into this
agent's skills directory, install ffmpeg + whisper.cpp, create the Python venv
with playwright + pillow, and optionally run scripts/sfx_library.py install.
Then read SKILL.md for daily usage. After install, don't start editing —
tell me it's ready and wait for me to drop footage into a folder.
```

### Option C — by hand

```bash
git clone https://github.com/ranahaani/i-hate-editing ~/Developer/i-hate-editing
ln -sfn ~/Developer/i-hate-editing ~/.claude/skills/i-hate-editing   # Claude Code
ln -sfn ~/Developer/i-hate-editing ~/.cursor/skills/i-hate-editing   # Cursor
# ln -sfn ~/Developer/i-hate-editing ~/.codex/skills/i-hate-editing  # Codex

cd ~/Developer/i-hate-editing
uv venv .venv && uv pip install --python .venv playwright pillow
.venv/bin/playwright install chromium
brew install ffmpeg whisper-cpp   # macOS; use your package manager on Linux
```

### First edit

```bash
cd /path/to/your/footage
claude   # or your agent of choice
```

> edit these into a reel

It scans the machine, asks five questions, picks a Whisper model for your
language and hardware, and starts. More in [`install.md`](./install.md).

## How it works

The model does not watch the video. Audio is the clock. Scripts do the
mechanical work; the agent only makes taste calls.

```mermaid
%%{init: {
  "theme": "base",
  "themeVariables": {
    "fontFamily": "ui-sans-serif, system-ui, sans-serif",
    "fontSize": "14px",
    "primaryTextColor": "#0f172a",
    "lineColor": "#94a3b8",
    "clusterBkg": "#ffffff00",
    "clusterBorder": "#e2e8f0",
    "edgeLabelBackground": "#ffffff",
    "tertiaryColor": "#f8fafc"
  },
  "flowchart": {
    "curve": "basis",
    "padding": 16,
    "nodeSpacing": 32,
    "rankSpacing": 40,
    "htmlLabels": true
  }
}}%%
flowchart TB
  RAW(["🎬 raw takes"]):::src
  PROF(["🎛️ profile.yml"]):::cfg

  subgraph A["🎧 1 · LISTEN"]
    direction LR
    SCAN(["🔍 scan"]):::listen
    ASR(["🗣️ whisper.cpp"]):::listen
    PACK(["📄 pack"]):::listen
    SIL(["🔇 silences"]):::listen
    TAKES[("takes.md")]:::artBlue
    GAPS[("gaps.json")]:::artBlue
    SCAN --> ASR --> PACK --> TAKES
    SCAN --> SIL --> GAPS
  end

  subgraph B["✂️ 2 · CUT  ·  HARD GATE"]
    direction LR
    EDL[("edl.json")]:::artAmber
    RND(["🎞️ render"]):::cut
    VER{"🛡️ verify<br/>seam re-ASR"}:::gate
    GRD(["🎨 grade"]):::cut
    CUTV[("cut.mp4")]:::artAmber
    EDL --> RND --> CUTV --> VER
    VER -- "❌ fail" --> EDL
    VER -- "✅ pass" --> GRD
  end

  subgraph C["✨ 3 · ENRICH"]
    direction LR
    CAP(["💬 captions"]):::enrich
    PRF(["🌐 proof"]):::enrich
    SFX(["🔊 sfx + music"]):::enrich
    CMP(["🧩 compose"]):::enrich
    MASTER[("master.mp4")]:::artPink
    CAP --> CMP
    PRF --> CMP
    SFX --> CMP
    CMP --> MASTER
  end

  subgraph D["🚀 4 · SHIP"]
    direction LR
    DEL(["📦 deliver"]):::ship
    PKG[("studio/out")]:::artGreen
    REV(["👀 review"]):::ship
    DEL --> PKG --> REV
  end

  RAW --> SCAN
  PROF -.-> SCAN
  PROF -.-> CAP
  TAKES --> EDL
  GAPS --> EDL
  GRD --> CAP
  GRD --> PRF
  GRD --> SFX
  MASTER --> DEL

  classDef src fill:#0f172a,stroke:#facc15,stroke-width:3px,color:#fef08a
  classDef cfg fill:#fef3c7,stroke:#f59e0b,stroke-width:2px,color:#92400e
  classDef listen fill:#dbeafe,stroke:#2563eb,stroke-width:2px,color:#1e3a8a
  classDef cut fill:#ffedd5,stroke:#ea580c,stroke-width:2px,color:#9a3412
  classDef enrich fill:#f3e8ff,stroke:#9333ea,stroke-width:2px,color:#581c87
  classDef ship fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
  classDef gate fill:#fee2e2,stroke:#dc2626,stroke-width:3px,color:#7f1d1d
  classDef artBlue fill:#eff6ff,stroke:#3b82f6,stroke-width:2px,color:#1d4ed8
  classDef artAmber fill:#fffbeb,stroke:#d97706,stroke-width:2px,color:#b45309
  classDef artPink fill:#fdf4ff,stroke:#c026d3,stroke-width:2px,color:#86198f
  classDef artGreen fill:#f0fdf4,stroke:#22c55e,stroke-width:2px,color:#15803d

  style A fill:#eff6ff,stroke:#3b82f6,stroke-width:2px,color:#1e40af
  style B fill:#fff7ed,stroke:#f97316,stroke-width:2px,color:#c2410c
  style C fill:#faf5ff,stroke:#a855f7,stroke-width:2px,color:#7e22ce
  style D fill:#f0fdf4,stroke:#22c55e,stroke-width:2px,color:#15803d

  linkStyle 8 stroke:#dc2626,stroke-width:2.5px
  linkStyle 9 stroke:#16a34a,stroke-width:2.5px
```

`verify` blocks the cut. `review` is when you look at the package. If you change
the cut after captions and sound are built, those timestamps are wrong. Start
that layer over.

```
footage/
├── take-01.mp4      your sources stay put
└── studio/          everything the skill writes
    ├── profile.yml
    ├── taste.md
    ├── transcripts/
    ├── edl.json
    ├── composition/
    └── out/         what you publish from
```

## Why this exists

Two things matter. The rest is plumbing.

Joins love to leave a word sitting there twice. Cuts land mid-clause and flip
what you meant. A whole-file transcript papers over both. So after the cut
renders, verify re-transcribes short windows on each seam. Repeats are
mechanical. Broken clauses get flagged for a human call.

And when you correct something, it sticks. "Captions feel early" goes into
`taste.md` and shows up on the next job. You should not have to teach the same
lesson twice.

You also should not be asked which font, which transition, or what decibel
level. Say *punchier*, *slower*, *less music*. The studio owns the numbers.

## Proof B-roll

Name a repo, an article, a number. The skill opens the real page in a vertical
viewport, grabs one tall still, then scrolls, zooms, and draws a highlighter
across the line you said.

A screen recording locks scroll speed forever. A still plus motion in the
composition can re-time with the cut and sit on the same timeline as your face,
captions, and sound.

Targets are text, not CSS selectors. If the line is not on the page, it says so
instead of grabbing something nearby.

## The rules

Each rule exists because a render failed once and we paid for it.

| File | Covers |
|---|---|
| [`HARD-RULES.md`](./HARD-RULES.md) | Silent failures. Non-negotiable. |
| [`rules/cutting.md`](./rules/cutting.md) | Take selection, seams, what to remove |
| [`rules/hooks.md`](./rules/hooks.md) | Openings, headline, retention |
| [`rules/captions.md`](./rules/captions.md) | Timing, chunking, style |
| [`rules/sound.md`](./rules/sound.md) | Placement, levels, audibility |
| [`rules/motion.md`](./rules/motion.md) | Zooms, pacing, easing |
| [`rules/framing.md`](./rules/framing.md) | Crops, splits, composition |
| [`rules/proof.md`](./rules/proof.md) | Screenshots, B-roll, zoom, highlight |

Agent instructions: [`SKILL.md`](./SKILL.md). Threat model: [`SECURITY.md`](./SECURITY.md).

## Requirements

| Tool | Why | Required |
|---|---|---|
| `ffmpeg` / `ffprobe` | Media | Yes |
| `whisper.cpp` | Local transcription | Yes |
| `node` 22+ | HyperFrames | Yes |
| `playwright` + `pillow` | Proof capture, thumbnails | For proof / deliver |
| `yt-dlp` | Reference footage | Optional |

## Limitations

- Talking-head short-form and explainers. Not travel montages or multi-cam.
- You bring the music bed. The skill ducks it; it does not license tracks.
- Proof capture needs Chromium. Skip it if face + captions is enough.
- First Whisper download is roughly 0.5–3 GB, depending on language and hardware.

## Evals

CI (`.github/workflows/evals.yml`) runs on every change to `scripts/`, `rules/`,
`SKILL.md`, `HARD-RULES.md`, `evals/` or `tests/`.

**What is measured**

| Layer | How | Pass criteria |
|---|---|---|
| Deterministic | `pytest tests/evals`: the scripts run on synthetic fixtures with known word timings (`evals/fixtures/`). Covers HARD-RULES 2, 3, 5, 7, 9c, 9d, 11, 14, A/V sync, and the cutting.md gap and seam checks. Report: `evals/reports/deterministic.json` | No failed or skipped check. Known skill defects are strict `xfail`s, listed in `evals/FINDINGS.md` |
| Agent cut | The full skill run headless by Claude Code on fixtures F01-F09; the EDL it writes is scored against golden cuts (take choice, must-keep and must-remove recall, forbidden fragments, edges on silence, negation traps, seam repeats, padding, duration bounds) | Every gated metric in `evals/thresholds.yaml`, for every recorded run |
| Freshness | Each recording stores `skill_sha256` (SKILL.md, HARD-RULES.md, rules/*.md) and `task_prompt_sha256` | Both match the current text |

`python -m evals.gate` combines the three and writes a Markdown table to the job summary.

**Results**

<!-- evals:results:begin -->
<!-- generated by `python -m evals.report_cost --readme` from evals/reports/*.json; do not edit by hand -->

Agent runs dated 2026-12-02 15:21 to 2026-12-02 20:29 UTC. Agent model: claude-opus-5-5 (CLI 2.1.296 (Claude Code)). Whisper model: ggml-large-v3-turbo.bin. Judge model: none (no judge run). Repeats per fixture: 1.

**Deterministic** (`evals/reports/deterministic.json`): 157 rule checks over 15 rules: 150 pass, 0 fail, 7 known skill defects (strict xfail, `evals/FINDINGS.md`), 0 skip.

**Agent cut** (`evals/reports/agent_latest.json`, gated by `evals/thresholds.yaml`):

| fixture | runs passed | failing metrics |
|---|---:|---|
| F01_clean_single_take | 1/1 | none |
| F02_retake_at_file_boundary | 1/1 | none |
| F03_false_start_inside_take | 0/1 | in_bounds |
| F04_fillers_and_dead_air | 1/1 | none |
| F05_repeated_word_at_join | 1/1 | none |
| F06_stitch_head_and_tail | 0/1 | forbidden_fragments_remaining, must_keep_recall, must_remove_recall, take_choice_correct |
| F07_short_mid_clause_pause | 1/1 | none |
| F08_negation_trap | 1/1 | none |
| F09_rotated_phone_footage | 1/1 | none |
| **total** | 7/9 | |

**Cost and latency** (`evals/reports/cost_latency.json`):

| fixture | runs | wall p50 (s) | wall p95 (s) | transcribe p50 (s) | render p50 (s) | verify p50 (s) | cost / run | turns (mean) | output tokens (mean) | cache read (mean) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| F01_clean_single_take | 1 | 98.6 | 98.6 | 3.6 | 1.5 | 3.4 | $0.4326 | 14.0 | 7,453 | 307,422 |
| F02_retake_at_file_boundary | 1 | 121.8 | 121.8 | 7.2 | 1.6 | 3.3 | $0.5546 | 20.0 | 9,474 | 395,492 |
| F03_false_start_inside_take | 1 | 152.1 | 152.1 | 3.2 | 2.1 | 6.3 | $0.5387 | 19.0 | 7,508 | 377,190 |
| F04_fillers_and_dead_air | 1 | 87.9 | 87.9 | 6.3 | 1.5 | 2.9 | $0.4683 | 12.0 | 6,854 | 272,567 |
| F05_repeated_word_at_join | 1 | 110.9 | 110.9 | 4.7 | 7.9 | 7.4 | $0.5032 | 17.0 | 8,046 | 410,234 |
| F06_stitch_head_and_tail | 1 | 125.7 | 125.7 | 3.9 | 1.6 | 6.4 | $0.4798 | 17.0 | 7,603 | 362,100 |
| F07_short_mid_clause_pause | 1 | 135.7 | 135.7 | 2.7 | 1.6 | 4.7 | $0.4579 | 14.0 | 7,465 | 295,523 |
| F08_negation_trap | 1 | 118.7 | 118.7 | 2.6 | 1.4 | 2.6 | $0.5111 | 18.0 | 8,495 | 381,463 |
| F09_rotated_phone_footage | 1 | 125.9 | 125.9 | 3.3 | 1.2 | 0.2 | $0.5559 | 22.0 | 9,780 | 485,329 |
| **overall** | 9 | 121.8 | 152.1 | 3.6 | 1.6 | 3.4 | $0.5002 | 17.0 | 8,075 | 365,258 |

- Agent cost per full eval (one run of each of 9 fixtures): **$4.5021**; all recorded runs: $4.5021
- Judge cost: none (no judge cost recorded in evals/judge_cache)
- Captions cost: none (not recorded: evals/task_prompt.md tells the agent not to run captions)
- Percentiles are nearest-rank; with one run per fixture, p50 = p95 = that run.
- Stage seconds are the agent's Bash calls for that stage; transcribe and pack often ran in one call, so transcribe includes pack there.

**Limitations**

- Synthetic speech on black video: fixtures are macOS `say` TTS over a black 1080x1920 track, not real talking-head footage.
- Small N: 9 fixtures, 1 recorded run(s) each. One run says nothing about run-to-run variance; a pass rate from it is not a reliability estimate.
- English only: every fixture, the task prompt and whisper run in English.
- Text-only judge: no LLM judge has run and evals/judge_cache is empty. A judge given only transcripts and EDLs would not see the picture.
- No visual quality: framing, grade, captions, motion and scenes are not measured.
- Replay limit: CI re-scores the committed recordings; it never calls the agent, so a green gate does not show a new run would pass.

<!-- evals:results:end -->

**What is NOT measured**

- Visual quality: framing, grade, caption look, motion. Fixtures are black frames.
- Remotion scenes and HyperFrames compositions.
- Adobe Podcast Enhance (needs a signed-in browser).
- Image generation (`gen_image.py`).
- Hooks, sound placement, proof capture, thumbnails and post copy.

**The replay limit.** CI never calls the agent. It re-scores the committed
recordings in `evals/recordings/` with `python -m evals.score_run --replay`. A
green gate means "the last recorded runs, made with exactly this skill text,
met the thresholds". It does not show that a new run would pass: the agent is
not deterministic and each fixture currently has one recorded run. Changes to
`scripts/` are covered by the deterministic layer only, because the recordings
store the EDL, not a re-run of the scripts. Any edit to SKILL.md, HARD-RULES.md,
`rules/*.md` or `evals/task_prompt.md` fails the gate with
`skill text changed: re-record ...` until the runs are re-recorded.

**Re-record** (uses your Claude Code login; cost per run is in the Results
block above):

```bash
uv sync --extra dev
for f in F01 F02 F03 F04 F05 F06 F07 F08 F09; do
  uv run python -m evals.run_agent $f --max-budget-usd 3
done
uv run python -m evals.score_run          # updates evals/reports/agent_latest.json
uv run python -m evals.report_cost --readme   # cost_latency.json + this README block
uv run pytest tests/evals && uv run python -m evals.score_run --replay && uv run python -m evals.gate
```

Delete the stale recordings in `evals/recordings/<fixture>/` before committing,
or the gate fails on them. The `eval judge` job re-scores cached judge results
in `evals/judge_cache/` when the judge secret exists. On fork PRs it prints
`judge skipped: no secrets` and claims nothing.

## Contributing

Best PR is a rule: what failed, what it cost, what you will never do again. Add
it under [`rules/`](./rules/) or in [`HARD-RULES.md`](./HARD-RULES.md).

```bash
uv venv .venv && uv pip install --python .venv pytest
.venv/bin/pytest -q
```

## Disclaimers

Footage stays on your machine. Scripts can still hit the network for proof
pages, Mixkit SFX, a pinned HyperFrames package, and Remotion when a project
uses designed scenes. See
[`SECURITY.md`](./SECURITY.md).

Copyright on `yt-dlp` downloads and music beds is on you. Brand marks from
Simple Icons / Lucide are for editorial use; check trademark rules before ads.

`review.py` binds localhost by default. Only pass `--lan` on a network you
trust. No auth on that server.

## Credit

Composition and rendering by
[HyperFrames](https://github.com/heygen-com/hyperframes) (version pinned in
`scripts/compose.py`).

Designed scenes are [Remotion](https://www.remotion.dev) compositions. That
layer's shape — a spec approved before anything is built, one composition per
scene, frame-driven motion, no background music — is adapted from
[Creatorberry's flick](https://github.com/Creatorberry/flick) (MIT), which does
the same job standalone and is worth using directly if a script is all you have.

MIT. Vulnerabilities: [`SECURITY.md`](./SECURITY.md).
