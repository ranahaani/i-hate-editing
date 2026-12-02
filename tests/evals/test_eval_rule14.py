"""Hard rule 14: render + pack on a temp studio leave the skill directory byte-identical."""

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

from evals import golden as G
from evals.render_run import pack, render, write_transcripts

RULE = "HARD-RULES 14: never write into the skill directory"
CITE = "HARD-RULES.md:98-99"
NAME = "F02_retake_at_file_boundary"


def tracked_skill_copy(dest):
    """A pristine copy of the skill as installed: every git-tracked file, nothing else."""
    files = subprocess.run(["git", "ls-files"], cwd=G.ROOT, capture_output=True, text=True,
                           check=True).stdout.splitlines()
    for rel in files:
        src = G.ROOT / rel
        if src.is_file():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / rel)
    return dest


def snapshot(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(root).rglob("*")) if p.is_file()}


def diff(before, after):
    return {"added": sorted(after.keys() - before.keys()),
            "removed": sorted(before.keys() - after.keys()),
            "changed": sorted(k for k in before.keys() & after.keys() if before[k] != after[k])}


@pytest.fixture(scope="module")
def run_in_copy(tmp_path_factory):
    skill = tracked_skill_copy(tmp_path_factory.mktemp("skill"))
    studio = tmp_path_factory.mktemp("footage") / "studio"
    before = snapshot(skill)
    edl = G.oracle_edl(NAME)
    r = render(edl, studio, scripts=skill / "scripts", cwd=skill)
    write_transcripts(NAME, studio)
    p = pack(studio, scripts=skill / "scripts", cwd=skill)
    return {"before": before, "after": snapshot(skill), "render": r, "pack": p, "studio": studio}


@pytest.mark.rule(RULE, CITE)
def test_render_and_pack_succeed_in_studio(run_in_copy, metrics):
    """HARD-RULES 14 — render.py and pack.py, run from the skill dir, write cut, timeline and takes.md into the studio."""
    r, p, studio = run_in_copy["render"], run_in_copy["pack"], run_in_copy["studio"]
    metrics["studio_files"] = sorted(str(f.relative_to(studio)) for f in studio.rglob("*") if f.is_file())
    assert r.proc.returncode == 0, r.proc.stderr
    assert p.returncode == 0, p.stderr
    assert (studio / "cut.mp4").is_file() and (studio / "timeline.json").is_file()
    assert (studio / "takes.md").is_file()


@pytest.mark.rule(RULE, CITE)
@pytest.mark.xfail(strict=True, reason="known skill defect B6: see evals/FINDINGS.md")
def test_skill_directory_byte_identical_after_render_and_pack(run_in_copy, metrics):
    """HARD-RULES 14 — no file in the skill directory is added, removed or changed by render + pack."""
    d = diff(run_in_copy["before"], run_in_copy["after"])
    metrics.update(d)
    assert d == {"added": [], "removed": [], "changed": []}


@pytest.mark.rule(RULE, CITE)
def test_skill_sources_unchanged_ignoring_bytecode_cache(run_in_copy, metrics):
    """HARD-RULES 14 — excluding Python's own __pycache__, the skill directory is byte-identical."""
    d = diff(*({k: v for k, v in s.items() if "__pycache__" not in k}
               for s in (run_in_copy["before"], run_in_copy["after"])))
    metrics.update(d)
    assert d == {"added": [], "removed": [], "changed": []}
