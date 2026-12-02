#!/usr/bin/env python3
"""Build the eval fixtures: TTS phrases and silences of known length on black video.

Audio is the clock. Every phrase is synthesised, trimmed to its audible extent
and placed by this script, so each phrase and gap boundary is known exactly
without ASR. The golden.json beside each fixture is written from that layout.

    python -m evals.fixtures.make_fixtures                 # all fixtures, say/Samantha
    python -m evals.fixtures.make_fixtures --only F04 F08
    python -m evals.fixtures.make_fixtures --engine espeak-ng --voice en-us
"""

import argparse
import array
import json
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

from evals.fixtures.specs import FIXTURES, Pause, Phrase

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[1] / "scripts"))
from silences import detect  # noqa: E402

SAMPLE_RATE = 48000
FPS = 30
SAMPLES_PER_FRAME = SAMPLE_RATE // FPS
PEAK_DBFS = -3.0
TRIM_DBFS = -30.0              # 5 dB above the silencedetect threshold below
TRIM_WINDOW_S = 0.005
FADE_S = 0.005
SILENCE_NOISE = "-35dB"
SILENCE_MIN_S = 0.10
TOLERANCE_S = 0.05
PORTRAIT = (1080, 1920)
DEFAULT_VOICES = {"say": "Samantha", "espeak-ng": "en-us"}

# Duration bound allowances, seconds (see README "Duration bounds").
PUNCHY_GAP_FLOOR = 0.25
BALANCED_GAP_CEIL = 1.0
EDGE_PAD_PER_BLOCK = 0.4
NAMED_PAUSE_FLOOR = 0.8


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def pick_engine(requested):
    if requested != "auto":
        if not shutil.which(requested):
            sys.exit(f"error: TTS engine '{requested}' not found on PATH")
        return requested
    for engine in ("say", "espeak-ng", "piper"):
        if shutil.which(engine):
            return engine
    sys.exit("error: no TTS engine found (need macOS say, espeak-ng or piper)")


def synth(engine, voice, text, out_wav, tmp):
    raw = tmp / f"raw_{out_wav.stem}.wav"
    if engine == "say":
        run(["say", "-v", voice, "--file-format=WAVE",
             f"--data-format=LEI16@{SAMPLE_RATE}", "-o", str(raw), text])
    elif engine == "espeak-ng":
        run(["espeak-ng", "-v", voice, "-w", str(raw), text])
    else:
        run(["piper", "--model", voice, "--output_file", str(raw)], input=text)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-ac", "1",
         "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(out_wav)])


def read_pcm(path):
    with wave.open(str(path), "rb") as w:
        samples = array.array("h")
        samples.frombytes(w.readframes(w.getnframes()))
    return samples


def write_pcm(path, samples):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(samples.tobytes())


def shape_phrase(samples):
    """Peak-normalise, trim to the loud extent, fade the edges.

    Trimming is per TRIM_WINDOW_S window at TRIM_DBFS, which sits a margin above
    the detector threshold: a faint consonant release right at the detector
    level is changed by AAC and would make the boundary ambiguous, so it is
    dropped rather than left straddling the threshold.
    """
    peak = max(abs(s) for s in samples)
    if peak == 0:
        raise ValueError("TTS produced a silent clip")
    gain = 32767 * 10 ** (PEAK_DBFS / 20) / peak
    scaled = [round(s * gain) for s in samples]
    threshold = 32768 * 10 ** (TRIM_DBFS / 20)
    win = int(TRIM_WINDOW_S * SAMPLE_RATE)
    loud = [i for i in range(0, len(scaled), win)
            if max(abs(s) for s in scaled[i:i + win]) >= threshold]
    trimmed = scaled[loud[0]:loud[-1] + win]
    fade = int(FADE_S * SAMPLE_RATE)
    n = len(trimmed)
    shaped = [round(s * min(1.0, i / fade, (n - 1 - i) / fade)) for i, s in enumerate(trimmed)]
    return array.array("h", shaped)


