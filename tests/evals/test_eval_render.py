"""render.py driven by hand-written oracle EDLs (evals/oracle/)."""

import pytest

from evals import audio
from evals import golden as G
from evals.render_run import render
from silences import detect
from verify import POP_MARGIN_DB, peak_db

NAMES = G.names()
DRIFT_LIMIT_S = 0.150          # render.py's own warning threshold / verify.DRIFT_LIMIT
AV_TOLERANCE_S = 0.050
CONTIGUITY_TOLERANCE_S = 0.001
FADE_S = 0.030                 # HARD-RULES 3
PAD_MIN_S, PAD_MAX_S = 0.030, 0.200   # HARD-RULES 7
EDGE_PROBE_S = 0.003           # first/last 3 ms of a segment, inside the 30 ms fade
BODY_PROBE = (0.060, 0.030)    # (offset, length) of a full-gain window past the fade
FADE_MIN_DROP_DB = 12.0        # a linear 30 ms ramp leaves the first 3 ms ~25 dB down


def _edge_drop_db(pcm, at, rate=audio.SAMPLE_RATE, entering=True):
    """dB by which the 3 ms at a segment edge sits below the speech just inside it."""
    i = int(round(at * rate))
    n = int(EDGE_PROBE_S * rate)
    off, length = (int(BODY_PROBE[0] * rate), int(BODY_PROBE[1] * rate))
    if entering:
        edge, body = pcm[i:i + n], pcm[i + off:i + off + length]
    else:
        edge, body = pcm[i - n:i], pcm[i - off - length:i - off]
    return audio.rms_db(body) - audio.rms_db(edge)


# ---------------------------------------------------------------- oracle coverage

@pytest.mark.rule("oracle EDLs match golden", "evals/fixtures/README.md golden.json")
@pytest.mark.parametrize("name", NAMES)
def test_oracle_edl_keeps_must_keep_and_drops_must_remove(name):
    """Oracle sanity — each hand-written EDL keeps every must_keep id and no must_remove id."""
    gold, edl = G.load(name), G.oracle_edl(name)
    files = {k: v.rsplit("/", 1)[-1] for k, v in edl["sources"].items()}

    def kept(row):
        return any(files[r["source"]] == row["source"] and r["start"] <= row["start"]
                   and row["end"] <= r["end"] for r in edl["ranges"])

    rows = {r["id"]: r for r in gold["script"]}
    assert all(kept(rows[i]) for i in gold["must_keep"])
    assert not any(kept(rows[i]) for i in gold["must_remove"])


# ---------------------------------------------------------------- HARD-RULES 2

@pytest.mark.rule("HARD-RULES 2: extract per segment, concat losslessly", "HARD-RULES.md:15-17")
@pytest.mark.parametrize("name", NAMES)
def test_extract_then_concat_render_succeeds(oracle_renders, name, metrics):
    """HARD-RULES 2 — render.py exits 0 on the oracle EDL and writes the cut and timeline.json."""
    r = oracle_renders[name]
    metrics["stdout_tail"] = r.proc.stdout.strip().splitlines()[-3:]
    assert r.proc.returncode == 0, r.proc.stderr[-800:]
    assert r.out.is_file() and r.timeline
    assert len(r.timeline["segments"]) == len(r.edl["ranges"])


# ---------------------------------------------------------------- HARD-RULES 5 / timeline math

@pytest.mark.rule("HARD-RULES 5: output-timeline times", "HARD-RULES.md:31-33")
@pytest.mark.parametrize("name", NAMES)
def test_timeline_out_ranges_contiguous(oracle_renders, name, metrics):
    """HARD-RULES 5 — out_start/out_end tile the output with no gap or overlap; seams are the joins."""
    tl = oracle_renders[name].timeline
    segs = tl["segments"]
    assert segs[0]["out_start"] == 0.0
    for a, b in zip(segs, segs[1:]):
        assert abs(b["out_start"] - a["out_end"]) <= CONTIGUITY_TOLERANCE_S
    assert abs(segs[-1]["out_end"] - tl["predicted_duration"]) <= CONTIGUITY_TOLERANCE_S
    assert tl["seams"] == [s["out_start"] for s in segs[1:]]
    metrics["out_minus_source_span_s"] = [
        round((s["out_end"] - s["out_start"]) - (s["source_end"] - s["source_start"]), 4) for s in segs]


