"""Audio and stream helpers shared by the deterministic evals.

Everything here measures media the scripts produced; none of it decides what
the scripts should have done.
"""

import json
import subprocess
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 48000


def run(cmd):
    return subprocess.run([str(c) for c in cmd], check=True, capture_output=True, text=True)


def streams(path):
    """{'video': {...}, 'audio': {...}} from ffprobe, with float durations."""
    data = json.loads(run(["ffprobe", "-v", "error", "-show_entries",
                           "stream=codec_type,width,height,duration:stream_side_data=rotation",
                           "-of", "json", path]).stdout)
    out = {}
    for st in data.get("streams", []):
        kind = st.get("codec_type")
        if kind in ("video", "audio") and kind not in out:
            st["duration"] = float(st.get("duration", 0) or 0)
            out[kind] = st
    return out


def decode(path, start=None, dur=None, rate=SAMPLE_RATE):
    """Mono float32 PCM in [-1, 1] decoded by ffmpeg."""
    cmd = ["ffmpeg", "-v", "error"]
    if start is not None:
        cmd += ["-ss", f"{start:.4f}"]
    cmd += ["-i", str(path)]
    if dur is not None:
        cmd += ["-t", f"{dur:.4f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


def rms_db(samples):
    if samples.size == 0:
        return float("-inf")
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
    return 20 * np.log10(rms) if rms > 0 else float("-inf")


def write_wav(path, samples, rate=SAMPLE_RATE):
    pcm = np.clip(np.round(np.asarray(samples) * 32767), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return Path(path)


def to_aac(wav, out, bitrate="192k"):
    run(["ffmpeg", "-y", "-v", "error", "-i", wav, "-c:a", "aac", "-b:a", bitrate,
         "-ar", str(SAMPLE_RATE), out])
    return Path(out)


def wav_on_black(wav, out, size="1080x1920", fps=30):
    """Mux a wav under a black picture, the way the fixtures are built."""
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={size}:r={fps}",
         "-i", wav, "-map", "0:v", "-map", "1:a", "-shortest", "-c:v", "libx264",
         "-preset", "veryfast", "-crf", "45", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-b:a", "192k", "-ar", str(SAMPLE_RATE), out])
    return Path(out)
