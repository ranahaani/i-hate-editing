"""Run scripts/render.py and scripts/pack.py as a user would: a subprocess on a studio dir."""

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from evals import golden as G


@dataclass
class Render:
    studio: Path
    out: Path
    edl: dict
    timeline: dict
    proc: subprocess.CompletedProcess


def user_env():
    """The environment a user's shell would give the script (bytecode caching on)."""
    env = dict(os.environ)
    env.pop("PYTHONDONTWRITEBYTECODE", None)
    return env


def render(edl, studio, scripts=G.SCRIPTS, extra=(), cwd=None):
    studio = Path(studio)
    studio.mkdir(parents=True, exist_ok=True)
    edl_path = studio / "edl.json"
    edl_path.write_text(json.dumps(edl, indent=2))
    out = studio / "cut.mp4"
    proc = subprocess.run(
        [sys.executable, str(Path(scripts) / "render.py"), "--studio", str(studio),
         "--edl", str(edl_path), "-o", str(out), *extra],
        capture_output=True, text=True, cwd=cwd or studio, env=user_env())
    tl_path = studio / "timeline.json"
    timeline = json.loads(tl_path.read_text()) if tl_path.is_file() else {}
    return Render(studio, out, edl, timeline, proc)


def write_transcripts(name, studio):
    """Cache golden word timings where pack.py looks for transcripts (mock ASR)."""
    gold = G.load(name)
    tdir = Path(studio) / "transcripts"
    tdir.mkdir(parents=True, exist_ok=True)
    for src in gold["sources"]:
        doc = {"source": str(G.media(name, src["file"])), "language": "en",
               "granularity": "word", "words": G.golden_words(gold, src["file"])}
        (tdir / f"{Path(src['file']).stem}.verbatim.json").write_text(json.dumps(doc))
    return tdir


def pack(studio, scripts=G.SCRIPTS, cwd=None):
    return subprocess.run([sys.executable, str(Path(scripts) / "pack.py"), "--studio", str(studio)],
                          capture_output=True, text=True, cwd=cwd or studio, env=user_env())
