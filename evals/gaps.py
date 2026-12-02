"""Score silences.detect() against the golden gaps of every fixture."""

import sys
from dataclasses import dataclass, field

from evals import golden as G

sys.path.insert(0, str(G.SCRIPTS))
from silences import detect  # noqa: E402

MATCH_TOLERANCE_S = 0.10     # both edges within this => same gap
SWEEP_NOISE = ("-26dB", "-32dB", "-38dB")
DEFAULT_NOISE, DEFAULT_MIN = "-32dB", 0.30


@dataclass
class GapScore:
    noise: str
    min_dur: float
    detected: int = 0
    eligible: int = 0          # golden gaps at least min_dur long
    all_golden: int = 0
    matched: int = 0
    matched_any: int = 0       # matches against every golden gap, eligible or not
    edge_errors_s: list = field(default_factory=list)
    pairs: list = field(default_factory=list)   # (fixture, file, golden gap, detected gap)

    @property
    def precision(self):
        return self.matched_any / self.detected if self.detected else 1.0

    @property
    def recall(self):
        return self.matched / self.eligible if self.eligible else 1.0

    @property
    def recall_all(self):
        return self.matched_any / self.all_golden if self.all_golden else 1.0

    @property
    def mae_ms(self):
        errs = self.edge_errors_s
        return 1000 * sum(errs) / len(errs) if errs else 0.0

    def as_dict(self):
        return {"noise": self.noise, "min_dur": self.min_dur, "detected": self.detected,
                "eligible_golden": self.eligible, "all_golden": self.all_golden,
                "matched": self.matched_any, "precision": round(self.precision, 4),
                "recall": round(self.recall, 4), "recall_all_gaps": round(self.recall_all, 4),
                "boundary_mae_ms": round(self.mae_ms, 2)}


def match(gold, found):
    """Greedy one-to-one match on both edges within MATCH_TOLERANCE_S."""
    used, pairs = set(), []
    for g in gold:
        for j, f in enumerate(found):
            if j in used:
                continue
            if (abs(f["start"] - g["start"]) <= MATCH_TOLERANCE_S
                    and abs(f["end"] - g["end"]) <= MATCH_TOLERANCE_S):
                used.add(j)
                pairs.append((g, f))
                break
    return pairs


def score(noise=DEFAULT_NOISE, min_dur=DEFAULT_MIN):
    s = GapScore(noise, min_dur)
    for name in G.names():
        gold_doc = G.load(name)
        for src in gold_doc["sources"]:
            gold = [g for g in gold_doc["gaps"] if g["source"] == src["file"]]
            found = detect(G.media(name, src["file"]), noise, min_dur)
            pairs = match(gold, found)
            s.detected += len(found)
            s.all_golden += len(gold)
            s.eligible += sum(1 for g in gold if g["duration"] >= min_dur)
            s.matched_any += len(pairs)
            for g, f in pairs:
                if g["duration"] >= min_dur:
                    s.matched += 1
                s.edge_errors_s += [abs(f["start"] - g["start"]), abs(f["end"] - g["end"])]
                s.pairs.append((name, src["file"], g, f))
    return s
