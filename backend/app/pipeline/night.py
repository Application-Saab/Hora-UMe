"""Multi-frame night shots.

In very low light the phone captures a quick burst (3-6 frames). Each frame is
noisy, but the noise is random while the scene is not, so averaging aligned
frames cuts noise by roughly the square root of the frame count (about half
the noise for 4 frames) without the motion blur of one long exposure.

Steps:
  1. pick the sharpest frame as the reference
  2. align every other frame to it (handheld shake), using ECC on a small
     grey copy; frames that won't align are dropped
  3. merge with per-pixel weights that ignore anything that moved between
     frames (people walking, waving hands), so there are no ghosts
  4. light chroma noise clean-up
"""
from __future__ import annotations

import logging

import cv2
import numpy as np

log = logging.getLogger(__name__)

ALIGN_SIDE = 640


def _sharpness(gray: np.ndarray) -> float:
    return float(cv2.Laplacian(gray, cv2.CV_32F).var())


def _small_gray(bgr: np.ndarray) -> tuple[np.ndarray, float]:
    h, w = bgr.shape[:2]
    s = ALIGN_SIDE / max(h, w)
    small = cv2.resize(bgr, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(gray, (0, 0), 1.0), s


def _align(ref_gray: np.ndarray, gray: np.ndarray) -> np.ndarray | None:
    """Homography (3x3) mapping `gray` onto `ref_gray`, at the small scale. None if alignment fails."""
    warp = np.eye(3, dtype=np.float32)
    criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 60, 1e-5)
    try:
        cc, warp = cv2.findTransformECC(ref_gray.astype(np.float32), gray.astype(np.float32), warp,
                                        cv2.MOTION_HOMOGRAPHY, criteria, None, 5)
    except cv2.error:
        return None
    if cc < 0.7:
        return None
    return warp


def merge_burst(frames: list[np.ndarray]) -> tuple[np.ndarray, dict]:
    """Merge BGR uint8 frames of the same size. Returns (merged BGR uint8, stats)."""
    if not frames:
        raise ValueError("no frames")
    h, w = frames[0].shape[:2]
    frames = [f if f.shape[:2] == (h, w) else cv2.resize(f, (w, h), interpolation=cv2.INTER_AREA) for f in frames]
    if len(frames) == 1:
        return frames[0], {"frames": 1, "merged": 1, "reference": 0}

    smalls = [_small_gray(f) for f in frames]
    ref_i = int(np.argmax([_sharpness(g) for g, _ in smalls]))
    ref = frames[ref_i].astype(np.float32)
    ref_small, s = smalls[ref_i]

    # Noise level of the reference (median absolute deviation of fine detail) sets how
    # different a pixel may be before we treat it as motion rather than noise.
    gray_ref = cv2.cvtColor(frames[ref_i], cv2.COLOR_BGR2GRAY).astype(np.float32)
    detail = gray_ref - cv2.GaussianBlur(gray_ref, (0, 0), 1.5)
    sigma = max(2.0, 1.4826 * float(np.median(np.abs(detail))) * 2.5)

    acc = ref.copy()
    wsum = np.ones((h, w, 1), np.float32)
    scale = np.diag([1 / s, 1 / s, 1]).astype(np.float32)
    merged = 1
    for i, f in enumerate(frames):
        if i == ref_i:
            continue
        warp = _align(ref_small, smalls[i][0])
        if warp is None:
            log.info("night merge: frame %d did not align, skipped", i)
            continue
        full = scale @ warp @ np.linalg.inv(scale)
        aligned = cv2.warpPerspective(f, full, (w, h), flags=cv2.INTER_LINEAR + cv2.WARP_INVERSE_MAP,
                                      borderMode=cv2.BORDER_REFLECT).astype(np.float32)
        # Compare on a slightly blurred copy so noise alone doesn't count as motion.
        diff = cv2.GaussianBlur(np.abs(aligned - ref).mean(axis=2), (0, 0), 2.0)
        wgt = np.exp(-((diff / sigma) ** 2))[..., None].astype(np.float32)
        acc += aligned * wgt
        wsum += wgt
        merged += 1
    out = acc / wsum
    out8 = np.clip(out + 0.5, 0, 255).astype(np.uint8)
    # Gentle chroma-only denoise: brightness detail stays crisp, colour blotches go.
    lab = cv2.cvtColor(out8, cv2.COLOR_BGR2LAB)
    for c in (1, 2):
        lab[..., c] = cv2.bilateralFilter(lab[..., c], 7, 12, 5)
    out8 = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    return out8, {"frames": len(frames), "merged": merged, "reference": ref_i}
