import io

import cv2
import numpy as np
from PIL import Image


def scene(seed: int, w: int = 900, h: int = 600) -> np.ndarray:
    """Deterministic, detailed synthetic scene (BGR)."""
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), np.uint8)
    top, bottom = rng.integers(40, 220, 3), rng.integers(40, 220, 3)
    for y in range(h):
        img[y] = (top * (1 - y / h) + bottom * (y / h)).astype(np.uint8)
    for _ in range(40):
        c = tuple(int(v) for v in rng.integers(0, 255, 3))
        x, y = int(rng.integers(0, w)), int(rng.integers(0, h))
        if rng.random() < 0.5:
            cv2.circle(img, (x, y), int(rng.integers(10, 80)), c, -1)
        else:
            cv2.rectangle(img, (x, y), (x + int(rng.integers(10, 120)), y + int(rng.integers(10, 120))), c, -1)
    for _ in range(25):
        cv2.line(img, tuple(int(v) for v in rng.integers(0, w, 2)), tuple(int(v) for v in rng.integers(0, h, 2)),
                 (255, 255, 255), 1)
    return img


def jpeg(bgr: np.ndarray, quality: int = 92) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).save(buf, "JPEG", quality=quality)
    return buf.getvalue()