def layout_source(source, engine, voice, tmp):
    """Write one chunk wav per item; return (chunk paths, script rows, gap rows, samples)."""
    chunks, script, gaps = [], [], []
    cursor = 0
    last = len(source.items) - 1
    for idx, item in enumerate(source.items):
        chunk = tmp / f"{Path(source.file).stem}_{idx:02d}.wav"
        if isinstance(item, Phrase):
            synth(engine, voice, item.text, chunk, tmp)
            samples = shape_phrase(read_pcm(chunk))
        else:
            n = round(item.seconds * SAMPLE_RATE)
            if idx == last:            # stretch the tail so audio ends on a frame boundary
                n += -(cursor + n) % SAMPLES_PER_FRAME
            samples = array.array("h", bytes(2 * n))
        write_pcm(chunk, samples)
        start, end = cursor / SAMPLE_RATE, (cursor + len(samples)) / SAMPLE_RATE
        cursor += len(samples)
        chunks.append(chunk)
        if isinstance(item, Pause):
            gaps.append({"start": round(start, 3), "end": round(end, 3),
                         "duration": round(end - start, 3), "source": source.file})
        if isinstance(item, Phrase) or item.id:
            script.append({"id": item.id, "text": getattr(item, "text", ""),
                           "source": source.file, "start": round(start, 3),
                           "end": round(end, 3), "role": item.role})
    return chunks, script, gaps, cursor


def encode(chunks, total_samples, out, rotate, tmp):
    listing = tmp / f"{out.stem}_concat.txt"
    listing.write_text("".join(f"file '{c}'\n" for c in chunks))
    width, height = (PORTRAIT[1], PORTRAIT[0]) if rotate else PORTRAIT
    target = tmp / f"{out.stem}_unrotated.mp4" if rotate else out
    seconds = total_samples / SAMPLE_RATE
    run(["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={FPS}",
         "-f", "concat", "-safe", "0", "-i", str(listing),
         "-map", "0:v", "-map", "1:a", "-t", f"{seconds:.6f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "45", "-tune", "stillimage",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "48k", "-ac", "1",
         "-ar", str(SAMPLE_RATE), "-map_metadata", "-1", "-fflags", "+bitexact",
         "-flags", "+bitexact", "-movflags", "+faststart", str(target)])
    if rotate:
        run(["ffmpeg", "-y", "-v", "error", "-display_rotation:v:0", "90", "-i", str(target),
             "-c", "copy", "-map_metadata", "-1", "-fflags", "+bitexact",
             "-movflags", "+faststart", str(out)])


def probe(path):
    data = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                           "-show_entries", "stream=width,height:stream_side_data=rotation"
                           ":format=duration", "-of", "json", str(path)]).stdout)
    stream = data["streams"][0]
    rotation = next((int(sd["rotation"]) for sd in stream.get("side_data_list", [])
                     if "rotation" in sd), 0)
    width, height = stream["width"], stream["height"]
    display = (height, width) if abs(rotation) % 180 == 90 else (width, height)
    return {"file": path.name, "duration": round(float(data["format"]["duration"]), 3),
            "stream_width": width, "stream_height": height, "rotation": rotation,
            "display_width": display[0], "display_height": display[1]}


def check_gaps(path, planned):
    found = detect(path, SILENCE_NOISE, SILENCE_MIN_S)
    if len(found) != len(planned) or any(
            abs(f["start"] - p["start"]) > TOLERANCE_S or abs(f["end"] - p["end"]) > TOLERANCE_S
            for f, p in zip(found, planned)):
        raise SystemExit(f"error: {path} silencedetect {[(g['start'], g['end']) for g in found]} "
                         f"!= planned {[(g['start'], g['end']) for g in planned]}")


def resolve(anchor, by_id):
    return round(by_id[anchor.item][anchor.edge] + anchor.offset, 3)


