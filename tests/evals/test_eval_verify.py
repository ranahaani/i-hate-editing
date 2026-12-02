"""verify.py's mechanical checks: repeated_runs() and seam pop detection. No ASR."""

import json

import numpy as np
import pytest

import verify
from evals import audio
from evals import golden as G
from evals.repeat_cases import CASES, tokens
from verify import POP_MARGIN_DB, peak_db, repeated_runs

REPEAT_RULE = "cutting.md: repeated words across a join"
REPEAT_CITE = "rules/cutting.md:106-121"
POP_RULE = "HARD-RULES 3: 30 ms fade at every boundary"
POP_CITE = "HARD-RULES.md:19-20"
PRECISION_TARGET = 0.95
RECALL_TARGET = 0.95


def _score():
    tp = fp = fn = 0
    rows = []
    for c in CASES:
        got = set(repeated_runs(tokens(c)))
        want = set(c.expect)
        tp += len(got & want)
        fp += len(got - want)
        fn += len(want - got)
        rows.append({"id": c.id, "kind": c.kind, "defect": c.defect, "want": sorted(want),
                     "got": sorted(got), "ok": got == want})
    return tp, fp, fn, rows


@pytest.fixture(scope="module")
def repeat_score():
    return _score()


def test_case_set_size():
    """Not a rule check: the planted set holds at least 25 cases, repeats and non-repeats."""
    assert len(CASES) >= 25
    assert any(c.expect for c in CASES) and any(not c.expect for c in CASES)
    assert any(c.kind == "grammatical" for c in CASES)


@pytest.mark.rule(REPEAT_RULE, REPEAT_CITE)
def test_repeated_runs_precision(repeat_score, metrics):
    """rules/cutting.md:108-119 — every adjacent repeat repeated_runs() reports was planted."""
    tp, fp, fn, rows = repeat_score
    precision = tp / (tp + fp) if tp + fp else 1.0
    metrics.update({"tp": tp, "fp": fp, "fn": fn, "precision": round(precision, 4),
                    "false_positives": [r for r in rows if set(r["got"]) - set(r["want"])]})
    assert precision >= PRECISION_TARGET


@pytest.mark.rule(REPEAT_RULE, REPEAT_CITE)
@pytest.mark.xfail(strict=True, reason="known skill defect B2-B4: see evals/FINDINGS.md")
def test_repeated_runs_recall(repeat_score, metrics):
    """rules/cutting.md:108-111 — stutters, phrase and whole-sentence repeats are all reported."""
    tp, fp, fn, rows = repeat_score
    recall = tp / (tp + fn) if tp + fn else 1.0
    metrics.update({"tp": tp, "fp": fp, "fn": fn, "recall": round(recall, 4),
                    "missed": [r for r in rows if set(r["want"]) - set(r["got"])]})
    assert recall >= RECALL_TARGET


KNOWN_DEFECTS = {"single_letter_i": "B3", "sentence_16": "B4", "two_separate": "B2"}
CASE_PARAMS = [pytest.param(c, id=c.id, marks=[pytest.mark.xfail(
    strict=True, reason=f"known skill defect {KNOWN_DEFECTS[c.id]}: see evals/FINDINGS.md")]
    if c.id in KNOWN_DEFECTS else []) for c in CASES]


@pytest.mark.rule(REPEAT_RULE, REPEAT_CITE)
@pytest.mark.parametrize("case", CASE_PARAMS)
def test_repeated_runs_case(case, metrics):
    """rules/cutting.md:117-120 — per case, the reported repeats equal the planted adjacent repeats."""
    got = repeated_runs(tokens(case))
    metrics.update({"text": case.text, "want": list(case.expect), "got": got, "defect": case.defect})
    assert set(got) == set(case.expect)


@pytest.mark.rule(REPEAT_RULE, REPEAT_CITE)
def test_grammatical_doubles_are_surfaced_not_hidden(metrics):
    """rules/cutting.md:117-120 — 'that that' is flagged mechanically; the editor decides, the detector does not."""
    grammatical = [c for c in CASES if c.kind == "grammatical"]
    flagged = {c.id: repeated_runs(tokens(c)) for c in grammatical}
    defect_fp = sum(1 for c in grammatical if flagged[c.id])
    metrics.update({"flagged": flagged, "non_defect_flags": defect_fp,
                    "defect_level_precision_note": "grammatical doubles count as non-defects here"})
    assert all(flagged.values())


# ---------------------------------------------------------------- pop detection

RATE = audio.SAMPLE_RATE
SEAM_AT = 2.0