ONSET_SEARCH_S = 0.15
ONSET_GAP_MIN_S = 0.05        # every kept phrase follows >= 50 ms of silence in the cut (pad or pause)
ONSET_TOLERANCE_S = 0.050     # the fixtures' own tolerance


def onset_errors_ms(r, gold, speed=1.0):
    """Rule 5 (and 9c's divide-by-speed) prediction vs. the speech onset silencedetect finds in the cut."""
    files = {k: v.rsplit("/", 1)[-1] for k, v in r.edl["sources"].items()}
    onsets = [g["end"] for g in detect(r.out, "-32dB", ONSET_GAP_MIN_S)]
    errors = []
    for seg, rng in zip(r.timeline["segments"], r.edl["ranges"]):
        for row in gold["script"]:
            if (row["text"] and files[seg["source"]] == row["source"]
                    and rng["start"] <= row["start"] < rng["end"]):
                predicted = (row["start"] - seg["source_start"]) / speed + seg["out_start"]
                near = min(onsets, key=lambda t: abs(t - predicted), default=None)
                ok = near is not None and abs(near - predicted) <= ONSET_SEARCH_S
                errors.append((row["id"], round(1000 * (near - predicted), 1) if ok else None))
    return errors


@pytest.mark.rule("HARD-RULES 5: output-timeline times", "HARD-RULES.md:31-33")
@pytest.mark.parametrize("name", NAMES)
def test_rule5_mapping_puts_each_phrase_where_timeline_says(oracle_renders, name, metrics):
    """HARD-RULES 5 — word_start - segment_start + segment_offset lands on the phrase onset in the cut (±50 ms)."""
    errors = onset_errors_ms(oracle_renders[name], G.load(name))
    metrics["onset_error_ms"] = errors
    assert all(e is not None and abs(e) <= 1000 * ONSET_TOLERANCE_S for _, e in errors), errors


@pytest.mark.rule("HARD-RULES 5: output-timeline times", "HARD-RULES.md:31-33", "verify.py DRIFT_LIMIT")
@pytest.mark.parametrize("name", NAMES)
def test_predicted_vs_actual_duration_drift_under_150ms(oracle_renders, name, metrics):
    """HARD-RULES 5 — the cut's real duration is within 150 ms of timeline.json's predicted_duration."""
    r = oracle_renders[name]
    actual = float(audio.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                              "-of", "default=nw=1:nk=1", r.out]).stdout)
    drift = abs(actual - r.timeline["predicted_duration"])
    metrics.update({"actual": actual, "predicted": r.timeline["predicted_duration"],
                    "drift_ms": round(1000 * drift, 1)})
    assert drift < DRIFT_LIMIT_S


@pytest.mark.rule("A/V sync: cut audio equals video", "HARD-RULES.md:15-17", "HARD-RULES.md:31-33")
@pytest.mark.parametrize("name", NAMES)
def test_cut_audio_duration_equals_video_duration(oracle_renders, name, metrics):
    """HARD-RULES 2/5 — the concatenated cut's audio stream lasts as long as its video stream (±50 ms)."""
    st = audio.streams(oracle_renders[name].out)
    diff = st["audio"]["duration"] - st["video"]["duration"]
    metrics.update({"audio_s": st["audio"]["duration"], "video_s": st["video"]["duration"],
                    "diff_ms": round(1000 * diff, 1)})
    assert abs(diff) <= AV_TOLERANCE_S


# ---------------------------------------------------------------- HARD-RULES 7

