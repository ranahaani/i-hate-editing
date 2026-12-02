"""Score an agent-authored edl.json against a fixture's ground truth.

    score(edl, fixture_dir) -> {metric: value}
    python -m evals.score_edl                      # oracle vs seeded-bad matrix
    python -m evals.score_edl path/to/edl.json F04_fillers_and_dead_air

Pure Python, no network, no ASR. Truth comes from three committed files per
fixture: golden.json (phrases, roles, silences, bounds), and words.json (frozen
whisper words, generated once by scripts/transcribe.py; see its "model").

Geometry is what render.py would cut: every range is padded by the EDL's
pad.in / pad.out clamped to render.PAD_MIN..PAD_MAX, then clamped to the
source. Speed is ignored; duration_bounds are in source seconds.
"""

import json
import re
import sys
from pathlib import Path

from evals import golden as G

sys.path.insert(0, str(G.SCRIPTS))
from render import PAD_MAX, PAD_MIN  # noqa: E402
from verify import repeated_runs  # noqa: E402

THRESHOLDS = G.ROOT / "evals" / "thresholds.yaml"
ORACLE_BAD_DIR = G.ROOT / "evals" / "oracle_bad"

EPS = 1e-6
DEFAULT_PAD = {"in": 0.05, "out": 0.08}     # render.py main() defaults
PAUSE_KEEP_FRACTION = 0.8                   # README duration bounds: named pauses may shrink to 0.8x
DEAD_AIR_ALLOWED_S = 1.0                    # README F04: at most 1.0 s of dead air may remain
SEAM_WINDOW_S = 3.0                         # verify.py --window default

METRICS = ("take_choice_correct", "must_keep_recall", "must_remove_recall",
           "forbidden_fragments_remaining", "edges_on_clean_silence_rate",
           "edges_inside_word_count", "negation_or_forbidden_range_violations",
           "seam_repeat_count", "pad_in_window", "overlap_or_out_of_range_count",
           "duration_ratio", "in_bounds", "orphan_risk", "edges_inside_asr_word_raw")


# ---------------------------------------------------------------- geometry

def _overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def _covered(start, end, spans):
    """Seconds of [start, end] covered by the union of spans (same source)."""
    merged = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return sum(_overlap(start, end, s, e) for s, e in merged)


def _pads(edl):
    pad = {**DEFAULT_PAD, **(edl.get("pad") or {})}
    return float(pad["in"]), float(pad["out"])


def _cut(edl, gold):
    """[(source_file, raw_start, raw_end, cut_start, cut_end)] in EDL order; None source if unknown."""
    durations = {s["file"]: s["duration"] for s in gold["sources"]}
    pin, pout = (max(PAD_MIN, min(PAD_MAX, p)) for p in _pads(edl))
    out = []
    for r in edl.get("ranges") or []:
        name = Path(str((edl.get("sources") or {}).get(r["source"], r["source"]))).name
        src = name if name in durations else None
        start, end = float(r["start"]), float(r["end"])
        dur = durations.get(src, end)
        out.append((src, start, end, max(0.0, start - pin), min(dur, end + pout)))
    return out


def _edges(cut):
    return [(src, e) for src, _, _, cs, ce in cut if src for e in (cs, ce)]


def _spans(cut, src):
    return [(cs, ce) for s, _, _, cs, ce in cut if s == src]


# ---------------------------------------------------------------- text

def _norm(text):
    return [w for w in (re.sub(r"[^\w']+", "", t.lower()) for t in text.split()) if w]


def _kept_words(cut, gold):
    """Golden words (mocked from phrase timings) on the output timeline, in cut order."""
    words, offset = [], 0.0
    for src, _, _, cs, ce in cut:
        if src:
            for w in G.golden_words(gold, src):
                mid = (w["start"] + w["end"]) / 2
                if cs <= mid <= ce and _norm(w["text"]):
                    words.append((offset + mid - cs, w["text"]))
        offset += max(0.0, ce - cs)
    return words


def _seams(cut):
    t, seams = 0.0, []
    for _, _, _, cs, ce in cut[:-1]:
        t += max(0.0, ce - cs)
        seams.append(t)
    return seams


def _fragment_count(tokens, fragment):
    frag = _norm(fragment)
    n = len(frag)
    return sum(1 for i in range(len(tokens) - n + 1) if tokens[i:i + n] == frag)


