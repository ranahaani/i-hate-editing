"""Aggregate cost and latency of the agent recordings into evals/reports/cost_latency.json.

    python -m evals.report_cost            # writes cost_latency.json and cost_latency.md
    python -m evals.report_cost --readme   # also regenerates the README results block

Reads evals/recordings/<fixture>/<run>.json (never calls the agent). Per fixture
and overall: wall-clock p50/p95, stage seconds (transcribe, render, verify),
agent cost per run, turns and tokens. Cost per full eval = the sum over fixtures
of the mean cost per run, i.e. one repeat of every fixture. Judge cost comes from
evals/judge_cache/*.json entries carrying "cost_usd"; captions are excluded by
evals/task_prompt.md, so no recording carries a captions cost. Both report
present=false when absent; nothing is estimated.

The README block between the markers below is rendered only from the committed
JSON reports; tests/evals/test_report_cost.py fails when it is out of date.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timezone

from evals import golden as G
from evals.score_run import RECORDINGS, REPORT as AGENT_REPORT, mean, percentile, recordings

REPORTS = G.ROOT / "evals" / "reports"
REPORT = REPORTS / "cost_latency.json"
MARKDOWN = REPORTS / "cost_latency.md"
DETERMINISTIC = REPORTS / "deterministic.json"
JUDGE_CACHE = G.ROOT / "evals" / "judge_cache"
README = G.ROOT / "README.md"
BEGIN, END = "<!-- evals:results:begin -->", "<!-- evals:results:end -->"

STAGES = ("transcribe", "render", "verify")
TOKENS = {"input": "input_tokens", "cache_write": "cache_creation_input_tokens",
          "cache_read": "cache_read_input_tokens", "output": "output_tokens"}
CAPTIONS_NOTE = "not recorded: evals/task_prompt.md tells the agent not to run captions"


def run_row(rec):
    usage = rec.get("usage") or {}
    stages = rec.get("stage_timings") or {}
    return {"fixture": rec["fixture"], "run": rec["run"], "started_utc": rec.get("started_utc"),
            "cost_usd": rec.get("total_cost_usd"), "num_turns": rec.get("num_turns"),
            "wall_clock_s": rec.get("wall_clock_s"),
            "tokens": {k: usage.get(v) for k, v in TOKENS.items()}
            | {"thinking": (usage.get("output_tokens_details") or {}).get("thinking_tokens")},
            "stage_s": {s: (stages.get(s) or {}).get("total_seconds") for s in STAGES},
            "agent_model": rec.get("agent_model"), "whisper_model": rec.get("whisper_model"),
            "cli_version": rec.get("cli_version")}


def _values(rows, get):
    return [v for v in (get(r) for r in rows) if v is not None]


def _dist(values):
    return {"n": len(values), "mean": mean(values),
            "p50": percentile(values, 50), "p95": percentile(values, 95)}


def summarize(rows):
    costs = _values(rows, lambda r: r["cost_usd"])
    turns = _values(rows, lambda r: r["num_turns"])
    return {"runs": len(rows),
            "wall_clock_s": _dist(_values(rows, lambda r: r["wall_clock_s"])),
            "stage_s": {s: _dist(_values(rows, lambda r, s=s: r["stage_s"][s])) for s in STAGES},
            "cost_usd": {"mean_per_run": mean(costs),
                         "total": round(sum(costs), 4) if costs else None},
            "num_turns": {"mean": mean(turns), "max": max(turns) if turns else None},
            "tokens_mean_per_run": {k: mean(_values(rows, lambda r, k=k: r["tokens"][k]))
                                    for k in (*TOKENS, "thinking")}}


def judge_costs(entries):
    priced = [e for e in entries if e.get("cost_usd") is not None]
    if not priced:
        return {"present": False, "entries": len(entries), "total_usd": None, "models": [],
                "note": f"no judge cost recorded in {JUDGE_CACHE.relative_to(G.ROOT)}"}
    return {"present": True, "entries": len(priced),
            "total_usd": round(sum(e["cost_usd"] for e in priced), 4),
            "models": sorted({e["model"] for e in priced if e.get("model")})}


def _flat(values):
    out = set()
    for v in values:
        out.update(v if isinstance(v, list) else [v])
    return sorted(x for x in out if x)


def build(records, judge_entries):
    rows = [run_row(r) for r in records]
    by_fixture = {}
    for row in rows:
        by_fixture.setdefault(row["fixture"], []).append(row)
    fixtures = {name: summarize(rs) for name, rs in sorted(by_fixture.items())}
    fixture_means = [f["cost_usd"]["mean_per_run"] for f in fixtures.values()]
    dates = sorted(_values(rows, lambda r: r["started_utc"]))
    repeats = [f["runs"] for f in fixtures.values()]
    return {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": str(RECORDINGS.relative_to(G.ROOT)),
        "meta": {"run_dates_utc": [dates[0], dates[-1]] if dates else None,
                 "agent_models": _flat(r["agent_model"] for r in rows),
                 "whisper_models": _flat(r["whisper_model"] for r in rows),
                 "cli_versions": _flat(r["cli_version"] for r in rows),
                 "repeats_per_fixture": {"min": min(repeats), "max": max(repeats)} if repeats else None},
        "overall": summarize(rows)
        | {"cost_usd_per_full_eval": round(sum(fixture_means), 4)
           if fixture_means and None not in fixture_means else None},
        "judge": judge_costs(judge_entries),
        "captions": {"present": False, "total_usd": None, "note": CAPTIONS_NOTE},
        "fixtures": fixtures,
        "runs": rows,
    }


def _n(v, digits=1):
    return "n/a" if v is None else f"{v:,.{digits}f}" if isinstance(v, float) else f"{v:,}"


def _usd(v):
    return "n/a" if v is None else f"${v:.4f}"


def cost_table(report):
    head = ("| fixture | runs | wall p50 (s) | wall p95 (s) | transcribe p50 (s) | render p50 (s) "
            "| verify p50 (s) | cost / run | turns (mean) | output tokens (mean) | cache read (mean) |")
    lines = [head, "|---|" + "---:|" * 10]
    named = list(report["fixtures"].items()) + [("**overall**", report["overall"])]
    for name, f in named:
        st = f["stage_s"]
        lines.append(f"| {name} | {f['runs']} | {_n(f['wall_clock_s']['p50'])} | "
                     f"{_n(f['wall_clock_s']['p95'])} | {_n(st['transcribe']['p50'])} | "
                     f"{_n(st['render']['p50'])} | {_n(st['verify']['p50'])} | "
                     f"{_usd(f['cost_usd']['mean_per_run'])} | {_n(f['num_turns']['mean'])} | "
                     f"{_n(f['tokens_mean_per_run']['output'], 0)} | "
                     f"{_n(f['tokens_mean_per_run']['cache_read'], 0)} |")
    o, j, c = report["overall"], report["judge"], report["captions"]
    lines += ["", f"- Agent cost per full eval (one run of each of {len(report['fixtures'])} fixtures): "
                  f"**{_usd(o['cost_usd_per_full_eval'])}**; all recorded runs: {_usd(o['cost_usd']['total'])}",
              f"- Judge cost: {_usd(j['total_usd']) if j['present'] else 'none (' + j['note'] + ')'}",
              f"- Captions cost: {_usd(c['total_usd']) if c['present'] else 'none (' + c['note'] + ')'}",
              "- Percentiles are nearest-rank; with one run per fixture, p50 = p95 = that run.",
              "- Stage seconds are the agent's Bash calls for that stage; transcribe and pack often ran "
              "in one call, so transcribe includes pack there."]
    return "\n".join(lines)


def agent_table(agent):
    lines = ["| fixture | runs passed | failing metrics |", "|---|---:|---|"]
    for name, f in agent["fixtures"].items():
        fails = sorted({m for r in f["runs_detail"] for m in r["failing"]})
        lines.append(f"| {name} | {f['passed']}/{f['runs']} | {', '.join(fails) or 'none'} |")
    s = agent["summary"]
    lines.append(f"| **total** | {s['runs_passed']}/{s['runs']} | |")
    return "\n".join(lines)


def deterministic_line(det):
    s = det["summary"]
    return (f"{s['rule_checks']} rule checks over {s['rules']} rules: {s['pass']} pass, {s['fail']} fail, "
            f"{s['known_defect_xfail']} known skill defects (strict xfail, `evals/FINDINGS.md`), "
            f"{s['skip']} skip.")


def limitations(report):
    n = len(report["fixtures"])
    reps = report["meta"]["repeats_per_fixture"]
    return [
        "Synthetic speech on black video: fixtures are macOS `say` TTS over a black 1080x1920 track, "
        "not real talking-head footage.",
        f"Small N: {n} fixtures, {_span(reps['min'], reps['max'])} recorded run(s) each. One run says nothing "
        "about run-to-run variance; a pass rate from it is not a reliability estimate.",
        "English only: every fixture, the task prompt and whisper run in English.",
        "Text-only judge: no LLM judge has run and evals/judge_cache is empty. A judge given only "
        "transcripts and EDLs would not see the picture.",
        "No visual quality: framing, grade, captions, motion and scenes are not measured.",
        "Replay limit: CI re-scores the committed recordings; it never calls the agent, so a green gate "
        "does not show a new run would pass.",
    ]


def _span(lo, hi):
    return f"{lo}" if lo == hi else f"{lo}-{hi}"


def _date(stamp):
    return datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%d %H:%M")


def readme_block(report, agent, det):
    m = report["meta"]
    reps = m["repeats_per_fixture"]
    lines = [BEGIN,
             "<!-- generated by `python -m evals.report_cost --readme` from evals/reports/*.json; "
             "do not edit by hand -->", "",
             f"Agent runs dated {_date(m['run_dates_utc'][0])} to {_date(m['run_dates_utc'][1])} UTC. "
             f"Agent model: {', '.join(m['agent_models'])} (CLI {', '.join(m['cli_versions'])}). "
             f"Whisper model: {', '.join(m['whisper_models'])}. "
             f"Judge model: {', '.join(report['judge']['models']) or 'none (no judge run)'}. "
             f"Repeats per fixture: {_span(reps['min'], reps['max'])}.",
             "", f"**Deterministic** (`evals/reports/deterministic.json`): {deterministic_line(det)}",
             "", "**Agent cut** (`evals/reports/agent_latest.json`, gated by `evals/thresholds.yaml`):",
             "", agent_table(agent),
             "", "**Cost and latency** (`evals/reports/cost_latency.json`):", "", cost_table(report),
             "", "**Limitations**", ""]
    lines += [f"- {item}" for item in limitations(report)]
    lines += ["", END]
    return "\n".join(lines)


def replace_block(text, block):
    pattern = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.S)
    if not pattern.search(text):
        raise ValueError(f"README has no {BEGIN} ... {END} block")
    return pattern.sub(lambda _: block, text, count=1)


def _load(path):
    return json.loads(path.read_text())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--readme", action="store_true", help="regenerate the README results block")
    args = ap.parse_args(argv)
    paths = recordings(RECORDINGS)
    if not paths:
        print(f"no recordings under {RECORDINGS}", file=sys.stderr)
        return 1
    judge = [_load(p) for p in sorted(JUDGE_CACHE.glob("*.json"))]
    report = build([_load(p) for p in paths], judge)
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    MARKDOWN.write_text("# Agent cost and latency\n\n" + cost_table(report) + "\n")
    o = report["overall"]
    print(f"{o['runs']} run(s) · wall p50 {o['wall_clock_s']['p50']}s p95 {o['wall_clock_s']['p95']}s · "
          f"cost/full eval {_usd(o['cost_usd_per_full_eval'])} · total {_usd(o['cost_usd']['total'])}")
    print(f"-> {REPORT.relative_to(G.ROOT)}, {MARKDOWN.relative_to(G.ROOT)}")
    if args.readme:
        README.write_text(replace_block(README.read_text(),
                                        readme_block(report, _load(AGENT_REPORT), _load(DETERMINISTIC))))
        print(f"-> {README.relative_to(G.ROOT)} (results block)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