@pytest.mark.rule("HARD-RULES 7: pad 30-200 ms", "HARD-RULES.md:35-36")
@pytest.mark.parametrize("name", NAMES)
def test_pad_applied_inside_30_200ms(oracle_renders, name, metrics):
    """HARD-RULES 7 — every segment's source range is the EDL range widened by a 30-200 ms pad."""
    r = oracle_renders[name]
    pads = []
    for rng, seg in zip(r.edl["ranges"], r.timeline["segments"]):
        pads += [round(rng["start"] - seg["source_start"], 3), round(seg["source_end"] - rng["end"], 3)]
    metrics["pads_s"] = pads
    assert all(PAD_MIN_S - 0.0005 <= p <= PAD_MAX_S + 0.0005 for p in pads)


@pytest.mark.rule("HARD-RULES 7: pad 30-200 ms", "HARD-RULES.md:35-36")
@pytest.mark.parametrize("pad_in,pad_out,want_in,want_out",
                         [(0.0, 0.5, PAD_MIN_S, PAD_MAX_S), (0.005, 0.25, PAD_MIN_S, PAD_MAX_S),
                          (0.1, 0.1, 0.1, 0.1)])
def test_pad_outside_window_is_clamped(tmp_path, pad_in, pad_out, want_in, want_out, metrics):
    """HARD-RULES 7 — an EDL pad outside 30-200 ms is clamped into the window, not used as written."""
    edl = G.oracle_edl("F01_clean_single_take")
    edl["pad"] = {"in": pad_in, "out": pad_out}
    r = render(edl, tmp_path / "studio", extra=("--preview",))
    assert r.proc.returncode == 0, r.proc.stderr
    seg, rng = r.timeline["segments"][0], edl["ranges"][0]
    got = (round(rng["start"] - seg["source_start"], 3), round(seg["source_end"] - rng["end"], 3))
    metrics["applied_pad_s"] = got
    assert got == (want_in, want_out)


# ---------------------------------------------------------------- HARD-RULES 3

def _midword_edl():
    """Two ranges of F01 whose edges all fall inside words, joined mid-speech."""
    edl = G.oracle_edl("F01_clean_single_take")
    edl["ranges"] = [{"source": "take1", "start": 1.20, "end": 2.20, "beat": "A"},
                     {"source": "take1", "start": 4.10, "end": 5.10, "beat": "B"}]
    edl["pad"] = {"in": 0.03, "out": 0.03}
    return edl


@pytest.fixture(scope="module")
def midword_render(tmp_path_factory):
    return render(_midword_edl(), tmp_path_factory.mktemp("midword") / "studio")


@pytest.mark.rule("HARD-RULES 3: 30 ms fade at every boundary", "HARD-RULES.md:19-20")
def test_fade_30ms_present_at_every_segment_edge(midword_render, metrics):
    """HARD-RULES 3 — each segment's first and last 3 ms sit well below the speech just inside the 30 ms fade."""
    r = midword_render
    assert r.proc.returncode == 0, r.proc.stderr
    pcm = audio.decode(r.out)
    drops = []
    for seg in r.timeline["segments"]:
        drops.append(round(_edge_drop_db(pcm, seg["out_start"], entering=True), 1))
        drops.append(round(_edge_drop_db(pcm, seg["out_end"], entering=False), 1))
    metrics["edge_drop_db"] = drops
    assert all(d >= FADE_MIN_DROP_DB for d in drops), drops


@pytest.mark.rule("HARD-RULES 3: 30 ms fade at every boundary", "HARD-RULES.md:19-20")
def test_fade_probe_detects_a_missing_fade(tmp_path, metrics):
    """HARD-RULES 3 control — the same mid-word cut without afade fails the edge probe, so the probe is sensitive."""
    src = G.media("F01_clean_single_take", "take1.mp4")
    out = tmp_path / "nofade.mp4"
    audio.run(["ffmpeg", "-y", "-v", "error", "-ss", "1.170", "-t", "1.060", "-i", src,
               "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-vn", out])
    pcm = audio.decode(out)
    drop = _edge_drop_db(pcm, 0.0, entering=True)
    metrics["edge_drop_db_without_fade"] = round(drop, 1)
    assert drop < FADE_MIN_DROP_DB


