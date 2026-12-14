"""UMe Portrait: soft background blur behind people.

Uses the same open-source person segmentation model as the editor
(MediaPipe Selfie Segmenter, Apache-2.0). Works on any phone, including ones
without a depth camera. Photos without a clearly visible person are left as they are.
"""
from __future__ import annotations

import cv2
import numpy as np

from .editing import person_mask


def portrait_blur(bgr: np.ndarray, strength: float = 1.0) -> tuple[np.ndarray, dict]:
    mask = person_mask(bgr)
    if mask is None:
        return bgr, {"applied": False, "reason": "segmentation model unavailable"}
    coverage = float(mask.mean())
    if coverage < 0.03:
        return bgr, {"applied": False, "reason": "no person found"}
    h, w = bgr.shape[:2]
    radius = max(3.0, w / 90) * float(np.clip(strength, 0.2, 1.5))
    # Grow the person mask slightly so hair edges don't get blurred, then feather it.
    m = cv2.GaussianBlur(np.clip(mask * 1.25, 0, 1), (0, 0), max(1.0, w / 400))
    # Blur the background without the person bleeding into it: blur a copy where
    # the person region is filled by its surroundings (normalised convolution).
    bg_w = (1 - m).astype(np.float32)
    src = bgr.astype(np.float32)
    num = cv2.GaussianBlur(src * bg_w[..., None], (0, 0), radius)
    den = cv2.GaussianBlur(bg_w, (0, 0), radius)[..., None]
    blurred = num / np.maximum(den, 1e-3)
    out = src * m[..., None] + blurred * (1 - m[..., None])
    return np.clip(out + 0.5, 0, 255).astype(np.uint8), {"applied": True, "person_coverage": round(coverage, 3)}
