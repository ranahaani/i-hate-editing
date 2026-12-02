"""Hard rule 11: sting audibility by differencing master against the voice-only cut."""

import subprocess
import sys

import pytest

from evals import golden as G
from evals import sting as S

RULE = "HARD-RULES 11: audibility by differencing"
CITES = ("HARD-RULES.md:83-96", "rules/sound.md:39-58")
LIFT_TOLERANCE_DB = 1.0

STINGS = (S.Sting(2.0, 3.0), S.Sting(5.0, 6.0), S.Sting(8.0, None))
SPEECH_WINDOWS = ((0.5, 1.0), (3.2, 1.0), (6.2, 1.0), (10.0, 1.0))   # sting-free, 3-4 per rules/sound.md:49


@pytest.fixture(scope="module")
def mix(tmp_path_factory):
    work = tmp_path_factory.mktemp("sting")
    cut, master, asset = S.build(work, STINGS)
    att, measured = S.measure(cut, master, STINGS, SPEECH_WINDOWS)
    return {"cut": cut, "master": master, "asset": asset, "att": att,
            "by_at": {m.at: m for m in measured}}


@pytest.mark.rule(RULE, *CITES)
def test_attenuation_measured_on_sting_free_speech(mix, metrics):
    """rules/sound.md:48-50 — the 2.5 dB the master attenuates the voice by is recovered within 1 dB."""
    metrics["attenuation_db"] = round(mix["att"], 2)
    assert abs(mix["att"] - S.ATTENUATION_DB) <= LIFT_TOLERANCE_DB


@pytest.mark.rule(RULE, *CITES)
@pytest.mark.parametrize("planted", [3.0, 6.0])
def test_differencing_recovers_known_lift(mix, planted, metrics):
    """HARD-RULES 11 — master+attenuation minus voice-only cut recovers a planted +3/+6 dB lift within 1 dB."""
    m = next(v for v in mix["by_at"].values() if v.planted == planted)
    metrics.update({"planted_db": planted, "measured_db": m.lift_db, "error_db": round(m.lift_db - planted, 2)})
    assert abs(m.lift_db - planted) <= LIFT_TOLERANCE_DB
    assert not m.inaudible


@pytest.mark.rule(RULE, *CITES)
def test_sting_outside_played_window_flagged_inaudible(mix, metrics):
    """HARD-RULES 11 — a sting whose transient falls outside the played window measures under +1 dB and is flagged."""
    m = next(v for v in mix["by_at"].values() if v.planted is None)
    metrics.update({"measured_db": m.lift_db, "inaudible": m.inaudible})
    assert m.inaudible


@pytest.mark.rule(RULE, *CITES)
def test_lift_is_never_negative_after_attenuation_correction(mix, metrics):
    """rules/sound.md:57-58 — with the attenuation applied no lift is negative (beyond the 1 dB tolerance)."""
    lifts = {at: m.lift_db for at, m in mix["by_at"].items()}
    metrics["lifts_db"] = lifts
    assert all(v >= -LIFT_TOLERANCE_DB for v in lifts.values())


@pytest.mark.rule(RULE, *CITES, "scripts/sound.py inspect")
def test_sound_inspect_flags_truncated_asset(mix, metrics):
    """HARD-RULES 11 — `sound.py inspect --window 0.4` reports the riser's peak outside the played window."""
    proc = subprocess.run([sys.executable, str(G.SCRIPTS / "sound.py"), "inspect", str(mix["asset"]),
                           "--window", "0.4"], capture_output=True, text=True)
    metrics.update({"exit": proc.returncode, "stdout": proc.stdout.strip().splitlines()[-4:]})
    assert proc.returncode == 2
    assert "misses the peak" in proc.stdout
