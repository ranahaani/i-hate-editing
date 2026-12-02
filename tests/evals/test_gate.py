"""evals/gate.py: pure checks over report dicts, with a boundary test for every threshold."""

import pytest

from evals import gate as GT
from evals.score_edl import load_thresholds

THRESHOLDS = load_thresholds()
F = "F02_retake_at_file_boundary"
SKILL, PROMPT = "a" * 64, "b" * 64
REC = f"evals/recordings/{F}/r1.json"

# One metric dict that meets every gated threshold.
GOOD = {"take_choice_correct": True, "must_keep_recall": 1.0, "must_remove_recall": 1.0,
        "forbidden_fragments_remaining": 0, "edges_on_clean_silence_rate": 1.0,
        "edges_inside_word_count": 0, "negation_or_forbidden_range_violations": 0,
        "seam_repeat_count": 0, "pad_in_window": True, "overlap_or_out_of_range_count": 0,
        "duration_ratio": 1.0, "in_bounds": True, "orphan_risk": 0,
        "edges_inside_asr_word_raw": 3}

# metric -> (value exactly at the boundary: passes, nearest value past it: fails)
BOUNDARY = {
    "take_choice_correct": (True, False),
    "must_keep_recall": (0.95, 0.9499),
    "must_remove_recall": (1.0, 0.9999),
    "forbidden_fragments_remaining": (0, 1),
    "edges_on_clean_silence_rate": (1.0, 0.9999),
    "edges_inside_word_count": (0, 1),
    "negation_or_forbidden_range_violations": (0, 1),
    "seam_repeat_count": (0, 1),
    "pad_in_window": (True, False),
    "overlap_or_out_of_range_count": (0, 1),
    "in_bounds": (True, False),
    "orphan_risk": (0, 1),
}


def det(rule_checks=10, fail=0, skip=0):
    return {"summary": {"rule_checks": rule_checks, "pass": rule_checks - fail - skip,
                        "fail": fail, "skip": skip, "known_defect_xfail": 0}}


def agent(metrics=None, failing=(), skill=SKILL, prompt=PROMPT, recording=REC):
    run = {"run": "r1", "recording": recording, "metrics": metrics, "failing": list(failing),
           "skill_sha256": skill, "task_prompt_sha256": prompt}
    return {"fixtures": {F: {"runs": 1, "passed": 1, "runs_detail": [run],
                             "cost_usd": {"mean": 0.5}, "wall_clock_s": {"mean": 100.0}}}}


def run_gate(deterministic=None, agent_report=None, fixtures=(F,), paths=(REC,)):
    return GT.gate(det() if deterministic is None else deterministic,
                   agent(GOOD) if agent_report is None else agent_report,
                   THRESHOLDS, list(fixtures), list(paths), SKILL, PROMPT)


def failures(result, name):
    return next(c["failures"] for c in result["checks"] if c["name"] == name)


def test_boundary_table_covers_every_gated_threshold():
    assert set(BOUNDARY) == set(GT._gated(THRESHOLDS))


@pytest.mark.parametrize("metric", sorted(BOUNDARY))
def test_threshold_boundary(metric):
    at, past = BOUNDARY[metric]
    assert run_gate(agent_report=agent({**GOOD, metric: at}))["pass"]
    result = run_gate(agent_report=agent({**GOOD, metric: past}))
    assert not result["pass"]
    assert [f.split(": ", 1)[1].split("=")[0] for f in failures(result, "agent")] == [metric]


def test_not_applicable_metric_passes_only_where_na_passes():
    assert run_gate(agent_report=agent({**GOOD, "take_choice_correct": None}))["pass"]
    assert not run_gate(agent_report=agent({**GOOD, "in_bounds": None}))["pass"]


def test_info_metrics_never_gate():
    assert run_gate(agent_report=agent({**GOOD, "duration_ratio": 9.9,
                                        "edges_inside_asr_word_raw": 99}))["pass"]


