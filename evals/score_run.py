"""Score every agent recording and write evals/reports/agent_latest.json.

    python -m evals.score_run [--out evals/reports/agent_latest.json]
    python -m evals.score_run --replay   # CI: re-score committed recordings -> agent_replay.json

For each evals/recordings/<fixture>/<run>.json: score_edl.score on the EDL the
agent wrote, pass/fail per metric against thresholds.yaml, then per fixture
the mean and min of every metric across repeats, plus cost and latency.
A run that wrote no EDL scores None on every metric and fails every gate.
"""

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

from evals import golden as G
from evals.score_edl import METRICS, failing, load_thresholds, score

RECORDINGS = G.ROOT / "evals" / "recordings"
REPORT = G.ROOT / "evals" / "reports" / "agent_latest.json"
REPLAY_REPORT = G.ROOT / "evals" / "reports" / "agent_replay.json"


def recordings(root=RECORDINGS):
    return sorted(p for p in root.glob("*/*.json"))


def percentile(values, q):
    """Nearest-rank percentile; None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


def mean(values):
    return round(sum(values) / len(values), 4) if values else None


def as_number(v):
    return float(v) if isinstance(v, (bool, int, float)) else None


def run_failed(rec):
    """Infrastructure/agent failure that must never be scored as a pass.

    exit_code may be None for --recollect records (documented); anything else
    non-zero, is_error true or a timeout is a failed run (e.g. session limit).
    """
    return bool(rec.get("is_error")) or bool(rec.get("timed_out")) \
        or rec.get("exit_code") not in (None, 0)


def score_record(rec, thresholds):
    if run_failed(rec):
        return {"metrics": None, "failing": ["run_failed"], "pass": False}
    if not rec.get("edl"):
        return {"metrics": None, "failing": sorted(thresholds), "pass": False}
    metrics = score(rec["edl"], G.FIXTURE_DIR / rec["fixture"])
    bad = failing(metrics, thresholds)
    return {"metrics": metrics, "failing": bad, "pass": not bad}


def run_row(path, rec, scored):
    shown = path.relative_to(G.ROOT) if path.is_relative_to(G.ROOT) else path
    return {"run": rec["run"], "recording": str(shown),
            "pass": scored["pass"], "failing": scored["failing"], "metrics": scored["metrics"],
            "total_cost_usd": rec.get("total_cost_usd"), "num_turns": rec.get("num_turns"),
            "wall_clock_s": rec.get("wall_clock_s"), "result_subtype": rec.get("result_subtype"),
            "timed_out": rec.get("timed_out"), "agent_model": rec.get("agent_model"),
            "cut_duration_s": rec.get("cut_duration_s"),
            "skill_sha256": rec.get("skill_sha256"),
            "task_prompt_sha256": rec.get("task_prompt_sha256"),
            "ground_truth_refs": (rec.get("skill_paths") or {}).get("ground_truth_refs"),
            "real_skill_refs": (rec.get("skill_paths") or {}).get("real_skill_refs"),
            "stage_seconds": {k: v["total_seconds"] for k, v in (rec.get("stage_timings") or {}).items()}}


def aggregate(runs, thresholds):
    scored = [r["metrics"] for r in runs if r["metrics"]]
    per_metric = {}
    for m in METRICS:
        vals = [as_number(s[m]) for s in scored if as_number(s[m]) is not None]
        per_metric[m] = {"mean": mean(vals), "min": min(vals) if vals else None,
                         "max": max(vals) if vals else None, "n": len(vals),
                         "gated": thresholds.get(m, {}).get("op") not in (None, "info")}
    costs = [r["total_cost_usd"] for r in runs if r["total_cost_usd"] is not None]
    walls = [r["wall_clock_s"] for r in runs if r["wall_clock_s"] is not None]
    turns = [r["num_turns"] for r in runs if r["num_turns"] is not None]
    return {"runs": len(runs), "passed": sum(r["pass"] for r in runs),
            "pass_rate": round(sum(r["pass"] for r in runs) / len(runs), 4),
            "all_pass": all(r["pass"] for r in runs),
            "metrics": per_metric,
            "cost_usd": {"mean": mean(costs), "total": round(sum(costs), 4) if costs else None},
            "wall_clock_s": {"mean": mean(walls), "p50": percentile(walls, 50),
                             "p95": percentile(walls, 95)},
            "num_turns": {"mean": mean(turns), "max": max(turns) if turns else None},
            "runs_detail": runs}


def build(paths, thresholds):
    by_fixture = {}
    for path in paths:
        rec = json.loads(path.read_text())
        by_fixture.setdefault(rec["fixture"], []).append(run_row(path, rec, score_record(rec, thresholds)))
    fixtures = {name: aggregate(runs, thresholds) for name, runs in sorted(by_fixture.items())}
    every = [r for f in fixtures.values() for r in f["runs_detail"]]
    costs = [r["total_cost_usd"] for r in every if r["total_cost_usd"] is not None]
    walls = [r["wall_clock_s"] for r in every if r["wall_clock_s"] is not None]
    return {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "thresholds": str((G.ROOT / "evals" / "thresholds.yaml").relative_to(G.ROOT)),
        "summary": {
            "fixtures": len(fixtures), "runs": len(every),
            "runs_passed": sum(r["pass"] for r in every),
            "fixtures_all_pass": sum(f["all_pass"] for f in fixtures.values()),
            "cost_usd": {"total": round(sum(costs), 4) if costs else None,
                         "mean_per_run": mean(costs),
                         "mean_per_fixture": mean([f["cost_usd"]["mean"] for f in fixtures.values()
                                                   if f["cost_usd"]["mean"] is not None])},
            "wall_clock_s": {"p50": percentile(walls, 50), "p95": percentile(walls, 95),
                             "mean": mean(walls)},
        },
        "fixtures": fixtures,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--recordings", type=Path, default=RECORDINGS)
    ap.add_argument("--out", type=Path, default=None,
                    help=f"default {REPORT.name}, or {REPLAY_REPORT.name} with --replay")
    ap.add_argument("--replay", action="store_true",
                    help="CI mode: score the committed recordings only (this module never calls the "
                         "agent) and leave the committed agent_latest.json untouched")
    args = ap.parse_args(argv)
    args.out = args.out or (REPLAY_REPORT if args.replay else REPORT)
    paths = recordings(args.recordings)
    if not paths:
        print(f"no recordings under {args.recordings}", file=sys.stderr)
        return 1
    report = build(paths, load_thresholds())
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2))
    s = report["summary"]
    print(f"{s['runs']} run(s), {s['runs_passed']} passed · cost total ${s['cost_usd']['total']} · "
          f"wall p50 {s['wall_clock_s']['p50']}s p95 {s['wall_clock_s']['p95']}s")
    for name, f in report["fixtures"].items():
        fails = sorted({m for r in f["runs_detail"] for m in r["failing"]})
        print(f"  {name}: {f['passed']}/{f['runs']} pass · mean ${f['cost_usd']['mean']} · "
              f"failing {fails or 'none'}")
    print(f"-> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
