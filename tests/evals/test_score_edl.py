"""evals/score_edl.py validated on hand-built oracle EDLs and seeded-bad EDLs."""

import copy
import json

import pytest

from evals import golden as G
from evals import score_edl as S

# Failure class -> exactly the metrics it must fail. Kept here as well as in
# each file's expect_fail so editing a data file cannot weaken the check.
EXPECTED = {
    "retake_kept": ["forbidden_fragments_remaining", "in_bounds", "must_remove_recall",
                    "seam_repeat_count", "take_choice_correct"],
    "false_start_kept": ["forbidden_fragments_remaining", "in_bounds", "must_remove_recall"],
    "dead_air_kept": ["in_bounds", "must_remove_recall"],
    "mid_clause_edge": ["edges_on_clean_silence_rate", "negation_or_forbidden_range_violations"],
    "negation_lopped": ["forbidden_fragments_remaining", "must_keep_recall",
                        "negation_or_forbidden_range_violations"],
    "edge_inside_word": ["edges_inside_word_count", "edges_on_clean_silence_rate",
                         "must_keep_recall", "orphan_risk"],
    "repeated_word_at_join": ["forbidden_fragments_remaining", "in_bounds", "must_remove_recall",
                              "seam_repeat_count"],
    "over_trimmed": ["in_bounds"],
    "wrong_take_order": ["take_choice_correct"],
}


def _load(path):
    return json.loads(path.read_text())


def test_thresholds_cover_every_metric_with_a_reason():
    th = S.load_thresholds()
    assert sorted(th) == sorted(S.METRICS)
    for metric, rule in th.items():
        assert rule["op"] in ("==", ">=", "<=", "info"), metric
        assert rule.get("reason"), metric


def test_every_fixture_has_frozen_words_and_an_oracle():
    for name in G.names():
        words = _load(G.FIXTURE_DIR / name / "words.json")
        assert words["model"] == "ggml-large-v3-turbo.bin"
        assert sorted(words["sources"]) == sorted(s["file"] for s in G.load(name)["sources"])
        assert S.oracle_path(name).is_file()


@pytest.mark.parametrize("name", G.names())
def test_oracle_passes_every_metric(name):
    m = S.score(_load(S.oracle_path(name)), G.FIXTURE_DIR / name)
    assert S.failing(m) == []
    assert m["must_keep_recall"] == 1.0
    assert m["must_remove_recall"] == 1.0
    assert m["edges_on_clean_silence_rate"] == 1.0


def test_seeded_bad_set_is_complete():
    assert sorted(p.name.removesuffix(".edl.json") for p in S.bad_cases()) == sorted(EXPECTED)


@pytest.mark.parametrize("slug", sorted(EXPECTED))
def test_seeded_bad_fails_exactly_the_intended_metrics(slug):
    edl = _load(S.ORACLE_BAD_DIR / f"{slug}.edl.json")
    assert edl["expect_fail"] == EXPECTED[slug]
    m = S.score(edl, G.FIXTURE_DIR / edl["fixture"])
    assert S.failing(m) == EXPECTED[slug], json.dumps(m, indent=1)


@pytest.mark.parametrize("path", [S.oracle_path(n) for n in G.names()] + S.bad_cases(),
                         ids=lambda p: p.name)
def test_score_is_deterministic_and_does_not_mutate_the_edl(path):
    edl = _load(path)
    fixture = G.FIXTURE_DIR / edl["fixture"]
    before = copy.deepcopy(edl)
    first = json.dumps(S.score(edl, fixture), sort_keys=True)
    second = json.dumps(S.score(copy.deepcopy(edl), fixture), sort_keys=True)
    assert first == second
    assert edl == before


def test_out_of_range_overlap_and_pad_are_caught():
    name = "F01_clean_single_take"
    edl = _load(S.oracle_path(name))
    edl["ranges"] = edl["ranges"] + [dict(edl["ranges"][0], start=8.0, end=9.9)]
    edl["pad"] = {"in": 0.0, "out": 0.3}
    m = S.score(edl, G.FIXTURE_DIR / name)
    assert m["overlap_or_out_of_range_count"] == 2   # end past 9.3 s, and overlaps range 0
    assert m["pad_in_window"] is False