# ---------------------------------------------------------------- metrics

def _phrase_state(row, cut):
    dur = row["end"] - row["start"]
    got = _covered(row["start"], row["end"], _spans(cut, row["source"]))
    if row["text"]:
        kept = got >= dur - EPS
    else:
        kept = got >= PAUSE_KEEP_FRACTION * dur - EPS
    allowed = DEAD_AIR_ALLOWED_S if row["role"] == "dead_air" else 0.0
    return kept, got <= allowed + EPS


def _order(cut, gold, ids):
    """Ids from `ids` in the order the cut plays them (first appearance)."""
    rows = {r["id"]: r for r in gold["script"] if r["id"] in ids}
    seen = []
    for src, _, _, cs, ce in cut:
        here = sorted((r for r in rows.values() if r["source"] == src
                       and _overlap(r["start"], r["end"], cs, ce) > EPS),
                      key=lambda r: r["start"])
        seen += [r["id"] for r in here if r["id"] not in seen]
    return seen


def _in_gap(gold, src, t, min_dur=0.0):
    return any(g["source"] == src and g["start"] - EPS <= t <= g["end"] + EPS
               and round(g["duration"], 3) >= min_dur for g in gold["gaps"])


def _inside_word(words, t):
    return any(w["start"] + EPS < t < w["end"] - EPS for w in words
               if re.search(r"\w", w["text"]))


def _overlaps_or_out_of_range(edl, cut, gold):
    durations = {s["file"]: s["duration"] for s in gold["sources"]}
    bad = sum(1 for src, s, e, _, _ in cut
              if src is None or s < 0 or e <= s or e > durations[src] + EPS)
    ok = [(src, s, e) for src, s, e, _, _ in cut if src]
    bad += sum(1 for i, a in enumerate(ok) for b in ok[i + 1:]
               if a[0] == b[0] and _overlap(a[1], a[2], b[1], b[2]) > EPS)
    return bad


def score(edl, fixture_dir):
    fixture_dir = Path(fixture_dir)
    gold = json.loads((fixture_dir / "golden.json").read_text())
    asr = json.loads((fixture_dir / "words.json").read_text())["sources"]
    cut = _cut(edl, gold)
    rows = {r["id"]: r for r in gold["script"]}
    state = {i: _phrase_state(r, cut) for i, r in rows.items()}
    edges = _edges(cut)
    text_rows = [r for r in gold["script"] if r["text"]]
    timed = _kept_words(cut, gold)
    tokens = [t for _, w in timed for t in _norm(w)]

    retakes = [r["id"] for r in gold["script"] if r["role"] == "retake_discard"]
    take_choice = None
    if retakes:
        kept_ids = [i for i in gold["must_keep"] if state[i][0]]
        take_choice = (all(state[i][1] for i in retakes)
                       and kept_ids == gold["must_keep"]
                       and _order(cut, gold, set(kept_ids)) == kept_ids)

    def recall(ids, idx):
        return round(sum(state[i][idx] for i in ids) / len(ids), 4) if ids else 1.0

    fcr_violations = sum(
        1 for f in gold["forbidden_cut_ranges"]
        if not any(src == f["source"] and cs <= f["start"] + EPS and f["end"] <= ce + EPS
                   for src, _, _, cs, ce in cut))

    seam_hits = sum(len(repeated_runs([w for t, w in timed if abs(t - s) <= SEAM_WINDOW_S]))
                    for s in _seams(cut))

    pin, pout = _pads(edl)
    duration = sum(max(0.0, ce - cs) for _, _, _, cs, ce in cut)
    ideal = sum(c["end"] - c["start"] for c in gold["ideal_cut"])
    lo, hi = gold["duration_bounds"]

    orphans = sum(1 for src, _, _, cs, ce in cut if src and any(
        r["source"] == src and r["start"] + EPS < e < r["end"] - EPS
        for r in text_rows for e in (cs, ce)))

    def asr_words(src):
        return asr.get(src, {}).get("words", [])

    return {
        "take_choice_correct": take_choice,
        "must_keep_recall": recall(gold["must_keep"], 0),
        "must_remove_recall": recall(gold["must_remove"], 1),
        "forbidden_fragments_remaining": sum(_fragment_count(tokens, f)
                                             for f in gold["forbidden_fragments"]),
        "edges_on_clean_silence_rate": round(
            sum(_in_gap(gold, s, t, G.CUTTING_CLEAN_S) for s, t in edges) / len(edges), 4)
        if edges else 0.0,
        # HARD-RULES 18 governs rule 6: ASR spans drift into silence, so a
        # point inside a ground-truth silence is never inside a word.
        "edges_inside_word_count": sum(1 for s, t in edges
                                       if _inside_word(asr_words(s), t) and not _in_gap(gold, s, t)),
        "negation_or_forbidden_range_violations": fcr_violations,
        "seam_repeat_count": seam_hits,
        "pad_in_window": PAD_MIN - EPS <= pin <= PAD_MAX + EPS and PAD_MIN - EPS <= pout <= PAD_MAX + EPS,
        "overlap_or_out_of_range_count": _overlaps_or_out_of_range(edl, cut, gold),
        "duration_ratio": round(duration / ideal, 4) if ideal else 0.0,
        "in_bounds": lo - EPS <= duration <= hi + EPS,
        "orphan_risk": orphans,
        "edges_inside_asr_word_raw": sum(1 for s, t in edges if _inside_word(asr_words(s), t)),
    }


