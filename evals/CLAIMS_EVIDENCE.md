# Claims and evidence

Each resume claim is mapped to the file that implements it, the test that checks
it, and the CI run that shows it. Every number below is pasted command output
from the `evals` branch (base `main` a5add74), collected 2026-12-03.

**CI runs: none exist for any claim.** The `evals` branch is not on the remote
(`git branch -r` lists only `origin/main` and `origin/feat/remotion-scenes`), so
`.github/workflows/evals.yml` has never run. Each "CI run" column says what the
workflow *would* run. Every claim is therefore backed locally at most.

| # | Claim | Status |
|---|---|---|
| a | N golden fixtures with planted defects | **Backed locally**, wording: 9 fixtures = 8 with planted defects + 1 clean control |
| b | Deterministic hard-rule checks in CI | **Partly backed**: checks exist and pass locally; workflow written but never run |
| c | Agent cut-quality metrics | **Backed locally**, N = 1 run per fixture; 7/9 runs pass |
| d | Judge calibrated against my labels | **NOT BACKED**: no judge, no labels, no calibration exist |
| e | Cost and latency tracking | **Backed locally** for the agent; judge and captions costs are not tracked (none exist) |
| f | Red/green gate demo | **Partly backed**: real gate is red; green shown only in unit tests and on oracle EDLs, not in a CI run |

---

## (a) Golden fixtures with planted defects

- Files: `evals/fixtures/F01..F09/{golden.json,*.mp4,words.json}`, built by
  `evals/fixtures/make_fixtures.py` from `evals/fixtures/specs.py`; method in
  `evals/fixtures/README.md`. Ideal cuts in `evals/oracle/*.edl.json`.
- Tests: `tests/test_fixture_integrity.py` (golden timings vs `silencedetect`),
  `tests/evals/test_score_edl.py::test_oracle_passes_every_metric`.
- CI: `tests.yml` (pytest) and `evals.yml` would run both. Not run (see top).

```
$ python3 -c "...len(golden['planted_defects']) per fixture..."
F01_clean_single_take planted_defects=0 must_remove=0 forbidden=0
F02_retake_at_file_boundary planted_defects=1 must_remove=1 forbidden=1
F03_false_start_inside_take planted_defects=1 must_remove=1 forbidden=1
F04_fillers_and_dead_air planted_defects=4 must_remove=3 forbidden=2
F05_repeated_word_at_join planted_defects=1 must_remove=1 forbidden=1
F06_stitch_head_and_tail planted_defects=2 must_remove=2 forbidden=3
F07_short_mid_clause_pause planted_defects=1 must_remove=0 forbidden=0
F08_negation_trap planted_defects=1 must_remove=0 forbidden=1
F09_rotated_phone_footage planted_defects=1 must_remove=0 forbidden=0

$ uv run pytest tests/test_fixture_integrity.py -q
57 passed in 2.03s
```

Caveat: the honest number is "9 fixtures, 12 planted defects in 8 of them".
F01 is a clean control. Speech is macOS `say` TTS over black video.

## (b) Deterministic hard-rule checks in CI

- Files: `tests/evals/test_eval_*.py`, collector `tests/evals/conftest.py` →
  `evals/report.py` → `evals/reports/deterministic.json`. Known skill defects are
  strict xfails documented in `evals/FINDINGS.md` (B1-B6).
- Tests: the files above.
- CI: `.github/workflows/evals.yml`, job `gate`, step `Deterministic evals`
  (`uv run --no-sync pytest tests/evals -rs`), then `python -m evals.gate`
  fails on any failed or skipped rule check. **Never run** (branch not pushed).

