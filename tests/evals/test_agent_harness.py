"""The agent-eval harness: recording helpers and the scorer, without calling Claude."""

import json

from evals import golden as G
from evals import run_agent as R
from evals import score_run as S

F02 = "F02_retake_at_file_boundary"


def _recording(tmp_path, edl, run="r1", cost=0.5, wall=100.0):
    d = tmp_path / F02
    d.mkdir(parents=True, exist_ok=True)
    rec = {"fixture": F02, "run": run, "edl": edl, "total_cost_usd": cost, "num_turns": 10,
           "wall_clock_s": wall, "skill_paths": {"ground_truth_refs": [], "real_skill_refs": []},
           "stage_timings": {"render": {"calls": [], "total_seconds": 2.0}}}
    (d / f"{run}.json").write_text(json.dumps(rec))
    return d / f"{run}.json"


def test_oracle_recording_passes_and_missing_edl_fails(tmp_path):
    _recording(tmp_path, G.oracle_edl(F02), "r1", cost=0.4, wall=100.0)
    _recording(tmp_path, None, "r2", cost=0.6, wall=300.0)
    rep = S.build(S.recordings(tmp_path), S.load_thresholds())
    f = rep["fixtures"][F02]
    assert [r["pass"] for r in f["runs_detail"]] == [True, False]
    assert f["pass_rate"] == 0.5 and not f["all_pass"]
    assert f["cost_usd"]["mean"] == 0.5
    assert rep["summary"]["wall_clock_s"] == {"p50": 100.0, "p95": 300.0, "mean": 200.0}
    assert f["metrics"]["must_keep_recall"]["min"] == 1.0


def test_stage_timings_pair_tool_use_with_result():
    use = {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "a", "name": "Bash",
         "input": {"command": "python3 x/scripts/render.py --studio studio"}}]}}
    done = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a"}]}}
    out = R.stage_timings([(1.0, use), (4.5, done)])
    assert out["render"]["total_seconds"] == 3.5


def test_words_transcript_of_oracle_is_the_expected_cut():
    text = R.words_transcript(G.oracle_edl(F02), F02)
    expected = " ".join(G.load(F02)["expected_cut_text"])
    assert text.split() == expected.replace(".", "").split()


def test_skill_hash_is_stable_and_sandbox_hides_answers(tmp_path, monkeypatch):
    assert R.skill_sha256() == R.skill_sha256()
    monkeypatch.setattr(R.tempfile, "mkdtemp", lambda prefix: str(tmp_path / "box"))
    (tmp_path / "box").mkdir()
    box = R.make_sandbox(F02)
    names = sorted(p.name for p in box.iterdir())
    assert names == [".claude", "take1.mp4", "take2.mp4"]
    assert (box / ".claude" / "skills" / "i-hate-editing").resolve() == G.ROOT


def test_score_record_fails_errored_or_nonzero_runs():
    from evals import score_run as SR
    th = {"must_keep_recall": {"min": 1.0}}
    base = {"fixture": "F02_retake_at_file_boundary", "edl": {"ranges": []}}
    for extra in ({"is_error": True}, {"exit_code": 1}, {"timed_out": True}):
        out = SR.score_record({**base, **extra}, th)
        assert out["pass"] is False and out["failing"] == ["run_failed"], extra
    assert SR.run_failed({**base, "exit_code": None, "is_error": False}) is False
    assert SR.run_failed({**base, "exit_code": 0, "is_error": False}) is False
