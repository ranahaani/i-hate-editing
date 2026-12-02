"""CI gate over the eval reports: exits non-zero unless every check passes.

    python -m evals.gate [--markdown $GITHUB_STEP_SUMMARY]
    python -m evals.gate --judge [--markdown $GITHUB_STEP_SUMMARY]

Checks, each against files already on disk (no agent or judge call):
  deterministic  evals/reports/deterministic.json (written by pytest tests/evals):
                 at least one rule check, none failed, none skipped
  agent          evals/reports/agent_replay.json (python -m evals.score_run --replay):
                 every fixture has a recording, no run failed, every gated metric of
                 every run meets evals/thresholds.yaml (re-checked here, not trusted
                 from the report), and the report covers exactly the recordings on disk
  freshness      every recording's skill_sha256 (SKILL.md, HARD-RULES.md, rules/*.md)
                 and task_prompt_sha256 match the current text
--judge re-scores cached judge results in evals/judge_cache/*.json against
thresholds.yaml; with no cache it reports SKIPPED, never a pass.
"""

import argparse
import json
import sys
from pathlib import Path

from evals import golden as G
from evals.run_agent import TASK_PROMPT, sha256_bytes, skill_sha256
from evals.score_edl import load_thresholds, passes
from evals.score_run import RECORDINGS, REPLAY_REPORT, recordings

DETERMINISTIC = G.ROOT / "evals" / "reports" / "deterministic.json"
JUDGE_CACHE = G.ROOT / "evals" / "judge_cache"


def _gated(thresholds):
    return {m: r for m, r in thresholds.items() if r.get("op") not in (None, "info")}


def _rule_text(rule):
    return f"{rule['op']} {rule.get('value')}"


def check_deterministic(report):
    if report is None:
        return ["no deterministic report: run pytest tests/evals"]
    s = report["summary"]
    out = []
    if s["rule_checks"] < 1:
        out.append("no deterministic rule checks ran")
    if s["fail"]:
        out.append(f"{s['fail']} deterministic rule check(s) failed")
    if s["skip"]:
        out.append(f"{s['skip']} deterministic rule check(s) skipped (ffmpeg missing?)")
    return out


def run_failures(fixture, run, thresholds):
    label = f"{fixture} run {run['run']}"
    if run["metrics"] is None:
        why = "run failed" if "run_failed" in run["failing"] else "no EDL"
        return [f"{label}: {why}"]
    return [f"{label}: {m}={run['metrics'][m]!r} (needs {_rule_text(rule)})"
            for m, rule in _gated(thresholds).items() if not passes(run["metrics"][m], rule)]


def check_agent(report, thresholds, fixtures, recording_paths):
    if report is None:
        return ["no agent report: run python -m evals.score_run --replay"]
    out = [f"{name}: no recording" for name in fixtures if name not in report["fixtures"]]
    reported = {r["recording"] for f in report["fixtures"].values() for r in f["runs_detail"]}
    if reported != set(recording_paths):
        out.append("agent report does not match the recordings on disk: "
                   "rerun python -m evals.score_run --replay")
    for name, f in report["fixtures"].items():
        for run in f["runs_detail"]:
            out.extend(run_failures(name, run, thresholds))
    return out


def check_freshness(report, skill_sha, prompt_sha):
    if report is None:
        return ["no agent report: run python -m evals.score_run --replay"]
    out = []
    for name, f in report["fixtures"].items():
        prefix = name.split("_", 1)[0]
        for run in f["runs_detail"]:
            redo = f"re-record with python -m evals.run_agent {prefix} ({name} run {run['run']})"
            if run.get("skill_sha256") != skill_sha:
                out.append(f"skill text changed: {redo}")
            if run.get("task_prompt_sha256") != prompt_sha:
                out.append(f"task prompt changed: {redo}")
    return out


def gate(deterministic, agent, thresholds, fixtures, recording_paths, skill_sha, prompt_sha):
    checks = {"deterministic": check_deterministic(deterministic),
              "agent": check_agent(agent, thresholds, fixtures, recording_paths),
              "freshness": check_freshness(agent, skill_sha, prompt_sha)}
    return {"pass": not any(checks.values()),
            "checks": [{"name": k, "pass": not v, "failures": v} for k, v in checks.items()]}


def judge_gate(entries, thresholds):
    """Cached judge entries: {"fixture", "metric", "score"}; thresholds by metric name."""
    if not entries:
        return {"pass": None, "checks": [{"name": "judge", "pass": None, "failures": [
            f"judge skipped: no cached judge results in {JUDGE_CACHE.relative_to(G.ROOT)}"]}]}
    bad = []
    for e in entries:
        rule = thresholds.get(e["metric"])
        if rule is None or rule.get("op") in (None, "info"):
            bad.append(f"{e['fixture']}: no gated threshold for judge metric {e['metric']}")
        elif not passes(e["score"], rule):
            bad.append(f"{e['fixture']}: {e['metric']}={e['score']!r} (needs {_rule_text(rule)})")
    return {"pass": not bad, "checks": [{"name": "judge", "pass": not bad, "failures": bad}]}


def markdown(result, agent=None):
    status = {True: "PASS", False: "FAIL", None: "SKIPPED (not a pass)"}
    lines = ["## Eval gate", "", "| check | result | failures |", "|---|---|---|"]
    for c in result["checks"]:
        fails = "<br>".join(c["failures"]).replace("|", "\\|") or "none"
        lines.append(f"| {c['name']} | {status[c['pass']]} | {fails} |")
    if agent:
        lines += ["", "| fixture | runs passed | mean cost (USD) | mean wall (s) |", "|---|---|---|---|"]
        for name, f in agent["fixtures"].items():
            lines.append(f"| {name} | {f['passed']}/{f['runs']} | {f['cost_usd']['mean']} | "
                         f"{f['wall_clock_s']['mean']} |")
    lines += ["", f"**Overall: {status[result['pass']]}**", ""]
    return "\n".join(lines)


def _load(path):
    return json.loads(path.read_text()) if path.is_file() else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--deterministic", type=Path, default=DETERMINISTIC)
    ap.add_argument("--agent", type=Path, default=REPLAY_REPORT)
    ap.add_argument("--judge", action="store_true", help="gate cached judge results only")
    ap.add_argument("--markdown", type=Path, help="append a Markdown summary to this file")
    args = ap.parse_args(argv)

    thresholds = load_thresholds()
    agent = None
    if args.judge:
        entries = [json.loads(p.read_text()) for p in sorted(JUDGE_CACHE.glob("*.json"))]
        result = judge_gate(entries, thresholds)
    else:
        agent = _load(args.agent)
        paths = [str(p.relative_to(G.ROOT)) for p in recordings(RECORDINGS)]
        result = gate(_load(args.deterministic), agent, thresholds, G.names(), paths,
                      skill_sha256(), sha256_bytes(TASK_PROMPT.read_text().strip().encode()))
    for c in result["checks"]:
        print(f"{c['name']}: {'pass' if c['pass'] else 'skipped' if c['pass'] is None else 'FAIL'}")
        for f in c["failures"]:
            print(f"  {f}")
    if args.markdown:
        with args.markdown.open("a") as fh:
            fh.write(markdown(result, agent))
    return 1 if result["pass"] is False else 0


if __name__ == "__main__":
    sys.exit(main())
