"""pack.phrases() on fixture words (golden phrase timings as mocked word-level ASR)."""

import pytest

from evals import golden as G
from pack import MAX_WORDS, PHRASE_GAP, phrases

SPLIT_RULE = "pack.py: a pause >= PHRASE_GAP starts a new phrase"
SPLIT_CITE = "scripts/pack.py:3-5,17"
GLUE_RULE = "pack.py: punctuation glued to its word"
GLUE_CITE = "SKILL.md:106-108"


def expected_lines(golden, source):
    """Golden phrases joined while the pause between them is under PHRASE_GAP (ms-rounded)."""
    rows = [r for r in golden["script"] if r["source"] == source and r["text"]]
    lines = []
    for r in rows:
        if lines and round(r["start"] - lines[-1]["end"], 3) < PHRASE_GAP:
            lines[-1] = {"start": lines[-1]["start"], "end": r["end"],
                         "text": f"{lines[-1]['text']} {r['text']}"}
        else:
            lines.append({"start": r["start"], "end": r["end"], "text": r["text"]})
    return lines


SOURCES = [(n, s["file"]) for n in G.names() for s in G.load(n)["sources"]]


@pytest.mark.rule(SPLIT_RULE, SPLIT_CITE, "rules/cutting.md:38")
@pytest.mark.parametrize("name,source", SOURCES, ids=[f"{n[:3]}-{f}" for n, f in SOURCES])
def test_phrases_split_on_gap_match_golden(name, source, metrics):
    """pack.py:4 — lines break exactly at golden pauses >= 0.50s and nowhere else (F07's 0.12s, F08's 0.45s stay inside)."""
    gold = G.load(name)
    got = phrases(G.golden_words(gold, source), "word")
    want = expected_lines(gold, source)
    metrics.update({"got": [p["text"] for p in got], "want": [p["text"] for p in want]})
    assert [(p["start"], p["end"], p["text"]) for p in got] == \
           [(round(p["start"], 3), round(p["end"], 3), p["text"]) for p in want]


@pytest.mark.rule(GLUE_RULE, GLUE_CITE, "scripts/pack.py:49-53")
@pytest.mark.parametrize("name", G.names())
def test_punctuation_glued_on_fixture_words(name, metrics):
    """SKILL.md:106 — '.' ',' '?' tokens attach to the previous word: no ' .' in any line, text equals the script."""
    gold = G.load(name)
    lines = [p["text"] for s in gold["sources"] for p in phrases(G.golden_words(gold, s["file"]), "word")]
    metrics["lines"] = lines
    assert not any(f" {c}" in line for line in lines for c in ",.?!;:")
    assert " ".join(lines) == " ".join(r["text"] for r in gold["script"] if r["text"])


@pytest.mark.rule(SPLIT_RULE, SPLIT_CITE)
def test_continuous_speech_capped_at_max_words(metrics):
    """pack.py:18 — continuous speech (F01 words with the pauses closed up) breaks every MAX_WORDS tokens."""
    words, t = [], 0.0
    for w in G.golden_words(G.load("F01_clean_single_take"), "take1.mp4"):
        span = w["end"] - w["start"]
        words.append({"start": round(t, 3), "end": round(t + span, 3), "text": w["text"]})
        t += span
    lines = phrases(words, "word")
    sizes = [len(p["text"].replace(".", " .").split()) for p in lines]
    metrics.update({"tokens": len(words), "line_tokens": sizes})
    assert all(s <= MAX_WORDS for s in sizes) and sum(sizes) == len(words)
    assert sizes[:-1] == [MAX_WORDS] * (len(sizes) - 1)


@pytest.mark.rule(SPLIT_RULE, SPLIT_CITE)
@pytest.mark.xfail(strict=True, reason="known skill defect B5: see evals/FINDINGS.md")
def test_exact_phrase_gap_splits_regardless_of_float_rounding(metrics):
    """pack.py:17 — 'a pause this long starts a new phrase': every 0.50s gap between ms timestamps in 0-3s splits."""
    unsplit = []
    for ms in range(10, 3000, 10):
        end, start = ms / 1000, (ms + 500) / 1000
        words = [{"start": end - 0.1, "end": end, "text": "Stop"},
                 {"start": start, "end": start + 0.1, "text": "Go"}]
        if len(phrases(words, "word")) != 2:
            unsplit.append((end, start, repr(start - end)))
    metrics.update({"cases": 299, "unsplit": len(unsplit), "examples": unsplit[:5]})
    assert not unsplit


@pytest.mark.rule(GLUE_RULE, GLUE_CITE, "scripts/pack.py:51")
def test_apostrophe_suffix_glued(metrics):
    """pack.py:51 — a split contraction token ("'t") attaches to its stem."""
    words = [{"start": 0.0, "end": 0.2, "text": "Don"}, {"start": 0.2, "end": 0.3, "text": "'t"},
             {"start": 0.3, "end": 0.5, "text": "upload"}, {"start": 0.5, "end": 0.5, "text": "."}]
    assert phrases(words, "word")[0]["text"] == "Don't upload."
