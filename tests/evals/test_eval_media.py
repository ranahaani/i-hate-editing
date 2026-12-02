"""media.py on the rotated fixture (F09)."""

import pytest

from evals import audio
from evals import golden as G
from media import display_size, rotation

RULE = "HARD-RULES 9d: display, not stream, dimensions"
CITE = "HARD-RULES.md:67-70"
F09 = "F09_rotated_phone_footage"


@pytest.fixture(scope="module")
def src():
    return G.media(F09, "take1.mp4")


@pytest.mark.rule(RULE, CITE)
def test_display_size_is_portrait_1080x1920(src, metrics):
    """HARD-RULES 9d — media.display_size() of the rotated phone clip is 1080x1920."""
    metrics.update({"display_size": display_size(src), "rotation": rotation(src)})
    assert display_size(src) == (1080, 1920)


@pytest.mark.rule(RULE, CITE)
def test_raw_stream_size_differs_from_display(src, metrics):
    """HARD-RULES 9d — the raw stream reports 1920x1080, so reading width/height directly would be wrong."""
    st = audio.streams(src)["video"]
    metrics["stream_size"] = (st["width"], st["height"])
    assert (st["width"], st["height"]) == (1920, 1080) != display_size(src)


@pytest.mark.rule(RULE, CITE)
def test_renderer_uses_display_size_not_stream_size(oracle_renders, src, metrics):
    """HARD-RULES 9d — render.py's cut of F09 comes out 1080x1920, never the 1920x1080 stream size."""
    r = oracle_renders[F09]
    assert r.proc.returncode == 0, r.proc.stderr
    st = audio.streams(r.out)["video"]
    side = st.get("side_data_list") or []
    out_display = display_size(r.out)
    metrics.update({"cut_stream_size": (st["width"], st["height"]), "cut_display_size": out_display,
                    "cut_rotation_side_data": side})
    assert out_display == (1080, 1920)
    raw = audio.streams(src)["video"]
    assert out_display != (raw["width"], raw["height"])
    assert r.proc.stdout.startswith("1 ranges · 1080x1920@30")