def ideal_cut(fixture, script, gaps):
    """Ideal kept ranges plus [lo, hi] duration bounds for the cut."""
    by_id = {row["id"]: row for row in script}
    blocks, lo, hi = [], 0.0, 0.0
    for ids in fixture.ideal_blocks:
        rows = [by_id[i] for i in ids]
        source, start, end = rows[0]["source"], rows[0]["start"], rows[-1]["end"]
        assert all(r["source"] == source for r in rows), f"{fixture.name}: block spans sources"
        blocks.append({"source": source, "start": start, "end": end, "ids": list(ids)})
        speech = sum(r["end"] - r["start"] for r in rows if r["text"])
        named = sum(r["end"] - r["start"] for r in rows if not r["text"])
        unnamed = [g["duration"] for g in gaps if g["source"] == source
                   and start < g["start"] and g["end"] < end
                   and not any(r["start"] == g["start"] for r in rows if not r["text"])]
        lo += speech + NAMED_PAUSE_FLOOR * named + sum(min(g, PUNCHY_GAP_FLOOR) for g in unnamed)
        hi += speech + named + sum(min(g, BALANCED_GAP_CEIL) for g in unnamed) + EDGE_PAD_PER_BLOCK
    return blocks, [round(lo, 3), round(hi, 3)]


def build(fixture, engine, voice):
    out_dir = ROOT / fixture.name
    out_dir.mkdir(exist_ok=True)
    for stale in out_dir.glob("*.mp4"):
        stale.unlink()
    script, gaps, sources = [], [], []
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        for source in fixture.sources:
            chunks, rows, src_gaps, total = layout_source(source, engine, voice, tmp)
            out = out_dir / source.file
            encode(chunks, total, out, fixture.rotate, tmp)
            check_gaps(out, src_gaps)
            script += rows
            gaps += src_gaps
            sources.append(probe(out))
    by_id = {row["id"]: row for row in script}
    blocks, bounds = ideal_cut(fixture, script, gaps)
    golden = {
        "fixture": fixture.name,
        "targets": list(fixture.targets),
        "sources": sources,
        "script": script,
        "gaps": gaps,
        "must_keep": [i for ids in fixture.ideal_blocks for i in ids],
        "must_remove": list(fixture.must_remove),
        "forbidden_fragments": list(fixture.forbidden_fragments),
        "forbidden_cut_ranges": [
            {"source": fc.source, "start": resolve(fc.start, by_id),
             "end": resolve(fc.end, by_id), "why": fc.why} for fc in fixture.forbidden_cuts],
        "expected_cut_text": list(fixture.expected_cut_text),
        "ideal_cut": blocks,
        "duration_bounds": bounds,
        "planted_defects": list(fixture.planted_defects),
        "notes": fixture.notes,
        "generator": {"engine": engine, "voice": voice, "sample_rate": SAMPLE_RATE,
                      "fps": FPS, "silencedetect": {"noise": SILENCE_NOISE,
                                                    "min_duration": SILENCE_MIN_S},
                      "tolerance_s": TOLERANCE_S},
    }
    (out_dir / "golden.json").write_text(json.dumps(golden, indent=2, ensure_ascii=False) + "\n")
    return golden


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--engine", default="auto", choices=["auto", "say", "espeak-ng", "piper"])
    ap.add_argument("--voice", help="say/espeak-ng voice name, or a piper .onnx model path")
    ap.add_argument("--only", nargs="*", help="fixture prefixes, e.g. F04 F08")
    args = ap.parse_args()

    engine = pick_engine(args.engine)
    voice = args.voice or DEFAULT_VOICES.get(engine)
    if not voice:
        sys.exit(f"error: --voice is required for {engine}")
    chosen = [f for f in FIXTURES
              if not args.only or any(re.match(p, f.name) for p in args.only)]
    for fixture in chosen:
        golden = build(fixture, engine, voice)
        print(f"{fixture.name}: {len(golden['sources'])} source(s), "
              f"{sum(s['duration'] for s in golden['sources']):.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
