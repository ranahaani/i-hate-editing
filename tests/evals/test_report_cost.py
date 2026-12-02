"""evals/report_cost.py: aggregation over synthetic records, and the committed report and
README block stay in step with the recordings. Never writes a report file."""

import json

import pytest

from evals import report_cost as RC
from evals.score_run import RECORDINGS, recordings


def rec(fixture, run, cost, wall, turns=10, transcribe=2.0, render=1.0, verify=None, out=100):
    stages = {"transcribe": {"total_seconds": transcribe}, "render": {"total_seconds": render}}
    if verify is not None:
        stages["verify"] = {"total_seconds": verify}
    return {"fixture": fixture, "run": run, "started_utc": run, "total_cost_usd": cost,
            "num_turns": turns, "wall_clock_s": wall, "stage_timings": stages,
            "usage": {"input_tokens": 5, "cache_creation_input_tokens": 50,
                      "cache_read_input_tokens": 500, "output_tokens": out,
                      "output_tokens_details": {"thinking_tokens": 7}},
            "agent_model": "m", "whisper_model": ["w.bin"], "cli_version": "1.0"}


RECORDS = [rec("F01", "20261201T000000Z", 0.5, 100.0, verify=3.0),
           rec("F01", "20261201T010000Z", 0.7, 140.0, turns=20, out=300),
           rec("F02", "20261202T000000Z", 0.4, 60.0)]


def test_per_fixture_and_overall_aggregates():
    r = RC.build(RECORDS, [])
    f1 = r["fixtures"]["F01"]
    assert f1["runs"] == 2
    assert f1["wall_clock_s"] == {"n": 2, "mean": 120.0, "p50": 100.0, "p95": 140.0}
    assert f1["cost_usd"] == {"mean_per_run": 0.6, "total": 1.2}
    assert f1["num_turns"] == {"mean": 15.0, "max": 20}
    assert f1["tokens_mean_per_run"]["output"] == 200.0
    assert f1["stage_s"]["verify"]["n"] == 1
    o = r["overall"]
    assert o["runs"] == 3 and o["cost_usd"]["total"] == 1.6
    assert o["cost_usd_per_full_eval"] == 1.0  # mean F01 0.6 + mean F02 0.4
    assert o["wall_clock_s"]["p95"] == 140.0


def test_meta_lists_models_dates_and_repeats():
    m = RC.build(RECORDS, [])["meta"]
    assert m["run_dates_utc"] == ["20261201T000000Z", "20261202T000000Z"]
    assert m["agent_models"] == ["m"] and m["whisper_models"] == ["w.bin"]
    assert m["repeats_per_fixture"] == {"min": 1, "max": 2}


def test_missing_stage_is_not_zero():
    r = RC.build([rec("F02", "20261202T000000Z", 0.4, 60.0)], [])
    assert r["fixtures"]["F02"]["stage_s"]["verify"] == {"n": 0, "mean": None, "p50": None, "p95": None}


def test_judge_and_captions_absent_are_never_zero_cost():
    r = RC.build(RECORDS, [{"fixture": "F01", "metric": "x", "score": 1}])
    assert r["judge"]["present"] is False and r["judge"]["total_usd"] is None
    assert r["captions"]["present"] is False and r["captions"]["total_usd"] is None


def test_judge_cost_summed_when_recorded():
    j = RC.judge_costs([{"cost_usd": 0.01, "model": "j"}, {"cost_usd": 0.02, "model": "j"}])
    assert j == {"present": True, "entries": 2, "total_usd": 0.03, "models": ["j"]}


def test_full_eval_cost_unknown_when_a_fixture_has_no_cost():
    r = RC.build([rec("F01", "20261201T000000Z", None, 10.0), rec("F02", "20261202T000000Z", 0.4, 9.0)], [])
    assert r["overall"]["cost_usd_per_full_eval"] is None


def test_replace_block_requires_markers():
    with pytest.raises(ValueError):
        RC.replace_block("no markers", "x")
    assert RC.replace_block(f"a {RC.BEGIN} old {RC.END} b", "NEW") == "a NEW b"


def _committed(path):
    return json.loads(path.read_text())


def test_committed_cost_report_matches_recordings():
    built = RC.build([_committed(p) for p in recordings(RECORDINGS)],
                     [_committed(p) for p in sorted(RC.JUDGE_CACHE.glob("*.json"))])
    committed = _committed(RC.REPORT)
    built.pop("generated_utc"), committed.pop("generated_utc")
    assert built == committed, "stale: run python -m evals.report_cost --readme"


def test_readme_results_block_is_generated():
    block = RC.readme_block(_committed(RC.REPORT), _committed(RC.AGENT_REPORT),
                            _committed(RC.DETERMINISTIC))
    assert block in RC.README.read_text(), "README results block is stale or hand-edited: " \
                                           "run python -m evals.report_cost --readme"