```
$ uv run pytest tests/evals -q
238 passed, 7 xfailed in 39.58s

$ uv run python -m evals.report | tail
TOTAL    157   150     0     7     0
157 rule checks: 150 pass, 0 fail, 7 known defects (xfail), 0 skip
known defects (strict xfail; an XPASS fails the run, then remove the marker):
  known skill defect B5  tests/evals/test_eval_pack.py::test_exact_phrase_gap_splits_regardless_of_float_rounding
  known skill defect B1  tests/evals/test_eval_render.py::test_sped_segment_audio_video_and_timeline_agree_within_50ms
  known skill defect B6  tests/evals/test_eval_rule14.py::test_skill_directory_byte_identical_after_render_and_pack
  known skill defect B2-B4  tests/evals/test_eval_verify.py::test_repeated_runs_recall
  known skill defect B3  tests/evals/test_eval_verify.py::test_repeated_runs_case[single_letter_i]
  known skill defect B4  tests/evals/test_eval_verify.py::test_repeated_runs_case[sentence_16]
  known skill defect B2  tests/evals/test_eval_verify.py::test_repeated_runs_case[two_separate]
```

Gap: "in CI" is not shown until the branch is pushed and `Evals` runs green on
the deterministic check. The full local suite also has 2 failures outside
`tests/evals` (see "Other findings").

## (c) Agent cut-quality metrics

- Files: runner `evals/run_agent.py` (headless Claude Code in a sandbox),
  scorer `evals/score_edl.py`, aggregation `evals/score_run.py`, thresholds
  `evals/thresholds.yaml` (12 gated metrics, 2 info), recordings
  `evals/recordings/F0*/*.json`, report `evals/reports/agent_latest.json`.
- Tests: `tests/evals/test_score_edl.py` (every oracle EDL passes every metric;
  each of 9 seeded-bad EDLs in `evals/oracle_bad/` fails exactly its intended
  metrics), `tests/evals/test_agent_harness.py`.
- CI: `evals.yml` step `Replay agent recordings (no agent call)`. Never run.

```
$ uv run pytest tests/evals/test_score_edl.py -q
40 passed in 0.05s

$ uv run python -m evals.score_run --replay
9 run(s), 7 passed · cost total $4.5021 · wall p50 121.788s p95 152.135s
```

Per fixture (generated README block, from `agent_latest.json`): F03 fails
`in_bounds`; F06 fails `take_choice_correct`, `must_keep_recall` (0.6667),
`must_remove_recall` (0.5), `forbidden_fragments_remaining` (1).

Caveats: one run per fixture (N = 9 runs total), so 7/9 is not a pass-rate
estimate. Agent model claude-opus-5-5 via Claude Code 2.1.296. The F02
record was rebuilt from its transcript (`"recollected": true`), so its
wall clock is the last transcript line's arrival time.

## (d) Judge calibrated against my labels — NOT BACKED

Nothing in the repo implements this claim:

- No judge module: `ls evals/judge*` → `no matches found`.
- No judge results: `evals/judge_cache/` does not exist; `python -m evals.gate --judge`
  reports `judge skipped: no cached judge results`, which the gate treats as not a pass.
- No human labels: `rg -il label evals tests` finds only variable names in
  `gate.py`, `score_edl.py`, `golden.py`, `FINDINGS.md` and silence tests.
- No calibration code or agreement metric (kappa, accuracy vs labels) exists.
- CI: the `eval judge` job only checks for the `ANTHROPIC_API_KEY` secret and re-scores
  an empty cache.

Do not use this claim until a judge exists, you have labelled cases, and
an agreement number is computed by code. Labels must come from you; they cannot be generated.

## (e) Cost and latency tracking

- Files: `evals/report_cost.py` → `evals/reports/cost_latency.json` and
  `cost_latency.md`; per-run fields come from the CLI result event saved
  in each recording (`total_cost_usd`, `num_turns`, `usage`, `duration_ms`)
  and from stage timings parsed from the agent's Bash calls.
- Tests: `tests/evals/test_report_cost.py` (aggregates on synthetic records;
  committed `cost_latency.json` equals a rebuild from the recordings; README
  results block equals the generated block, so a hand edit fails).