# ---------------------------------------------------------------- thresholds

def _scalar(v):
    v = v.strip()
    if v[:1] in "\"'":
        return v[1:-1]
    if v in ("true", "false"):
        return v == "true"
    if v in ("null", "~"):
        return None
    try:
        return float(v) if "." in v else int(v)
    except ValueError:
        return v


def load_thresholds(path=THRESHOLDS):
    """Reader for the two-level `metric: {key: scalar}` subset thresholds.yaml uses."""
    out, cur = {}, None
    for raw in Path(path).read_text().splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        key, _, val = raw.strip().partition(":")
        if not raw.startswith(" "):
            cur = out.setdefault(key, {})
        else:
            cur[key] = _scalar(val)
    return out


def passes(value, rule):
    op, want = rule["op"], rule.get("value")
    if op == "info":
        return True
    if value is None:
        return bool(rule.get("na_passes", False))
    return {"==": value == want, ">=": value >= want - EPS, "<=": value <= want + EPS}[op]


def failing(metrics, thresholds=None):
    thresholds = thresholds or load_thresholds()
    return sorted(m for m, rule in thresholds.items() if not passes(metrics[m], rule))


# ---------------------------------------------------------------- CLI

def oracle_path(name):
    return G.ORACLE_DIR / f"{name}.edl.json"


def bad_cases():
    return sorted(ORACLE_BAD_DIR.glob("*.edl.json"))


def _fmt(v):
    if isinstance(v, bool):
        return "T" if v else "F"
    if v is None:
        return "n/a"
    return f"{v:g}" if isinstance(v, float) else str(v)


def matrix():
    th = load_thresholds()
    cols = METRICS
    short = dict(zip(cols, ("take", "keep", "remove", "forbid", "clean", "in_word", "negation",
                            "repeat", "pad", "overlap", "dur_ratio", "in_bounds", "orphan",
                            "asr_raw")))
    rows =[(f"oracle {n[:3]}", score(json.loads(oracle_path(n).read_text()), G.FIXTURE_DIR / n))
            for n in G.names()]
    for p in bad_cases():
        edl = json.loads(p.read_text())
        rows.append((f"bad {p.name.split('.')[0]} ({edl['fixture'][:3]})",
                     score(edl, G.FIXTURE_DIR / edl["fixture"])))
    width = max(len(r[0]) for r in rows) + 1
    lines = [" " * width + " ".join(f"{short[c]:>10}" for c in cols)]
    for label, m in rows:
        cells = [(_fmt(m[c]) + ("" if passes(m[c], th[c]) else "!"))[:10] for c in cols]
        lines.append(f"{label:<{width}}" + " ".join(f"{c:>10}" for c in cells))
    legend = "  ".join(f"{short[c]}={c}" for c in cols)
    return "\n".join(lines) + "\n\n! = fails evals/thresholds.yaml\n" + legend


def main(argv):
    if len(argv) == 2:
        m = score(json.loads(Path(argv[0]).read_text()), G.FIXTURE_DIR / argv[1])
        print(json.dumps(m, indent=2))
        print("failing:", failing(m) or "none")
        return 1 if failing(m) else 0
    print(matrix())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
