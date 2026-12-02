"""Integrity of the committed eval fixtures against their golden.json.

Runs ffmpeg silencedetect and ffprobe on the committed media, so the golden
times are checked against the waveform, not against the generator's own claims.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from evals.fixtures.specs import FIXTURES  # noqa: E402
from silences import detect  # noqa: E402

FIXTURE_DIR = ROOT / "evals" / "fixtures"
TOLERANCE_S = 0.05
MAX_MEDIA_BYTES = 5 * 1024 * 1024
ROLES = {"keep", "false_start", "retake_discard", "filler", "dead_air", "trap"}
GOLDEN_KEYS = {"fixture", "sources", "script", "gaps", "must_keep", "must_remove",
               "forbidden_fragments", "forbidden_cut_ranges", "expected_cut_text",
               "duration_bounds", "notes"}
NAMES = [f.name for f in FIXTURES]

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                                  reason="ffmpeg/ffprobe not installed")


def golden(name):
    return json.loads((FIXTURE_DIR / name / "golden.json").read_text())


def words(text):
    return " ".join(re.findall(r"[a-z0-9']+", text.lower()))


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:stream_side_data=rotation:format=duration",
         "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def test_every_fixture_exists():
    assert NAMES == sorted(NAMES)
    for name in NAMES:
        g = golden(name)
        assert g["fixture"] == name
        assert GOLDEN_KEYS <= g.keys()
        assert g["sources"]
        for src in g["sources"]:
            assert (FIXTURE_DIR / name / src["file"]).is_file()


def test_media_is_small():
    total = sum(p.stat().st_size for p in FIXTURE_DIR.glob("*/*.mp4"))
    assert 0 < total < MAX_MEDIA_BYTES


@pytest.mark.parametrize("name", NAMES)
def test_ids_unique_and_references_resolve(name):
    g = golden(name)
    ids = [row["id"] for row in g["script"]]
    assert len(ids) == len(set(ids))
    assert {row["role"] for row in g["script"]} <= ROLES
    files = {s["file"] for s in g["sources"]}
    assert {row["source"] for row in g["script"]} <= files
    assert set(g["must_keep"]) | set(g["must_remove"]) <= set(ids)
    assert not set(g["must_keep"]) & set(g["must_remove"])
    for row in g["script"]:
        if row["role"] in {"false_start", "retake_discard", "filler", "dead_air"}:
            assert row["id"] in g["must_remove"], row
        if row["role"] == "keep":
            assert row["id"] in g["must_keep"], row


@pytest.mark.parametrize("name", NAMES)
def test_script_and_gaps_tile_each_source(name):
    g = golden(name)
    for src in g["sources"]:
        spans = sorted(
            [(r["start"], r["end"]) for r in g["script"] if r["source"] == src["file"] and r["text"]]
            + [(gap["start"], gap["end"]) for gap in g["gaps"] if gap["source"] == src["file"]])
        assert spans[0][0] == 0.0
        assert spans[-1][1] == pytest.approx(src["duration"], abs=TOLERANCE_S)
        for (_, end), (start, _) in zip(spans, spans[1:]):
            assert start == pytest.approx(end, abs=0.002)
        for gap in g["gaps"]:
            assert gap["duration"] == pytest.approx(gap["end"] - gap["start"], abs=0.002)


@pytest.mark.parametrize("name", NAMES)
def test_expected_text_matches_kept_phrases(name):
    g = golden(name)
    by_id = {r["id"]: r for r in g["script"]}
    kept = " ".join(by_id[i]["text"] for i in g["must_keep"] if by_id[i]["text"])
    expected = " ".join(g["expected_cut_text"])
    assert words(kept) == words(expected)
    for fragment in g["forbidden_fragments"]:
        assert f" {words(fragment)} " not in f" {words(expected)} "


@pytest.mark.parametrize("name", NAMES)
def test_bounds_and_ranges_are_sane(name):
    g = golden(name)
    lo, hi = g["duration_bounds"]
    total = sum(s["duration"] for s in g["sources"])
    assert 0 < lo < hi <= total
    ideal = sum(b["end"] - b["start"] for b in g["ideal_cut"])
    assert lo <= ideal <= hi
    durations = {s["file"]: s["duration"] for s in g["sources"]}
    for rng in g["forbidden_cut_ranges"]:
        assert 0 <= rng["start"] < rng["end"] <= durations[rng["source"]]
        assert rng["why"]
        assert any(b["source"] == rng["source"] and b["start"] <= rng["start"]
                   and rng["end"] <= b["end"] for b in g["ideal_cut"])


@needs_ffmpeg
@pytest.mark.parametrize("name", NAMES)
def test_gaps_match_silencedetect(name):
    g = golden(name)
    params = g["generator"]["silencedetect"]
    for src in g["sources"]:
        found = detect(FIXTURE_DIR / name / src["file"], params["noise"], params["min_duration"])
        planned = [gap for gap in g["gaps"] if gap["source"] == src["file"]]
        assert len(found) == len(planned), (found, planned)
        for f, p in zip(found, planned):
            assert f["start"] == pytest.approx(p["start"], abs=TOLERANCE_S)
            assert f["end"] == pytest.approx(p["end"], abs=TOLERANCE_S)


@needs_ffmpeg
@pytest.mark.parametrize("name", NAMES)
def test_durations_and_display_size(name):
    g = golden(name)
    for src in g["sources"]:
        info = probe(FIXTURE_DIR / name / src["file"])
        stream = info["streams"][0]
        assert float(info["format"]["duration"]) == pytest.approx(src["duration"], abs=TOLERANCE_S)
        rotation = next((int(sd["rotation"]) for sd in stream.get("side_data_list", [])
                         if "rotation" in sd), 0)
        assert (stream["width"], stream["height"], rotation) == (
            src["stream_width"], src["stream_height"], src["rotation"])
        assert (src["display_width"], src["display_height"]) == (1080, 1920)


@needs_ffmpeg
def test_rotated_fixture_is_landscape_stream_with_rotation():
    src = golden("F09_rotated_phone_footage")["sources"][0]
    assert (src["stream_width"], src["stream_height"]) == (1920, 1080)
    assert abs(src["rotation"]) == 90
