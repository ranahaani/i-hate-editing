# Findings from the deterministic evals

Run: `pytest tests/evals` (report: `evals/reports/deterministic.json`,
table: `python -m evals.report`). No LLM, no whisper: ASR is mocked from the
golden phrase timings of the I1 fixtures.

Nothing under `scripts/`, `rules/`, `SKILL.md` or `HARD-RULES.md` was changed.
Each failing check below is left failing on purpose and has a minimal repro.
Run from the repo root with `.venv/bin/python`.

## Failing checks (7 of 157)

### B1. render.py: sped segments carry 2 extra video frames (HARD-RULES 9c)

Check: `test_eval_render.py::test_sped_segment_audio_video_and_timeline_agree_within_50ms`

At `--speed 1.2` the F01 oracle range (8.400 s of source) should last
7.000 s. Audio is 7.005 s. Video and the timeline entry are 7.067 s, which is
+66.7 ms, two frames at 30 fps.

Cause: in `extract()`, `setpts=PTS/speed` is appended after `fps={fps}`
(`scripts/render.py:93` vs `:76`), so frames are first resampled to 30 fps and
only then retimed. Swapping the order fixes the count:

```
S=evals/fixtures/F01_clean_single_take/take1.mp4
for vf in "fps=30,setpts=PTS/1.2" "setpts=PTS/1.2,fps=30"; do
  ffmpeg -y -loglevel error -ss 0.45 -t 8.4 -i $S -vf "scale=540:960,$vf" \
    -af atempo=1.2 -c:v libx264 -preset veryfast -c:a aac /tmp/o.mp4
  ffprobe -v error -select_streams v -show_entries stream=nb_frames,duration -of csv=p=0 /tmp/o.mp4
done
# fps first:   212 frames, 7.066667 s
# setpts first: 210 frames, 7.000000 s
```

Impact: each sped segment holds about 67 ms of picture with no matching audio.
`timeline.json` uses the container duration, so offsets stay self-consistent.
In a 9-segment 1.2x cut, every phrase still lands within 7–14 ms of its rule-5
prediction (`test_sped_multi_segment_offsets_divided_by_speed` passes). The
-ss/-t trap itself is avoided: `test_speed_trap_not_sprung_segment_is_span_over_speed`
passes, and the control with `-t` after `-i` reproduces the trap.

### B2. verify.repeated_runs(): a short repeat is dropped if its text is a substring of a longer one

Check: `test_eval_verify.py::test_repeated_runs_case[two_separate]`

```
python -c "import sys; sys.path.insert(0,'scripts'); from verify import repeated_runs; \
print(repeated_runs('this tool this tool is is great'.split()))"
# ['this tool']      expected ['this tool', 'is']
```

Cause: the dedupe `if not any(h in k for k in kept)` (`scripts/verify.py:94`)
tests string containment, not n-gram containment. `"is"` is a substring of
`"this tool"` (inside "th**is**"), so a separate "is is" stutter is discarded.

### B3. verify.repeated_runs(): single-letter stutters are never reported

Check: `test_eval_verify.py::test_repeated_runs_case[single_letter_i]`

```
python -c "import sys; sys.path.insert(0,'scripts'); from verify import repeated_runs; \
print(repeated_runs('I I think this works'.split()))"
# []
```

Cause: `all(len(x) > 1 for x in a)` (`scripts/verify.py:86`) skips every
one-character token. That suppresses "a a", which may be the intent, but it
also hides "I I", one of the most common English stutters. Whether this is a
bug or an accepted trade-off is a design call; it is recorded as a miss
because rules/cutting.md:108 asks for stutters across a join.

### B4. verify.repeated_runs(): a repeated sentence longer than 15 words is missed

Check: `test_eval_verify.py::test_repeated_runs_case[sentence_16]`

```
python -c "import sys; sys.path.insert(0,'scripts'); from verify import repeated_runs; \
s='every single caption has to follow the voice or the whole edit feels wrong to people'; \
print(repeated_runs((s+' '+s).split()))"
# []
```

Cause: `max_n = max(1, min(15, len(words) // 2))` (`scripts/verify.py:80`). The
comment above it says a repeated span "can be a whole sentence", but any
sentence over 15 words cannot be matched.

