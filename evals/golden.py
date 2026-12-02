"""Read the I1 fixtures and turn their golden timings into what the scripts consume."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = ROOT / "evals" / "fixtures"
ORACLE_DIR = ROOT / "evals" / "oracle"
SCRIPTS = ROOT / "scripts"

# rules/cutting.md:36-38 — the gap verdict table, restated here so the eval
# does not grade silences.py against its own constants.
CUTTING_CLEAN_S = 0.40
CUTTING_USABLE_S = 0.15

PUNCT = ",.?!;:"


def names():
    return sorted(p.parent.name for p in FIXTURE_DIR.glob("F*/golden.json"))


def load(name):
    return json.loads((FIXTURE_DIR / name / "golden.json").read_text())


def media(name, file):
    return FIXTURE_DIR / name / file


def cutting_label(duration):
    if duration >= CUTTING_CLEAN_S:
        return "clean"
    if duration >= CUTTING_USABLE_S:
        return "usable"
    return "unsafe"


def golden_words(golden, source):
    """Mock word-level ASR from golden phrase timings.

    Words share their phrase's span evenly with no gaps between them; trailing
    punctuation becomes its own zero-length token, as whisper.cpp -ml 1 emits it.
    """
    words = []
    for row in golden["script"]:
        if row["source"] != source or not row["text"]:
            continue
        tokens = []
        for raw in row["text"].split():
            m = re.match(rf"^(.*?)([{re.escape(PUNCT)}]*)$", raw)
            tokens.append((m.group(1), m.group(2)))
        step = (row["end"] - row["start"]) / len(tokens)
        for i, (word, punct) in enumerate(tokens):
            start = round(row["start"] + i * step, 3)
            end = round(row["start"] + (i + 1) * step, 3)
            words.append({"start": start, "end": end, "text": word})
            for p in punct:
                words.append({"start": end, "end": end, "text": p})
    return words


def oracle_edl(name):
    """The committed oracle EDL with source paths made absolute."""
    edl = json.loads((ORACLE_DIR / f"{name}.edl.json").read_text())
    edl["sources"] = {k: str(media(name, v)) for k, v in edl["sources"].items()}
    return edl
