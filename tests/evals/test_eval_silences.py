"""silences.detect() against the golden gaps of every I1 fixture."""

import pytest

from evals import gaps as GP
from evals import golden as G
from silences import detect

PRECISION_TARGET = 0.95
RECALL_TARGET = 0.95
BOUNDARY_MAE_TARGET_MS = 50.0      # the fixtures' own tolerance (evals/fixtures/README.md step 5)

CUT_RULE = "cutting.md: silence gaps are the cut candidates"
CUT_CITE = "rules/cutting.md:32-41"


@pytest.fixture(scope="module")
def default_score():
    return GP.score(GP.DEFAULT_NOISE, GP.DEFAULT_MIN)


@pytest.mark.rule(CUT_RULE, CUT_CITE, "HARD-RULES 18")
def test_cut_candidates_precision_at_default(default_score, metrics):
    """rules/cutting.md:32 — every gap silences.py reports at -32dB/0.30s is a real golden gap."""
    metrics.update(default_score.as_dict())
    assert default_score.precision >= PRECISION_TARGET


@pytest.mark.rule(CUT_RULE, CUT_CITE, "HARD-RULES 18")
def test_cut_candidates_recall_at_default(default_score, metrics):
    """rules/cutting.md:32 — every golden gap at least 0.30s long is found at -32dB/0.30s."""
    metrics.update(default_score.as_dict())
    found = {(n, f, g["start"]) for n, f, g, _ in default_score.pairs}
    missed = [(n, g["source"], g["start"], g["end"]) for n in G.names() for g in G.load(n)["gaps"]
              if g["duration"] >= GP.DEFAULT_MIN and (n, g["source"], g["start"]) not in found]
    metrics["missed_eligible"] = missed
    assert default_score.recall >= RECALL_TARGET, missed


@pytest.mark.rule(CUT_RULE, CUT_CITE, "HARD-RULES 18")
def test_cross_check_edges_against_silence_boundary_error(default_score, metrics):
    """rules/cutting.md:40 — gap edges from the waveform sit within 50 ms of the golden edges on average."""
    metrics["boundary_mae_ms"] = round(default_score.mae_ms, 2)
    metrics["boundary_max_ms"] = round(1000 * max(default_score.edge_errors_s), 2)
    assert default_score.mae_ms <= BOUNDARY_MAE_TARGET_MS


@pytest.mark.rule("cutting.md: gap verdict table", "rules/cutting.md:34-38")
def test_gap_verdict_label_matches_cutting_table(default_score, metrics):
    """rules/cutting.md:34-38 — clean >= 0.40s, usable 0.15-0.40s, unsafe < 0.15s, per matched gap."""
    wrong = [(n, f, g["start"], g["duration"], G.cutting_label(g["duration"]), d["quality"])
             for n, f, g, d in default_score.pairs if G.cutting_label(g["duration"]) != d["quality"]]
    metrics.update({"labelled": len(default_score.pairs), "mismatched": wrong})
    assert not wrong


@pytest.mark.rule("cutting.md: gap verdict table", "rules/cutting.md:38", "HARD-RULES 6")
def test_mid_clause_pause_labelled_unsafe_when_detectable(metrics):
    """rules/cutting.md:38 — F07's 0.12s mid-clause pause is reported 'unsafe' once min_dur admits it."""
    name = "F07_short_mid_clause_pause"
    gold = next(g for g in G.load(name)["gaps"] if g["duration"] < G.CUTTING_USABLE_S)
    found = detect(G.media(name, "take1.mp4"), GP.DEFAULT_NOISE, 0.10)
    hit = [d for d in found if abs(d["start"] - gold["start"]) <= GP.MATCH_TOLERANCE_S]
    default_hit = [d for d in detect(G.media(name, "take1.mp4"))
                   if abs(d["start"] - gold["start"]) <= GP.MATCH_TOLERANCE_S]
    metrics.update({"golden": gold, "at_min_0.10": hit, "at_default_min_0.30": default_hit})
    assert len(hit) == 1 and hit[0]["quality"] == "unsafe"


@pytest.mark.rule(CUT_RULE, CUT_CITE)
def test_noise_threshold_sweep_table(metrics):
    """rules/cutting.md:32 — precision/recall/boundary error at -26, -32 and -38 dB (d=0.30s)."""
    rows = [GP.score(noise, GP.DEFAULT_MIN).as_dict() for noise in GP.SWEEP_NOISE]
    metrics["sweep"] = rows
    print("\nnoise    P       R       R(all)  MAE ms")
    for r in rows:
        print(f"{r['noise']:<8} {r['precision']:.3f}   {r['recall']:.3f}   "
              f"{r['recall_all_gaps']:.3f}   {r['boundary_mae_ms']:.1f}")
    assert [r["noise"] for r in rows] == list(GP.SWEEP_NOISE)
    assert all(r["detected"] > 0 for r in rows)
