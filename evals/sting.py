"""Hard rule 11 differencing, built on sound.py's own level meter.

rules/sound.md:46-58 spells the method out:

1. attenuation = mean_volume(cut) - mean_volume(master) over 3-4 sting-free
   speech windows, averaged;
2. lift = (master_peak + attenuation) - cut_peak over a 0.25 s window that
   starts 0.05 s before the hit;
3. nothing below +1 dB (inaudible) or above +8 dB.

sound.py ships only the master-alone `check`, which rule 11 says misreads a
talking-head mix, so the differencing is assembled here from `sound.levels`.
"""

import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from evals import audio
from evals import golden as G

sys.path.insert(0, str(G.SCRIPTS))
from sound import levels  # noqa: E402

LIFT_WINDOW_S = 0.25          # rules/sound.md:51
LIFT_LEAD_S = 0.05            # rules/sound.md:51-52
LIFT_FLOOR_DB = 1.0           # rules/sound.md:53
LIFT_CEILING_DB = 8.0         # rules/sound.md:53

RATE = audio.SAMPLE_RATE
VOICE_HZ = 200.0
STING_HZ = 1000.0             # a 5th harmonic: its crests line up with the voice's
VOICE_PEAK = 0.25             # -12 dBFS
ATTENUATION_DB = 2.5          # what compose.py does to the video's own audio
STING_S = 0.15


@dataclass(frozen=True)
class Sting:
    at: float
    lift_db: float | None      # planted lift; None = transient outside the played window


@dataclass(frozen=True)
class Measured:
    at: float
    planted: float | None
    lift_db: float
    inaudible: bool


def _tone(hz, seconds, amp, phase=0.0):
    t = np.arange(int(round(seconds * RATE))) / RATE
    return amp * np.sin(2 * np.pi * hz * t + phase)


def sting_amplitude(lift_db, gain):
    """Amplitude that lifts the master's window peak by exactly lift_db.

    Voice and sting crest together, so master_peak = gain*Av + As and
    (master_peak / gain) / Av = 10**(lift/20)."""
    return gain * VOICE_PEAK * (10 ** (lift_db / 20) - 1)


def truncated_asset(seconds=1.2, peak_at=0.8):
    """A riser whose transient sits after a long quiet lead-in (rules/sound.md, rule 11)."""
    quiet = _tone(STING_HZ, peak_at, 10 ** (-40 / 20))
    hit = _tone(STING_HZ, seconds - peak_at, 0.7) * np.linspace(1, 0, int(round((seconds - peak_at) * RATE)))
    return np.concatenate([quiet, hit])


def build(workdir, stings, total_s=12.0, played_window_s=0.4):
    """Write the voice-only cut and the mixed master as AAC; return their paths."""
    workdir = Path(workdir)
    gain = 10 ** (-ATTENUATION_DB / 20)
    voice = _tone(VOICE_HZ, total_s, VOICE_PEAK)
    master = gain * voice
    asset = truncated_asset()
    for s in stings:
        i = int(round(s.at * RATE))
        if s.lift_db is None:
            clip = asset[:int(round(played_window_s * RATE))]
        else:
            # Start the burst on a voice crest so the two peaks coincide.
            phase = 2 * np.pi * VOICE_HZ * (i / RATE)
            clip = _tone(STING_HZ, STING_S, sting_amplitude(s.lift_db, gain), phase=5 * phase)
        master[i:i + len(clip)] += clip
    cut = audio.to_aac(audio.write_wav(workdir / "cut.wav", voice), workdir / "cut.m4a")
    mix = audio.to_aac(audio.write_wav(workdir / "master.wav", master), workdir / "master.m4a")
    asset_wav = audio.write_wav(workdir / "riser.wav", asset)
    return cut, mix, asset_wav


def attenuation(cut, master, windows):
    deltas = []
    for start, dur in windows:
        cut_mean, _ = levels(cut, start, dur)
        mix_mean, _ = levels(master, start, dur)
        deltas.append(cut_mean - mix_mean)
    return sum(deltas) / len(deltas)


def measure(cut, master, stings, speech_windows):
    att = attenuation(cut, master, speech_windows)
    out = []
    for s in stings:
        start = s.at - LIFT_LEAD_S
        _, mix_peak = levels(master, start, LIFT_WINDOW_S)
        _, cut_peak = levels(cut, start, LIFT_WINDOW_S)
        lift = (mix_peak + att) - cut_peak
        out.append(Measured(s.at, s.lift_db, round(lift, 2), lift < LIFT_FLOOR_DB))
    return att, out