@pytest.mark.rule("HARD-RULES 3: 30 ms fade at every boundary", "HARD-RULES.md:19-20", "verify.py POP_MARGIN_DB")
def test_no_peak_spike_at_midword_seam(midword_render, metrics):
    """HARD-RULES 3 — at a mid-speech seam the peak is not POP_MARGIN_DB above both neighbours."""
    r = midword_render
    rows = []
    for t in r.timeline["seams"]:
        seam, pre, post = peak_db(r.out, t - 0.03, 0.06), peak_db(r.out, t - 0.25, 0.20), peak_db(r.out, t + 0.05, 0.20)
        rows.append({"at": t, "seam_db": seam, "before_db": pre, "after_db": post})
        assert None not in (seam, pre, post), "seam window unmeasurable"
        assert not (seam > pre + POP_MARGIN_DB and seam > post + POP_MARGIN_DB)
    metrics["seams"] = rows


@pytest.mark.rule("HARD-RULES 3: 30 ms fade at every boundary", "HARD-RULES.md:19-20", "verify.py POP_MARGIN_DB")
@pytest.mark.parametrize("name", [n for n in NAMES if len(G.oracle_edl(n)["ranges"]) > 1])
def test_no_peak_spike_at_oracle_seams(oracle_renders, name, metrics):
    """HARD-RULES 3 — no oracle seam's peak exceeds both neighbours by POP_MARGIN_DB."""
    r = oracle_renders[name]
    rows = []
    for t in r.timeline["seams"]:
        seam, pre, post = peak_db(r.out, t - 0.03, 0.06), peak_db(r.out, t - 0.25, 0.20), peak_db(r.out, t + 0.05, 0.20)
        rows.append({"at": t, "seam_db": seam, "before_db": pre, "after_db": post})
        pop = (None not in (seam, pre, post)
               and seam > pre + POP_MARGIN_DB and seam > post + POP_MARGIN_DB)
        assert not pop
    metrics["seams"] = rows


# ---------------------------------------------------------------- HARD-RULES 9c

SPEED = 1.2


@pytest.fixture(scope="module")
def sped_render(tmp_path_factory):
    edl = G.oracle_edl("F01_clean_single_take")
    edl["speed"] = SPEED
    return render(edl, tmp_path_factory.mktemp("sped") / "studio", extra=("--preview",))


@pytest.mark.rule("HARD-RULES 9c: speed in the render, -ss/-t before -i", "HARD-RULES.md:59-65")
def test_speed_trap_not_sprung_segment_is_span_over_speed(sped_render, metrics):
    """HARD-RULES 9c — at 1.2x the segment lasts ~source_span/1.2, not source_span: -t did not cancel the speed."""
    r = sped_render
    assert r.proc.returncode == 0, r.proc.stderr
    seg = r.timeline["segments"][0]
    span = seg["source_end"] - seg["source_start"]
    st = audio.streams(r.out)
    metrics.update({"source_span": round(span, 3), "expected": round(span / SPEED, 3),
                    "video_s": st["video"]["duration"], "audio_s": st["audio"]["duration"]})
    for got in (st["video"]["duration"], st["audio"]["duration"]):
        assert abs(got - span / SPEED) < abs(got - span)