def test_gate_rechecks_thresholds_instead_of_trusting_report_pass():
    report = agent({**GOOD, "in_bounds": False})
    report["fixtures"][F]["runs_detail"][0]["pass"] = True
    assert not run_gate(agent_report=report)["pass"]


@pytest.mark.parametrize("failing,why", [(["run_failed"], "run failed"), ([], "no EDL")])
def test_failed_or_empty_run_fails(failing, why):
    result = run_gate(agent_report=agent(None, failing))
    assert failures(result, "agent") == [f"{F} run r1: {why}"]


def test_missing_fixture_recording_fails():
    result = run_gate(fixtures=(F, "F99_new"))
    assert failures(result, "agent") == ["F99_new: no recording"]


def test_report_not_matching_recordings_on_disk_fails():
    result = run_gate(paths=(REC, f"evals/recordings/{F}/r2.json"))
    assert "does not match the recordings on disk" in failures(result, "agent")[0]


@pytest.mark.parametrize("d,expect", [
    (det(), []),
    (det(fail=1), ["1 deterministic rule check(s) failed"]),
    (det(skip=1), ["1 deterministic rule check(s) skipped (ffmpeg missing?)"]),
    (det(rule_checks=0), ["no deterministic rule checks ran"]),
])
def test_deterministic_boundaries(d, expect):
    assert failures(run_gate(deterministic=d), "deterministic") == expect


def test_missing_reports_fail():
    result = GT.gate(None, None, THRESHOLDS, [F], [REC], SKILL, PROMPT)
    assert not result["pass"] and all(c["failures"] for c in result["checks"])


def test_fresh_recordings_pass():
    assert failures(run_gate(), "freshness") == []


@pytest.mark.parametrize("kw,msg", [
    ({"skill": "c" * 64}, "skill text changed: re-record with python -m evals.run_agent F02"),
    ({"skill": None}, "skill text changed: re-record with python -m evals.run_agent F02"),
    ({"prompt": "c" * 64}, "task prompt changed: re-record with python -m evals.run_agent F02"),
])
def test_stale_recordings_fail(kw, msg):
    result = run_gate(agent_report=agent(GOOD, **kw))
    assert not result["pass"]
    assert failures(result, "freshness")[0].startswith(msg)


def test_skill_hash_covers_skill_hard_rules_and_rules(tmp_path):
    for rel in ("SKILL.md", "HARD-RULES.md", "rules/cutting.md"):
        (tmp_path / rel).parent.mkdir(exist_ok=True)
        (tmp_path / rel).write_text("x")
    before = GT.skill_sha256(tmp_path)
    for rel in ("SKILL.md", "HARD-RULES.md", "rules/cutting.md"):
        (tmp_path / rel).write_text("y")
        after = GT.skill_sha256(tmp_path)
        assert after != before
        before = after


def test_judge_without_cache_is_skipped_not_passed():
    result = GT.judge_gate([], THRESHOLDS)
    assert result["pass"] is None
    assert "SKIPPED (not a pass)" in GT.markdown(result)


def test_judge_rescores_cache_against_thresholds():
    ok = {"fixture": F, "metric": "must_keep_recall", "score": 0.95}
    low = {**ok, "score": 0.9}
    unknown = {**ok, "metric": "judge_vibes"}
    assert GT.judge_gate([ok], THRESHOLDS)["pass"] is True
    assert GT.judge_gate([ok, low], THRESHOLDS)["pass"] is False
    assert "no gated threshold" in GT.judge_gate([unknown], THRESHOLDS)["checks"][0]["failures"][0]


def test_markdown_table_escapes_pipes_and_lists_fixtures():
    result = run_gate(agent_report=agent({**GOOD, "in_bounds": False}))
    md = GT.markdown(result, agent(GOOD))
    assert "| agent | FAIL |" in md and "**Overall: FAIL**" in md
    assert f"| {F} | 1/1 | 0.5 | 100.0 |" in md
