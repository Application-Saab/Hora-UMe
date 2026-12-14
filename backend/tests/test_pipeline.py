import cv2
import numpy as np
from PIL import Image

from app.pipeline.analysis import analyze
from app.pipeline.editing import STYLES, composition_crop, edit
from app.pipeline.selection import Item, assign_moments, default_target, group_duplicates, select_best
from tests.helpers import scene


def pil(bgr):
    return Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))


def test_blur_and_dark_score_lower():
    base = scene(1)
    sharp = analyze(pil(base))
    blurred = analyze(pil(cv2.GaussianBlur(base, (0, 0), 6)))
    dark = analyze(pil((base * 0.15).astype(np.uint8)))
    assert blurred.quality < sharp.quality
    assert "blurry" in blurred.issues
    assert dark.metrics["exposure"] < sharp.metrics["exposure"]
    assert "too_dark" in dark.issues
    assert 0 <= sharp.overall <= 1


def test_near_duplicates_grouped():
    a, b = scene(2), scene(3)
    shifted = np.roll(a, 4, axis=1)
    items = []
    for i, img in enumerate([a, shifted, b]):
        r = analyze(pil(img))
        items.append(Item(str(i), r.phash, r.color_hist, None, i, r.overall, 0, r.issues, r.metrics))
    groups = group_duplicates(items)
    assert groups["0"] == groups["1"]
    assert groups["0"] != groups["2"]


def test_selection_respects_target_and_skips_duplicates():
    items = []
    for i in range(12):
        r = analyze(pil(scene(100 + i)))
        items.append(Item(f"p{i}", r.phash, r.color_hist, None, i, r.overall, 0, r.issues, r.metrics))
        dup = analyze(pil(np.roll(scene(100 + i), 3, axis=0)))
        items.append(Item(f"d{i}", dup.phash, dup.color_hist, None, 100 + i, dup.overall, 0, dup.issues, dup.metrics))
    groups = group_duplicates(items)
    moments = assign_moments(items)
    selected, dup_of, reasons = select_best(items, groups, moments, 6)
    assert len(selected) == 6
    chosen_groups = [groups[s] for s in selected]
    assert len(set(chosen_groups)) == 6, "no two picks from the same duplicate group"
    assert all(s in reasons for s in selected)
    assert default_target(300) == 50


def test_every_style_renders_and_intensity_zero_is_original():
    img = scene(7, 400, 300)
    for key in STYLES:
        out = edit(img, key, 1.0)
        assert out.shape == img.shape and out.dtype == np.uint8
        assert np.abs(out.astype(int) - img.astype(int)).mean() > 1
    same = edit(img, "cinematic", 0.0)
    assert np.abs(same.astype(int) - img.astype(int)).max() <= 1


def test_composition_crop_bounds():
    img = scene(8)
    out = composition_crop(img, {"subject_x": 0.9, "subject_y": 0.1})
    assert out.shape[0] >= img.shape[0] * 0.87 and out.shape[1] >= img.shape[1] * 0.87