@pytest.mark.rule("HARD-RULES 9c: speed in the render, -ss/-t before -i", "HARD-RULES.md:59-65")
@pytest.mark.xfail(strict=True, reason="known skill defect B1: see evals/FINDINGS.md")
def test_sped_segment_audio_video_and_timeline_agree_within_50ms(sped_render, metrics):
    """HARD-RULES 9c — a 1.2x segment's audio, video and timeline duration all equal source_span/1.2 (±50 ms)."""
    r = sped_render
    seg = r.timeline["segments"][0]
    want = (seg["source_end"] - seg["source_start"]) / SPEED
    st = audio.streams(r.out)
    got = {"video_s": st["video"]["duration"], "audio_s": st["audio"]["duration"],
           "timeline_s": seg["out_end"] - seg["out_start"]}
    metrics.update({"expected_s": round(want, 3), **got,
                    "errors_ms": {k: round(1000 * (v - want), 1) for k, v in got.items()}})
    assert all(abs(v - want) <= AV_TOLERANCE_S for v in got.values()), metrics["errors_ms"]


@pytest.mark.rule("HARD-RULES 9c: speed in the render, -ss/-t before -i", "HARD-RULES.md:59-65",
                  "HARD-RULES.md:31-33")
def test_sped_multi_segment_offsets_divided_by_speed(tmp_path, metrics):
    """HARD-RULES 9c — in a 9-segment 1.2x cut, (offset / speed) + out_start lands on every phrase onset (±50 ms)."""
    gold = G.load("F01_clean_single_take")
    edl = G.oracle_edl("F01_clean_single_take")
    edl["speed"] = SPEED
    edl["ranges"] = [{"source": "take1", "start": r["start"], "end": r["end"]}
                     for r in gold["script"] if r["text"]] * 3
    r = render(edl, tmp_path / "studio", extra=("--preview",))
    assert r.proc.returncode == 0, r.proc.stderr
    errors = onset_errors_ms(r, gold, SPEED)
    metrics["onset_error_ms"] = errors
    assert all(e is not None and abs(e) <= 1000 * ONSET_TOLERANCE_S for _, e in errors), errors


@pytest.mark.rule("HARD-RULES 9c: speed in the render, -ss/-t before -i", "HARD-RULES.md:59-65")
def test_speed_trap_control_t_after_input_cancels_speed(tmp_path, metrics):
    """HARD-RULES 9c control — with -t after -i a 1.2x encode is NOT shortened, so the trap test can fail."""
    src = G.media("F01_clean_single_take", "take1.mp4")
    start, span = 0.45, 3.0          # leaves enough source for the output-side -t to fill
    out = tmp_path / "trap.mp4"
    audio.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{start}", "-i", src, "-t", f"{span}",
               "-vf", f"setpts=PTS/{SPEED}", "-af", f"atempo={SPEED}",
               "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", out])
    dur = audio.streams(out)["video"]["duration"]
    metrics.update({"trap_duration": dur, "sped_would_be": round(span / SPEED, 3)})
    assert abs(dur - span) < abs(dur - span / SPEED)


@pytest.mark.rule("A/V sync: cut audio equals video", "HARD-RULES.md:15-17", "HARD-RULES.md:31-33")
@pytest.mark.parametrize("reps", [1, 9])
def test_av_difference_does_not_accumulate_over_segments(tmp_path, reps, metrics):
    """HARD-RULES 2 — with 3 or 27 concatenated segments, audio and video durations still agree within 50 ms."""
    gold = G.load("F01_clean_single_take")
    edl = G.oracle_edl("F01_clean_single_take")
    edl["ranges"] = [{"source": "take1", "start": r["start"], "end": r["end"]}
                     for r in gold["script"] if r["text"]] * reps
    r = render(edl, tmp_path / "studio", extra=("--preview",))
    assert r.proc.returncode == 0, r.proc.stderr
    st = audio.streams(r.out)
    diff = st["audio"]["duration"] - st["video"]["duration"]
    metrics.update({"segments": len(edl["ranges"]), "audio_s": st["audio"]["duration"],
                    "video_s": st["video"]["duration"], "diff_ms": round(1000 * diff, 1)})
    assert abs(diff) <= AV_TOLERANCE_S
