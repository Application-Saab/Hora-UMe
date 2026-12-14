"""Build a realistic-looking demo event from a few source photos by adding
burst near-duplicates, blurry, dark and over-exposed versions.

usage: python make_demo_set.py SRC_DIR OUT_DIR
"""
import sys
from pathlib import Path

import cv2
import numpy as np

src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(7)
n = 0
for p in sorted(src.iterdir()):
    img = cv2.imread(str(p))
    if img is None:
        continue
    h, w = img.shape[:2]
    stem = p.stem
    variants = {"": img}
    # burst shots: tiny reframing
    for k in range(2):
        dx, dy = int(w * 0.02 * (k + 1)), int(h * 0.015 * (k + 1))
        variants[f"_burst{k + 1}"] = cv2.resize(img[dy:h - dy, dx:w - dx], (w, h))
    if rng.random() < 0.7:
        variants["_shake"] = cv2.GaussianBlur(img, (0, 0), 5)
    if rng.random() < 0.6:
        variants["_dark"] = np.clip(img.astype(np.float32) * 0.3, 0, 255).astype(np.uint8)
    if rng.random() < 0.4:
        variants["_flash"] = np.clip(img.astype(np.float32) * 1.9 + 40, 0, 255).astype(np.uint8)
    for suffix, v in variants.items():
        cv2.imwrite(str(out / f"{stem}{suffix}.jpg"), v, [cv2.IMWRITE_JPEG_QUALITY, 92])
        n += 1
print(f"wrote {n} photos to {out}")
