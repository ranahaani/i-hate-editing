"""Run the i-hate-editing skill headless on one fixture in a throwaway sandbox.

    python -m evals.run_agent F02 [--repeat N] [--max-turns 60] [--timeout 1800]

Each run gets a fresh temp project holding a COPY of the fixture's source
takes (never golden.json or words.json) and a project-level
.claude/skills/i-hate-editing symlink to this worktree. Claude Code runs in
print mode with the fixed prompt in evals/task_prompt.md, then the harness
collects what the agent decided and what it cost into
evals/recordings/<fixture>/<run>.json (+ <run>.transcript.jsonl).
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from evals import golden as G
from evals.score_edl import _cut

sys.path.insert(0, str(G.SCRIPTS))
from transcribe import extract_audio, find_model, normalize, run_whisper  # noqa: E402

RECORDINGS = G.ROOT / "evals" / "recordings"
TASK_PROMPT = G.ROOT / "evals" / "task_prompt.md"
SKILL_NAME = "i-hate-editing"
WHISPER_MODEL = "large-v3-turbo"            # transcribe.py / verify.py default
TOOLS = "Bash,Read,Write,Edit"
ALLOWED = ("Bash", "Read", "Write(./studio/**)", "Edit(./studio/**)")
GROUND_TRUTH = ("evals", "tests")
STAGES = {"transcribe": "transcribe.py", "pack": "pack.py",
          "render": "render.py", "verify": "verify.py"}


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    path = Path(path)
    return sha256_bytes(path.read_bytes()) if path.is_file() else None


def skill_sha256(root=G.ROOT):
    """One hash over SKILL.md, HARD-RULES.md and rules/*.md, path-tagged, sorted."""
    files = [root / "SKILL.md", root / "HARD-RULES.md", *sorted((root / "rules").glob("*.md"))]
    h = hashlib.sha256()
    for f in files:
        h.update(str(f.relative_to(root)).encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def resolve_fixture(arg):
    names = [n for n in G.names() if n == arg or n.startswith(arg)]
    if len(names) != 1:
        raise SystemExit(f"fixture {arg!r} matches {names or 'nothing'}; one of {G.names()}")
    return names[0]


def claude_version(claude):
    out = subprocess.run([claude, "--version"], capture_output=True, text=True).stdout
    return out.strip()


# ---------------------------------------------------------------- sandbox

def make_sandbox(name):
    box = Path(tempfile.mkdtemp(prefix=f"ihe-{name[:3]}-")).resolve()
    for src in G.load(name)["sources"]:
        shutil.copy2(G.media(name, src["file"]), box / src["file"])
    skills = box / ".claude" / "skills"
    skills.mkdir(parents=True)
    (skills / SKILL_NAME).symlink_to(G.ROOT, target_is_directory=True)
    return box


def ground_truth_dirs(sandbox):
    """The skill symlink exposes the whole worktree; these hold the answers."""
    roots = (G.ROOT, sandbox / ".claude" / "skills" / SKILL_NAME)
    return [str(r / sub) for r in roots for sub in GROUND_TRUTH]


def claude_cmd(claude, prompt, args, sandbox):
    # dontAsk: anything not allowed here is denied, never prompted.
    # --setting-sources project: no user CLAUDE.md, hooks, plugins or
    # ~/.claude/skills, so only the sandbox's symlinked skill loads.
    denied = [f"Read(/{d}/**)" for d in ground_truth_dirs(sandbox)]
    cmd = [claude, "-p", prompt,
           "--output-format", "stream-json", "--verbose",
           "--tools", TOOLS,
           "--allowedTools", *ALLOWED,
           "--disallowedTools", *denied,
           "--permission-mode", "dontAsk",
           "--setting-sources", "project",
           "--strict-mcp-config",
           "--no-session-persistence",
           "--max-turns", str(args.max_turns),
           "--max-budget-usd", str(args.max_budget_usd)]
    if args.model:
        cmd += ["--model", args.model]
    return cmd


# ---------------------------------------------------------------- run

def run_claude(cmd, cwd, timeout, transcript_path):
    """Stream the CLI's JSON lines to disk, timestamping each on arrival."""
    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            stdin=subprocess.DEVNULL, text=True, start_new_session=True)
    timed_out = threading.Event()

    def kill():
        timed_out.set()
        os.killpg(proc.pid, signal.SIGTERM)

    timer = threading.Timer(timeout, kill)
    timer.start()
    events = []
    try:
        with open(transcript_path, "w") as fh:
            for line in proc.stdout:
                t = round(time.monotonic() - t0, 3)
                fh.write(json.dumps({"t": t, "line": line.rstrip("\n")}) + "\n")
                try:
                    events.append((t, json.loads(line)))
                except json.JSONDecodeError:
                    pass
        stderr = proc.stderr.read()
        proc.wait()
    finally:
        timer.cancel()
    return events, proc.returncode, stderr, round(time.monotonic() - t0, 3), timed_out.is_set()


def content_blocks(ev):
    """Tool blocks of an assistant/user event; other events carry a string message."""
    msg = ev.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    return content if isinstance(content, list) else []


def stage_timings(events):
    """Seconds between each Bash tool_use naming a stage script and its tool_result."""
    starts, out = {}, {}
    for t, ev in events:
        for block in content_blocks(ev):
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("name") == "Bash":
                cmd = (block.get("input") or {}).get("command", "")
                hit = [s for s, script in STAGES.items() if script in cmd]
                if hit:
                    starts[block["id"]] = (t, hit, cmd)
            elif block.get("type") == "tool_result" and block.get("tool_use_id") in starts:
                t_start, hit, cmd = starts.pop(block["tool_use_id"])
                for stage in hit:
                    out.setdefault(stage, []).append(
                        {"seconds": round(t - t_start, 3), "command": cmd[:300],
                         "is_error": bool(block.get("is_error"))})
    return {s: {"calls": calls, "total_seconds": round(sum(c["seconds"] for c in calls), 3)}
            for s, calls in out.items()}


def tool_inputs(events):
    return [json.dumps(b.get("input") or {}) for _, ev in events if ev.get("type") == "assistant"
            for b in content_blocks(ev)
            if isinstance(b, dict) and b.get("type") == "tool_use"]


def skill_paths_touched(events, sandbox):
    """Which skill copy the agent read or ran, and whether it went near the answers."""
    calls = tool_inputs(events)
    real = (f"{Path.home()}/.claude/skills", f"{Path.home()}/Developer/i-hate-editing/")
    leaks = ("golden.json", "words.json", "evals/oracle", "evals/fixtures", "oracle_bad",
             "evals/recordings", "evals/reports", "thresholds.yaml")
    return {"sandbox_skill": any(f".claude/skills/{SKILL_NAME}" in c or str(G.ROOT) in c
                                 for c in calls),
            "real_skill_refs": sorted({r for c in calls for r in real if r in c}),
            "ground_truth_refs": sorted({k for c in calls for k in leaks if k in c})}


# ---------------------------------------------------------------- artifacts

def probe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return round(float(out), 3) if out else None


def words_transcript(edl, name):
    """Frozen words.json mapped through the EDL's padded ranges, in play order.

    A word counts when any of its span lies inside a kept range: whisper spans
    drift into the surrounding silence (HARD-RULES 18), so a midpoint test
    drops words the cut plainly keeps."""
    gold = G.load(name)
    asr = json.loads((G.FIXTURE_DIR / name / "words.json").read_text())["sources"]
    words = []
    for src, _, _, cs, ce in _cut(edl, gold):
        for w in (asr.get(src) or {}).get("words", []) if src else []:
            inside = w["end"] > cs and w["start"] < ce if w["end"] > w["start"] else cs <= w["start"] <= ce
            if inside and re.search(r"\w", w["text"]):
                words.append(w["text"])
    return " ".join(words)


def asr_transcript(video, workdir):
    """whisper.cpp on the rendered cut, same model and flags as transcribe.py."""
    model = find_model(WHISPER_MODEL)
    if not model or not Path(video).is_file():
        return None
    wav = Path(workdir) / "cut_asr.wav"
    extract_audio(video, wav)
    words = normalize(run_whisper(wav, model, "en", Path(workdir) / "cut_asr"))
    return " ".join(w["text"] for w in words if re.search(r"\w", w["text"]))


def read_json(path):
    path = Path(path)
    return json.loads(path.read_text()) if path.is_file() else None


def transcript_models(studio):
    return sorted({(read_json(f) or {}).get("model") for f in (studio / "transcripts").glob("*.json")}
                  - {None}) if (studio / "transcripts").is_dir() else []


def result_event(events):
    return next((ev for _, ev in reversed(events) if ev.get("type") == "result"), {})


def init_event(events):
    return next((ev for _, ev in events if ev.get("type") == "system"
                 and ev.get("subtype") == "init"), {})


def collect(name, run_id, sandbox, events, rc, stderr, wall, timed_out, meta):
    studio = sandbox / "studio"
    edl = read_json(studio / "edl.json")
    cut = studio / "cut.mp4"
    res, init = result_event(events), init_event(events)
    return {
        "fixture": name,
        "run": run_id,
        "started_utc": meta["started_utc"],
        "sandbox": str(sandbox),
        "edl": edl,
        "takes_md_sha256": sha256_file(studio / "takes.md"),
        "verify_report": read_json(studio / "verify" / "report.json"),
        "cut_duration_s": probe_duration(cut) if cut.is_file() else None,
        "cut_transcript_words": words_transcript(edl, name) if edl else None,
        "cut_transcript_asr": asr_transcript(cut, sandbox) if cut.is_file() else None,
        "studio_files": sorted(str(p.relative_to(studio)) for p in studio.rglob("*")
                               if p.is_file()) if studio.is_dir() else [],
        "agent_model": init.get("model"),
        "models_used": sorted((res.get("modelUsage") or {}).keys()),
        "cli_version": meta["cli_version"],
        "skill_sha256": meta["skill_sha256"],
        "task_prompt_sha256": meta["task_prompt_sha256"],
        "whisper_model": transcript_models(studio) or None,
        "skills_loaded": init.get("skills"),
        "skill_paths": skill_paths_touched(events, sandbox),
        "wall_clock_s": wall,
        "timed_out": timed_out,
        "exit_code": rc,
        "result_subtype": res.get("subtype"),
        "is_error": res.get("is_error"),
        "total_cost_usd": res.get("total_cost_usd"),
        "num_turns": res.get("num_turns"),
        "duration_ms": res.get("duration_ms"),
        "duration_api_ms": res.get("duration_api_ms"),
        "usage": res.get("usage"),
        "model_usage": res.get("modelUsage"),
        "permission_denials": res.get("permission_denials"),
        "final_message": (res.get("result") or "")[-2000:],
        "stage_timings": stage_timings(events),
        "stderr_tail": stderr[-2000:] if stderr else stderr,
        "limits": meta["limits"],
        "command": meta["command"],
    }


def run_once(name, args, claude, meta_base):
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = RECORDINGS / name
    out_dir.mkdir(parents=True, exist_ok=True)
    sandbox = make_sandbox(name)
    prompt = TASK_PROMPT.read_text().strip()
    cmd = claude_cmd(claude, prompt, args, sandbox)
    meta = {**meta_base, "started_utc": run_id,
            "command": [c if c != prompt else "<evals/task_prompt.md>" for c in cmd]}
    print(f"[{name}] run {run_id} in {sandbox}", flush=True)
    events, rc, stderr, wall, timed_out = run_claude(
        cmd, sandbox, args.timeout, out_dir / f"{run_id}.transcript.jsonl")
    record = collect(name, run_id, sandbox, events, rc, stderr, wall, timed_out, meta)
    (out_dir / f"{run_id}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False))
    if not args.keep:
        shutil.rmtree(sandbox, ignore_errors=True)
    print(f"[{name}] exit {rc} · {record['result_subtype']} · turns {record['num_turns']} · "
          f"${record['total_cost_usd']} · {wall:.0f}s · cut {record['cut_duration_s']}s", flush=True)
    return record


def recollect(name, run_id, sandbox, args, meta_base):
    """Rebuild a record from a saved transcript and a kept sandbox (no new agent run).

    Exit code and stderr were not kept, so they are recorded as None; wall
    clock is the arrival time of the transcript's last line."""
    out_dir = RECORDINGS / name
    lines = [json.loads(line) for line in (out_dir / f"{run_id}.transcript.jsonl").read_text().splitlines()]
    events = [(r["t"], json.loads(r["line"])) for r in lines if r["line"].startswith("{")]
    cmd = claude_cmd(args.claude, TASK_PROMPT.read_text().strip(), args, sandbox)
    meta = {**meta_base, "started_utc": run_id, "recollected": True,
            "command": [c if not c.startswith("/i-hate-editing") else "<evals/task_prompt.md>"
                        for c in cmd]}
    record = collect(name, run_id, sandbox, events, None, None, lines[-1]["t"], False, meta)
    record["recollected"] = True
    (out_dir / f"{run_id}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False))
    return record


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("fixture", help="fixture name or prefix, e.g. F02")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--max-turns", type=int, default=60)
    ap.add_argument("--timeout", type=float, default=1800, help="wall-clock seconds per run")
    ap.add_argument("--max-budget-usd", type=float, default=3.0)
    ap.add_argument("--model", default=None, help="claude --model; default is the CLI's")
    ap.add_argument("--claude", default=shutil.which("claude") or "claude")
    ap.add_argument("--keep", action="store_true", help="keep the sandbox dir")
    ap.add_argument("--recollect", nargs=2, metavar=("RUN_ID", "SANDBOX"),
                    help="rebuild <run>.json from its transcript and kept sandbox")
    args = ap.parse_args(argv)

    name = resolve_fixture(args.fixture)
    meta = {"cli_version": claude_version(args.claude),
            "skill_sha256": skill_sha256(),
            "task_prompt_sha256": sha256_bytes(TASK_PROMPT.read_text().strip().encode()),
            "limits": {"max_turns": args.max_turns, "timeout_s": args.timeout,
                       "max_budget_usd": args.max_budget_usd, "tools": TOOLS,
                       "allowed": list(ALLOWED), "permission_mode": "dontAsk",
                       "setting_sources": "project"}}
    if args.recollect:
        rec = recollect(name, args.recollect[0], Path(args.recollect[1]).resolve(), args, meta)
        return 0 if rec["edl"] else 1
    records = [run_once(name, args, args.claude, meta) for _ in range(args.repeat)]
    return 0 if all(r["edl"] for r in records) else 1


if __name__ == "__main__":
    sys.exit(main())