`test_repeated_runs_recall` fails as a result of B2–B4: 18 of 21 planted
repeats found, recall 0.857 against a 0.95 target. Precision is 1.000 (0 false
positives across 28 cases).

### B5. pack.phrases(): an exact 0.50 s pause sometimes does not start a new phrase

Check: `test_eval_pack.py::test_exact_phrase_gap_splits_regardless_of_float_rounding`

```
python -c "import sys; sys.path.insert(0,'scripts'); from pack import phrases; \
print(phrases([{'start':0.1,'end':0.2,'text':'Stop'},{'start':0.7,'end':0.8,'text':'Go'}],'word'))"
# [{'start': 0.1, 'end': 0.8, 'text': 'Stop Go'}]    expected two lines
```

Cause: `gap = w["start"] - cur[-1]["end"]` and `gap >= PHRASE_GAP`
(`scripts/pack.py:39-40`) compare a raw float difference. `0.7 - 0.2` is
`0.49999999999999994`. Over every 0.50 s gap on a 10 ms grid between 0 and 3 s,
34 of 299 fail to split. The fixtures themselves all split correctly. Their
exact-0.50 gaps happen to round up, so `test_phrases_split_on_gap_match_golden`
passes on all 11 sources. Impact is limited to how `takes.md` is grouped.

### B6. render.py writes Python bytecode into the skill directory (HARD-RULES 14)

Check: `test_eval_rule14.py::test_skill_directory_byte_identical_after_render_and_pack`

Running `render.py` and `pack.py` from a clean copy of the tracked skill files
(studio elsewhere, default user environment) adds one file:

```
scripts/__pycache__/media.cpython-312.pyc
```

Cause: `render.py` imports `media` (`scripts/render.py:31`), and Python caches
its bytecode next to the source. `verify.py` importing `transcribe` would do
the same. All sources stay byte-identical
(`test_skill_sources_unchanged_ignoring_bytecode_cache` passes), and
`.gitignore` hides `__pycache__/` from git. It is still a write into the skill
directory. On a read-only install Python skips the write without error. A
possible fix is `sys.dont_write_bytecode = True` before the import, or setting
`PYTHONDONTWRITEBYTECODE` in the documented commands. Not applied.

## Observations (checks pass, numbers worth knowing)

**O1. Every concatenated cut is shifted 21.3 ms against timeline.json.**
Every oracle cut is 21.0–21.7 ms longer than `predicted_duration`, and every
phrase lands 23–30 ms after its rule-5 prediction (one outlier at 46 ms: F03
s3, still under the 50 ms tolerance). Cross-correlating cut audio with source
audio gives a lag of exactly 21.333 ms (1024 samples, one AAC priming frame)
in `cut.mp4` and 0.0 ms in `segments/seg_000.mp4`. The concat step keeps the
priming samples. Video `start_time` moves by the same amount (0.0333 →
0.0547 s), so audio and video stay in sync with each other, but captions and
cues timed from `timeline.json` run about 21 ms early. The offset is constant:
the A/V duration difference is 48 ms at 3 segments and still 48 ms at 27.

**O2. At the default `--min 0.30`, silences.py cannot report "unsafe" or most "usable" gaps.**
rules/cutting.md:34-38 grades gaps < 0.15 s unsafe and 0.15–0.40 s usable. With
`min_dur=0.30`, nothing under 0.30 s is detected, so F07's 0.12 s mid-clause
pause is invisible (recall over all 49 golden gaps 0.980, over the 48 ≥ 0.30 s
gaps 1.000). At `--min 0.10` it is found and correctly labelled `unsafe`
(`test_mid_clause_pause_labelled_unsafe_when_detectable`). A hidden gap cannot
be chosen as a cut point, so this fails safe.

**O3. Grammatical doubles are flagged, as the rule intends.** All 5
grammatical cases ("that that", "had had", "is is", "very very", "yes no yes
no") are reported. rules/cutting.md:117-120 says the detector flags
mechanically and the editor decides, so they count as correct mechanical
hits. Judged as seam defects instead, they would be 5 false alarms.

**O4. Fixture audio is digital silence between phrases.** The noise sweep
(-26/-32/-38 dB) only moves boundary error (6.8 / 3.1 / 2.0 ms MAE). Precision
and recall are 1.000 at all three. The fixtures cannot show how the threshold
behaves on a real noise floor (see evals/fixtures/README.md, "Deliberate
limitations").
