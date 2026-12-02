"""Collect deterministic eval results by rule and write evals/reports/deterministic.json.

The pytest hooks in tests/evals/conftest.py feed `Collector`; this module also
prints the per-rule table from a written report:

    python -m evals.report
"""

import json
import math
import sys
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

REPORT = Path(__file__).resolve().parent / "reports" / "deterministic.json"


# A setup/call/teardown report can only raise an entry's outcome, never lower it.
SEVERITY = {"passed": 0, "skipped": 1, "xfailed": 2, "failed": 3, "error": 3}
COUNTS = ("checks", "passed", "failed", "xfailed", "skipped")


class Collector:
    def __init__(self):
        self.tests = OrderedDict()
        self.metrics = {}

    def add(self, nodeid, rule, cites, doc, outcome, longrepr=None, xfail_reason=None):
        entry = self.tests.setdefault(nodeid, {
            "nodeid": nodeid, "rule": rule, "cites": list(cites),
            "doc": doc, "outcome": "passed", "error": None, "known_defect": None})
        if SEVERITY[outcome] > SEVERITY[entry["outcome"]]:
            entry["outcome"] = outcome
            entry["known_defect"] = xfail_reason
            if longrepr:
                entry["error"] = str(longrepr).strip().splitlines()[-1][:400]

    def build(self):
        rules = OrderedDict()
        for t in self.tests.values():
            r = rules.setdefault(t["rule"], {**dict.fromkeys(COUNTS, 0), "cites": [], "tests": []})
            r["checks"] += 1
            r[t["outcome"] if t["outcome"] in ("passed", "xfailed", "skipped") else "failed"] += 1
            for c in t["cites"]:
                if c not in r["cites"]:
                    r["cites"].append(c)
            r["tests"].append({k: t[k] for k in ("nodeid", "outcome", "doc", "error", "known_defect")}
                              | {"metrics": self.metrics.get(t["nodeid"])})
        totals = {k: sum(r[k] for r in rules.values()) for k in COUNTS}
        return {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "summary": {"rule_checks": totals["checks"], "pass": totals["passed"],
                            "fail": totals["failed"], "known_defect_xfail": totals["xfailed"],
                            "skip": totals["skipped"],
                            "rules": len(rules)},
                "rules": rules}

    def write(self, path=REPORT):
        data = self.build()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(_finite(data), indent=2, default=str, allow_nan=False) + "\n")
        return data


def _finite(obj):
    """Strict JSON: non-finite floats (a digitally silent window is -inf dB) become strings."""
    if isinstance(obj, float) and not math.isfinite(obj):
        return str(obj)
    if isinstance(obj, dict):
        return {k: _finite(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_finite(v) for v in obj]
    return obj


def table(data):
    rows = [("rule", "checks", "pass", "fail", "known defect (xfail)", "skip")]
    for rule, r in data["rules"].items():
        rows.append((rule, str(r["checks"]), str(r["passed"]), str(r["failed"]),
                     str(r.get("xfailed", 0)), str(r["skipped"])))
    s = data["summary"]
    known = s.get("known_defect_xfail", 0)
    rows.append(("TOTAL", str(s["rule_checks"]), str(s["pass"]), str(s["fail"]), str(known), str(s["skip"])))
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines = []
    for i, row in enumerate(rows):
        lines.append("  ".join(c.ljust(widths[0]) if j == 0 else c.rjust(widths[j])
                               for j, c in enumerate(row)))
        if i == 0 or i == len(rows) - 2:
            lines.append("  ".join("-" * w for w in widths))
    lines.append(f"\n{s['rule_checks']} rule checks: {s['pass']} pass, {s['fail']} fail, "
                 f"{known} known defects (xfail), {s['skip']} skip")
    defects = [(t["nodeid"], t["known_defect"]) for r in data["rules"].values()
               for t in r["tests"] if t["outcome"] == "xfailed"]
    if defects:
        lines.append("\nknown defects (strict xfail; an XPASS fails the run, then remove the marker):")
        lines.extend(f"  {reason}  {nodeid}" for nodeid, reason in defects)
    return "\n".join(lines)


def main():
    if not REPORT.is_file():
        print(f"no report at {REPORT}; run: pytest tests/evals", file=sys.stderr)
        return 1
    print(table(json.loads(REPORT.read_text())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
