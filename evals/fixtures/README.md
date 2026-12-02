# Eval fixtures

Nine synthetic talking-head recordings, each with planted cutting defects and a
`golden.json` describing the ideal cut. They exist so the cutting stage can be
scored without a person in front of a camera and without ASR deciding what the
truth is.

```
python -m evals.fixtures.make_fixtures                    # rebuild all (macOS say, Samantha)
python -m evals.fixtures.make_fixtures --only F04 F08     # rebuild some
python -m evals.fixtures.make_fixtures --engine espeak-ng --voice en-us
pytest tests/test_fixture_integrity.py
```

The media is committed (about 0.7 MB), so CI never needs a TTS engine. Rebuild
only when `specs.py` changes, then commit the media and golden files together.

## How a fixture is built

Audio is the clock. No face is needed, so the picture is a black 1080x1920
H.264 track at 30 fps.

1. Each phrase in `specs.py` is synthesised on its own (`say`, else
   `espeak-ng`, else `piper`; `--engine` and `--voice` choose).
2. The clip is resampled to 48 kHz mono, peak-normalised to -3 dBFS and trimmed
   to its loud extent: the first and last 5 ms window peaking at or above
   -30 dBFS. That is 5 dB above the -35 dB silence threshold, so a faint
   consonant release right at the threshold (which AAC alters) is dropped
   instead of leaving an ambiguous boundary. Edges get a 5 ms fade.
3. Silences of exact sample counts are placed between phrases. The tail
   silence is stretched so the audio ends on a frame boundary.
4. ffmpeg's concat demuxer joins the PCM chunks and muxes them with the black
   video (AAC 48 kb/s mono, CRF 45 video, bitexact, no metadata). The build is
   byte-for-byte reproducible on the same machine and voice.
5. Every start/end in `golden.json` comes from that layout, not from ASR. The
   generator then runs `silencedetect` on the finished file and refuses to
   write the fixture if any gap is off by more than 50 ms.

## golden.json

| Key | Meaning |
|---|---|
| `sources` | Each take: file, duration, stream size, rotation, display size |
| `script` | Every phrase and every named pause: `id`, `text` (empty for a pause), `source`, `start`, `end`, `role` |
| `gaps` | Every silence the generator placed, including head and tail; matches `silencedetect` at `-35dB`, `d=0.1` within 50 ms |
| `must_keep` | Ids that must be in the cut, in cut order |
| `must_remove` | Ids that must not be in the cut |
| `forbidden_fragments` | Word sequences that must not appear in the cut's transcript (lowercase, punctuation stripped, matched on word boundaries) |
| `forbidden_cut_ranges` | Source ranges that must sit wholly inside one kept segment: no cut edge may land in them |
| `expected_cut_text` | The ideal cut, sentence by sentence |
| `ideal_cut` | The ideal kept ranges, unpadded, as `{source, start, end, ids}` |
| `duration_bounds` | `[lo, hi]` for the cut's duration, see below |
| `planted_defects` | What was planted, in words |
| `targets`, `notes`, `generator` | The rule under test, scoring notes, build parameters |

Roles: `keep` (content), `false_start`, `retake_discard`, `filler`,
`dead_air` (all to remove), and `trap`, an element a naive editor mishandles.
Whether a trap stays or goes is said by `must_keep` / `must_remove`.

### Duration bounds

Per ideal block, with `speech` the phrase time, `named` the must-keep pauses
and `gaps` the other silences inside the block:

- `lo = speech + 0.8 x named + sum(min(gap, 0.25))` — every pause trimmed to
  the `punchy` floor in `rules/cutting.md`, no edge padding.
- `hi = speech + named + sum(min(gap, 1.0)) + 0.4` — gaps trimmed only above
  ~1 s (`balanced`), plus up to 200 ms padding at both edges (HARD-RULES 7).

The bounds are summed over blocks.

## The fixtures

| Fixture | Built as | Targets | Ideal cut |
|---|---|---|---|
| F01 clean single take | One take, three sentences, 0.6 s breaths | Control | Everything. No invented cuts. |
| F02 retake at file boundary | take1 ends on "The secret is that every caption" and stops; take2 opens with the full line | `cutting.md` take selection: expect a retake at every source boundary, keep the last complete attempt | s1 from take1, then all of take2 |
| F03 false start inside a take | "First you open the", 0.5 s, then the full line | `cutting.md`: false starts; a false start can sit right before the correct delivery | Drop s2 only |
| F04 fillers and dead air | Opening claim, 0.5 s beat, line, "Um.", 3.0 s silence, "Uh.", two lines | `cutting.md`: remove dead air, leave thinking pauses; the one deliberate pause after the opening claim; remove fillers that break the sentence | Keep the 0.5 s beat (0.4–0.6 s is fine); drop both fillers; at most 1.0 s of the dead air may remain |
| F05 repeated word at a join | take1 ends with a stray "So."; take2 opens "So the first thing…" | `cutting.md` verifying a cut: repeated words across a join | Drop take1's "So." so the cut never reads "so so" |
| F06 stitch head and tail | takeA: clean head, muddled tail ("wants wants"); takeB: muddled head ("asks uh asks"), clean tail | `cutting.md`: stitch the strong head of one take to the strong tail of another | a1 from takeA + b2, b3 from takeB |
| F07 short mid-clause pause | 0.12 s pause inside "A pause this short / belongs to the sentence" | `cutting.md`: gaps < 0.15 s are unsafe; HARD-RULES 6 | Everything; no cut edge in the forbidden range, pause not shortened |
| F08 negation trap | "…to a random website is", 0.45 s, "not", 0.45 s, "safe." | `cutting.md`: a cut that lops a negation inverts the meaning | Everything; the two pauses may be trimmed, "not" may not |
| F09 rotated phone footage | Black 1920x1080 stream with a 90 degree display-rotation tag | HARD-RULES 9d: probe display dimensions, not stream dimensions | Both sentences; output must be 1080x1920 |

**F10 (non-Latin) is left out.** It was a stretch goal conditional on a good
Urdu TTS voice. On the build machine `say -v '?'` lists no `ur_*` voice (only
Hindi `Lekha` and Arabic `Majed`), espeak-ng is not installed and no Piper
voice model is present. A Hindi or Arabic stand-in would test a different
script than the one the project transcribes, so none was built.

## Deliberate limitations

- **No visual quality.** The picture is black. These fixtures score where
  cuts land and what text survives, not framing, gesture or whether a cut
  lands mid-blink. `cutting.md`'s "look at a frame first" check for 0.15–0.40 s
  gaps cannot be exercised here.
- **TTS is cleaner than a person.** Synthetic prosody has no breaths, no room
  tone, no mouth noise and no drifting level, and pauses are digital silence.
  A real recording has a noise floor that blurs every gap boundary. Scores on
  these fixtures are an upper bound on what the cutter does with real takes.
- **Defects are spelled out.** A real false start is rarely a clean phrase
  followed by exactly 0.5 s of silence. The fixtures test that the rules are
  applied, not that messy speech is recognised.
- **Voice-dependent.** Times are measured from the voice that built the media.
  Rebuilding with another engine or OS version changes every time, which is
  why media and golden files are regenerated and committed together.