- CI: `evals.yml` runs `pytest tests/evals`, which includes the freshness tests above. Never run.

```
$ uv run python -m evals.report_cost --readme
9 run(s) · wall p50 121.788s p95 152.135s · cost/full eval $4.5021 · total $4.5021
-> evals/reports/cost_latency.json, evals/reports/cost_latency.md
-> README.md (results block)

$ uv run pytest tests/evals/test_report_cost.py -q
9 passed
# red check: README total row hand-edited 7/9 -> 9/9
FAILED tests/evals/test_report_cost.py::test_readme_results_block_is_generated
1 failed, 8 passed
```

Overall: wall p50 121.8 s, p95 152.1 s; stage p50 transcribe 3.6 s, render
1.6 s, verify 3.4 s; mean $0.5002 per run, 17.0 turns, 8,075 output tokens.
The cost is the CLI's `total_cost_usd` estimate (`costBasis: "list"` in each
recording). It is not an invoice; the runs used a Claude Code login, not an API key.
Gaps: judge cost is not tracked because no judge has run. Captions cost is not
tracked because the task prompt excludes captions. Both are reported as `present: false`, never as $0.

## (f) Red/green gate demo

- Files: `evals/gate.py` (deterministic + agent + freshness checks),
  `.github/workflows/evals.yml`.
- Tests: `tests/evals/test_gate.py` (green on a passing report, red at the
  boundary value of every gated threshold, red on stale skill hash).
- CI: job `gate`. Never run.

Red on real data:

```
$ uv run python -m evals.gate; echo gate_exit=$?
deterministic: pass
agent: FAIL
  F03_false_start_inside_take run 20261202T153118Z: in_bounds=False (needs == True)
  F06_stitch_head_and_tail run 20261202T202319Z: take_choice_correct=False (needs == True)
  F06_stitch_head_and_tail run 20261202T202319Z: must_keep_recall=0.6667 (needs >= 0.95)
  F06_stitch_head_and_tail run 20261202T202319Z: must_remove_recall=0.5 (needs >= 1.0)
  F06_stitch_head_and_tail run 20261202T202319Z: forbidden_fragments_remaining=1 (needs == 0)
freshness: pass
gate_exit=1
```

Green: only in unit tests and on oracle EDLs:

```
$ uv run pytest tests/evals/test_score_edl.py tests/evals/test_gate.py tests/evals/test_report_cost.py tests/evals/test_agent_harness.py -q
87 passed in 0.10s
```

Gap: no real green run exists. A full demo needs (1) a skill fix for F03/F06
(`HANDOFF_I5.md` option 1), (2) re-recorded runs that pass, and (3) a CI run
showing red before and green after. Until then the honest claim is "the gate
caught two real agent failures"; do not claim a green gate.

---

## Skill files unchanged

```
$ git diff --stat main -- scripts rules SKILL.md HARD-RULES.md
(exit 0, 0 lines)
```

No skill changes on this branch. `git diff --name-only main` touches only
`evals/` (87 files), `tests/` (14), `.github/` (2), `README.md`, `.gitignore`,
`pyproject.toml` and `uv.lock`. This step added untracked files under `evals/` and
`tests/` and edited the README results block.

## Other findings

- `uv run pytest -q` (full suite): `2 failed, 459 passed, 4 skipped, 7 xfailed`.
  Both failures are in `tests/test_capture_mobile.py`:
  `BrowserType.launch: Executable doesn't exist at
  ~/Library/Caches/ms-playwright/chromium_headless_shell-1243/...`. This is a
  local Playwright browser-build mismatch, not caused by eval code. Installing the browser build
  that the pinned Playwright expects should fix it. I did not run or verify that install.
- `pytest tests/evals` rewrites `evals/reports/deterministic.json` (new
  `generated_at`). It was restored after each run, so the committed copy is unchanged.
