"""Face analysis with MediaPipe Face Landmarker (Apache-2.0).

Gives per-face boxes plus blendshape scores, which we use for
eyes-open and smile detection. Runs fully locally; no network calls.
This module only *detects* and describes faces. It does not identify
anyone (identification is Phase 2 and is consent-gated).
"""
from __future__ import annotations

import threading
from dataclasses import asdict, dataclass

import cv2
import numpy as np

from ..config import MODELS_DIR

_local = threading.local()
_available: bool | None = None


@dataclass
class Face:
    x: float  # normalised box, 0..1
    y: float
    w: float
    h: float
    eyes_open: float  # 0..1
    smile: float  # 0..1
    sharpness: float  # 0..1 (local Laplacian variance, normalised)
    yaw: float  # rough left/right turn, 0 = frontal, 1 = profile
    # expressions (0..1) for event tags: laughing, surprise, silly faces, blowing candles
    jaw_open: float = 0.0
    pucker: float = 0.0
    brow_up: float = 0.0
    cheek_puff: float = 0.0
    tongue_out: float = 0.0
    wink: float = 0.0  # one eye shut, the other open

    def dict(self):
        return {k: round(v, 4) for k, v in asdict(self).items()}


def _landmarker():
    global _available
    lm = getattr(_local, "lm", None)
    if lm is not None or _available is False:
        return lm
    model = MODELS_DIR / "face_landmarker.task"
    if not model.exists():
        _available = False
        return None
    try:
        from mediapipe.tasks.python import BaseOptions, vision

        opts = vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(model)),
        output_face_blendshapes=True,
        num_faces=20,
        min_face_detection_confidence=0.45,
        min_face_presence_confidence=0.45,
        )
        _local.lm = vision.FaceLandmarker.create_from_options(opts)
        _available = True
    except Exception:  # pragma: no cover - depends on platform wheels
        _available = False
        return None
    return _local.lm


def _haar_faces(gray: np.ndarray) -> list[tuple[int, int, int, int]]:
    path = MODELS_DIR / "haarcascade_frontalface_default.xml"
    if not path.exists():
        return []
    casc = getattr(_local, "haar", None)
    if casc is None:
        casc = _local.haar = cv2.CascadeClassifier(str(path))
    min_side = max(24, int(min(gray.shape) * 0.05))
    return list(casc.detectMultiScale(gray, 1.1, 6, minSize=(min_side, min_side)))


def local_sharpness(gray: np.ndarray) -> float:
    if gray.size == 0:
        return 0.0
    var = cv2.Laplacian(gray, cv2.CV_64F).var()
    # log-scale so values are comparable across scenes; ~1000 var => ~1.0
    return float(np.clip(np.log1p(var) / np.log1p(1000.0), 0.0, 1.0))


def detect_faces(bgr: np.ndarray) -> list[Face]:
    h, w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    lm = _landmarker()
    if lm is None:  # fallback: boxes only, neutral expression estimates
        faces = []
        for (fx, fy, fw, fh) in _haar_faces(gray):
            crop = gray[fy: fy + fh, fx: fx + fw]
            faces.append(Face(fx / w, fy / h, fw / w, fh / h, 0.8, 0.3, local_sharpness(crop), 0.0))
        return faces

    faces = _landmark_faces(lm, bgr, gray, (0, 0, w, h))
    # The landmarker's detector is tuned for close faces. For group and
    # distant shots, propose regions with a cascade and confirm each one
    # with the landmarker (which also filters cascade false positives).
    for (fx, fy, fw, fh) in _haar_faces(gray):
        cx, cy = (fx + fw / 2) / w, (fy + fh / 2) / h
        if any(f.x <= cx <= f.x + f.w and f.y <= cy <= f.y + f.h for f in faces):
            continue
        pad = int(max(fw, fh) * 0.8)
        roi = (max(0, fx - pad), max(0, fy - pad), min(w, fx + fw + pad), min(h, fy + fh + pad))
        faces.extend(_landmark_faces(lm, bgr, gray, roi))
    return _dedupe(faces)


def _dedupe(faces: list[Face]) -> list[Face]:
    out: list[Face] = []
    for f in sorted(faces, key=lambda f: -f.w * f.h):
        cx, cy = f.x + f.w / 2, f.y + f.h / 2
        if all(not (o.x <= cx <= o.x + o.w and o.y <= cy <= o.y + o.h) for o in out):
            out.append(f)
    return out


def _landmark_faces(lm, bgr: np.ndarray, gray: np.ndarray, roi) -> list[Face]:
    import mediapipe as mp

    H, W = bgr.shape[:2]
    rx0, ry0, rx1, ry1 = roi
    crop = bgr[ry0:ry1, rx0:rx1]
    ch, cw = crop.shape[:2]
    if max(ch, cw) < 320:  # upscale small proposals so the model can see them
        s = 320 / max(ch, cw)
        crop = cv2.resize(crop, (round(cw * s), round(ch * s)), interpolation=cv2.INTER_CUBIC)
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    res = lm.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
    faces: list[Face] = []
    for i, pts in enumerate(res.face_landmarks):
        # landmarks are relative to the crop; map back to the full image
        xs = (np.array([p.x for p in pts]) * cw + rx0) / W
        ys = (np.array([p.y for p in pts]) * ch + ry0) / H
        x0, x1 = float(np.clip(xs.min(), 0, 1)), float(np.clip(xs.max(), 0, 1))
        y0, y1 = float(np.clip(ys.min(), 0, 1)), float(np.clip(ys.max(), 0, 1))
        if (x1 - x0) * (y1 - y0) <= 0:
            continue
        bs = {c.category_name: c.score for c in res.face_blendshapes[i]} if res.face_blendshapes else {}
        blink = (bs.get("eyeBlinkLeft", 0.0) + bs.get("eyeBlinkRight", 0.0)) / 2
        smile = (bs.get("mouthSmileLeft", 0.0) + bs.get("mouthSmileRight", 0.0)) / 2
        try:  # yaw from nose tip (1) relative to the cheek extremes (234, 454)
            span = max(xs[454] - xs[234], 1e-6)
            yaw = float(np.clip(abs((xs[1] - xs[234]) / span - 0.5) * 2, 0, 1))
        except IndexError:
            yaw = 0.0
        fcrop = gray[int(y0 * H): int(y1 * H), int(x0 * W): int(x1 * W)]
        bl, br = bs.get("eyeBlinkLeft", 0.0), bs.get("eyeBlinkRight", 0.0)
        faces.append(Face(
            x0, y0, x1 - x0, y1 - y0,
            eyes_open=float(np.clip(1 - blink * 1.15, 0, 1)),
            smile=float(np.clip(smile * 1.4, 0, 1)),
            sharpness=local_sharpness(fcrop),
            yaw=yaw,
            jaw_open=float(np.clip(bs.get("jawOpen", 0.0) * 1.5, 0, 1)),
            pucker=float(np.clip(bs.get("mouthPucker", 0.0) * 1.3, 0, 1)),
            brow_up=float(np.clip((bs.get("browInnerUp", 0.0) + (bs.get("browOuterUpLeft", 0.0)
                                                                    + bs.get("browOuterUpRight", 0.0)) / 2) * 0.9, 0, 1)),
            cheek_puff=float(np.clip(bs.get("cheekPuff", 0.0) * 1.5, 0, 1)),
            tongue_out=float(np.clip(bs.get("tongueOut", 0.0) * 1.5, 0, 1)),
            wink=float(np.clip(abs(bl - br) * 1.4 - 0.2, 0, 1)),
        ))
    return faces
