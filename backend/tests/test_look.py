import json
from pathlib import Path

import numpy as np

from app.pipeline.look import LOOK_VERSION, LookParams, apply_look_bgr, look_rgb

VECTORS = json.loads((Path(__file__).resolve().parents[2] / "shared" / "ume_look_vectors.json").read_text())


def test_python_look_matches_phone_reference():
    assert VECTORS["version"] == LOOK_VERSION
    assert LookParams.from_dict(VECTORS["base"]) == LookParams()
    for case in VECTORS["cases"]:
        p = LookParams.from_dict(case["params"])
        inp = np.array([px["in"] for px in case["pixels"]])
        exp = np.array([px["out"] for px in case["pixels"]])
        got = look_rgb(inp, p)
        assert np.abs(got - exp).max() < 1e-5, case["name"]


def test_lut_fast_path_is_close_to_exact():
    rng = np.random.default_rng(1)
    bgr = rng.integers(0, 256, (64, 64, 3), dtype=np.uint8)
    p = LookParams.from_dict({"warmth": 3, "shadows": 0.2, "saturation": 1.1})
    exact = look_rgb(bgr[..., ::-1] / 255.0, p)[..., ::-1] * 255
    fast = apply_look_bgr(bgr, p).astype(float)
    assert np.abs(fast - exact).mean() < 0.6
    assert np.abs(fast - exact).max() <= 6