def _voice_like(seconds):
    t = np.arange(int(seconds * RATE)) / RATE
    env = 0.5 + 0.5 * np.sin(2 * np.pi * 3 * t) ** 2       # syllable-rate wobble
    return 0.1 * env * np.sin(2 * np.pi * 180 * t)          # ~ -20 dBFS


def _seam_clip(tmp_path, click):
    pcm = _voice_like(4.0)
    if click:
        i = int(SEAM_AT * RATE)
        pcm[i:i + 96] = np.where(np.arange(96) % 2, -0.95, 0.95)   # 2 ms full-scale step train
    return audio.wav_on_black(audio.write_wav(tmp_path / "seam.wav", pcm), tmp_path / "seam.mp4",
                              size="320x568")


def _pop(path, t):
    seam, pre, post = peak_db(path, t - 0.03, 0.06), peak_db(path, t - 0.25, 0.20), peak_db(path, t + 0.05, 0.20)
    return (seam, pre, post), (None not in (seam, pre, post)
                               and seam > pre + POP_MARGIN_DB and seam > post + POP_MARGIN_DB)


@pytest.mark.rule(POP_RULE, POP_CITE, "verify.py POP_MARGIN_DB")
def test_peak_db_flags_click_at_seam(tmp_path, metrics):
    """HARD-RULES 3 — a deliberate 2 ms click at a seam reads POP_MARGIN_DB above both neighbours."""
    levels, pop = _pop(_seam_clip(tmp_path, click=True), SEAM_AT)
    metrics["seam_before_after_db"] = levels
    assert pop


@pytest.mark.rule(POP_RULE, POP_CITE, "verify.py POP_MARGIN_DB")
def test_peak_db_quiet_on_clean_seam(tmp_path, metrics):
    """HARD-RULES 3 control — the same audio without the click is not flagged."""
    levels, pop = _pop(_seam_clip(tmp_path, click=False), SEAM_AT)
    metrics["seam_before_after_db"] = levels
    assert not pop


def _fake_transcribe(golden, timeline):
    """Mock verify.transcribe_window with golden phrase text mapped through the timeline."""
    def run(video, start, dur, model, lang, workdir, idx):
        words = []
        for seg in timeline["segments"]:
            for row in golden["script"]:
                if not (row["text"] and row["source"] == f"{seg['source']}.mp4"
                        and seg["source_start"] <= row["start"] < seg["source_end"]):
                    continue
                at = row["start"] - seg["source_start"] + seg["out_start"]
                if start <= at < start + dur:
                    words += [{"start": at - start, "end": at - start, "text": w}
                              for w in row["text"].split()]
        return words
    return run


def _run_verify(monkeypatch, studio, golden):
    tl = json.loads((studio / "timeline.json").read_text())
    monkeypatch.setattr(verify, "find_model", lambda name: "mock-model")
    monkeypatch.setattr(verify, "transcribe_window", _fake_transcribe(golden, tl))
    monkeypatch.setattr("sys.argv", ["verify.py", "--studio", str(studio)])
    code = verify.main()
    return code, json.loads((studio / "verify" / "report.json").read_text())


@pytest.mark.rule(REPEAT_RULE, REPEAT_CITE, "HARD-RULES 12")
def test_verify_main_clean_on_oracle_f05(oracle_renders, monkeypatch, metrics):
    """rules/cutting.md:108 — verify.py (ASR mocked from golden) finds no repeat or pop in the F05 oracle cut."""
    r = oracle_renders["F05_repeated_word_at_join"]
    code, rep = _run_verify(monkeypatch, r.studio, G.load("F05_repeated_word_at_join"))
    metrics.update({"exit": code, "problems": rep["problems"]})
    assert code == 0 and not rep["problems"]


@pytest.mark.rule(REPEAT_RULE, REPEAT_CITE, "HARD-RULES 12")
def test_verify_main_flags_so_so_when_stray_word_kept(tmp_path, monkeypatch, metrics):
    """rules/cutting.md:108 — keeping take1's stray 'So.' makes verify.py report 'so' at the seam."""
    from evals.render_run import render
    name = "F05_repeated_word_at_join"
    edl = G.oracle_edl(name)
    edl["ranges"][0]["end"] = 3.145          # through s2 'So.'
    r = render(edl, tmp_path / "studio", extra=("--preview",))
    assert r.proc.returncode == 0, r.proc.stderr
    code, rep = _run_verify(monkeypatch, r.studio, G.load(name))
    metrics.update({"exit": code, "problems": rep["problems"],
                    "repeated": [s["repeated"] for s in rep["seams"]]})
    assert code == 2 and rep["seams"][0]["repeated"] == ["so"]
