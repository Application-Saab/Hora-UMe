"""Per-photo analysis: technical quality, composition, faces and moment value.

Every score is in 0..1 (higher is better). The weights are deliberately
simple and documented so they can be tuned against real event data, and
a learned aesthetic model can be plugged in via `aesthetic_model`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import imagehash
import numpy as np
from PIL import Image

from .faces import Face, detect_faces, local_sharpness


@dataclass
class Analysis:
    metrics: dict
    faces: list[Face]
    quality: float
    aesthetic: float
    moment: float
    overall: float
    issues: list[str] = field(default_factory=list)
    phash: str = ""
    color_hist: list[float] = field(default_factory=list)
    center_hist: list[float] = field(default_factory=list)


def _gauss(x: float, mu: float, sigma: float) -> float:
    return float(np.exp(-((x - mu) ** 2) / (2 * sigma ** 2)))


def exposure_metrics(gray: np.ndarray) -> dict:
    g = gray.astype(np.float32) / 255.0
    mean = float(g.mean())
    clip_hi = float((gray >= 250).mean())
    clip_lo = float((gray <= 5).mean())
    p5, p95 = np.percentile(g, [5, 95])
    dyn = float(p95 - p5)
    score = _gauss(mean, 0.5, 0.22) * (1 - min(1.0, clip_hi * 2.5)) * (1 - min(1.0, clip_lo * 4))
    return {"brightness": mean, "highlights_clipped": clip_hi, "shadows_clipped": clip_lo,
            "dynamic_range": dyn, "exposure": float(np.clip(score, 0, 1))}


def noise_level(gray: np.ndarray) -> float:
    """Immerkaer's fast noise sigma estimate, normalised to 0..1 (1 = very noisy)."""
    k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float32)
    h, w = gray.shape
    conv = cv2.filter2D(gray.astype(np.float32), -1, k)
    sigma = np.abs(conv).sum() * np.sqrt(0.5 * np.pi) / (6 * (w - 2) * (h - 2))
    return float(np.clip(sigma / 12.0, 0, 1))


def colorfulness(bgr: np.ndarray) -> float:
    b, g, r = [c.astype(np.float32) for c in cv2.split(bgr)]
    rg, yb = r - g, 0.5 * (r + g) - b
    c = np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2)
    return float(np.clip(c / 100.0, 0, 1))


def saliency_map(gray: np.ndarray) -> np.ndarray:
    """Spectral-residual saliency (Hou & Zhang 2007), no extra models needed."""
    small = cv2.resize(gray, (128, 128)).astype(np.float32)
    f = np.fft.fft2(small)
    log_amp = np.log(np.abs(f) + 1e-8)
    phase = np.angle(f)
    resid = log_amp - cv2.blur(log_amp, (3, 3))
    sal = np.abs(np.fft.ifft2(np.exp(resid + 1j * phase))) ** 2
    sal = cv2.GaussianBlur(sal, (9, 9), 2.5)
    return sal / (sal.max() + 1e-8)


def composition_score(gray: np.ndarray, faces: list[Face]) -> tuple[float, tuple[float, float]]:
    if faces:
        areas = np.array([f.w * f.h for f in faces])
        cx = float(np.average([f.x + f.w / 2 for f in faces], weights=areas))
        cy = float(np.average([f.y + f.h / 2 for f in faces], weights=areas))
    else:
        sal = saliency_map(gray)
        ys, xs = np.mgrid[0:sal.shape[0], 0:sal.shape[1]]
        tot = sal.sum() + 1e-8
        cx, cy = float((xs * sal).sum() / tot / sal.shape[1]), float((ys * sal).sum() / tot / sal.shape[0])
    # distance to nearest "power point" (thirds) or to the centre, whichever is better
    points = [(1 / 3, 1 / 3), (2 / 3, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 2 / 3), (0.5, 0.45)]
    d = min(np.hypot(cx - px, cy - py) for px, py in points)
    score = _gauss(d, 0, 0.18)
    # faces cut off at the frame edge hurt composition
    for f in faces:
        if f.x < 0.01 or f.y < 0.01 or f.x + f.w > 0.99 or f.y + f.h > 0.99:
            score *= 0.85
    # heads crammed against the top edge
    if faces and min(f.y for f in faces) < 0.03:
        score *= 0.9
    return float(np.clip(score, 0, 1)), (cx, cy)


def face_metrics(faces: list[Face]) -> dict:
    if not faces:
        return {"faces": 0, "eyes_open": None, "smile": None, "face_sharpness": None,
                "closed_eye_faces": 0, "frontal": None}
    weights = np.array([max(f.w * f.h, 1e-4) for f in faces])
    w = weights / weights.sum()
    return {
        "faces": len(faces),
        "eyes_open": float(np.dot(w, [f.eyes_open for f in faces])),
        "min_eyes_open": float(min(f.eyes_open for f in faces)),
        "smile": float(np.dot(w, [f.smile for f in faces])),
        "face_sharpness": float(np.dot(w, [f.sharpness for f in faces])),
        "closed_eye_faces": int(sum(f.eyes_open < 0.35 for f in faces)),
        "frontal": float(np.dot(w, [1 - f.yaw for f in faces])),
        "largest_face": float(weights.max()),
    }


def color_histogram(bgr: np.ndarray) -> list[float]:
    hsv = cv2.cvtColor(cv2.resize(bgr, (64, 64)), cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256]).flatten()
    hist /= hist.sum() + 1e-8
    return [round(float(v), 5) for v in hist]


aesthetic_model = None  # optional callable(bgr) -> 0..1, e.g. an ONNX aesthetic predictor


def analyze(img: Image.Image) -> Analysis:
    bgr = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    faces = detect_faces(bgr)

    # global sharpness on a fixed-size image so resolution does not bias it
    norm = cv2.resize(gray, (800, round(800 * gray.shape[0] / gray.shape[1])), interpolation=cv2.INTER_AREA)
    sharp_global = local_sharpness(norm)
    # sharpest region counts most: a shallow depth of field is not "blur"
    hh, ww = norm.shape
    tiles = [norm[y:y + hh // 4, x:x + ww // 4] for y in range(0, hh - hh // 4 + 1, hh // 4)
             for x in range(0, ww - ww // 4 + 1, ww // 4)]
    sharp_peak = max(local_sharpness(t) for t in tiles)
    fm = face_metrics(faces)
    sharpness = 0.35 * sharp_global + 0.65 * sharp_peak
    if fm["faces"]:
        sharpness = 0.4 * sharpness + 0.6 * fm["face_sharpness"]

    exp = exposure_metrics(gray)
    noise = noise_level(norm)
    contrast = float(np.clip(gray.std() / 64.0, 0, 1))
    colour = colorfulness(bgr)
    comp, centre = composition_score(gray, faces)

    m = {
        "sharpness": sharpness, "sharpness_global": sharp_global, "sharpness_peak": sharp_peak,
        **exp, "noise": noise, "contrast": contrast, "colorfulness": colour,
        "composition": comp, "subject_x": centre[0], "subject_y": centre[1], **fm,
    }

    # ---- technical quality -------------------------------------------------
    blur_score = float(np.clip((sharpness - 0.45) / 0.35, 0, 1))
    quality = (0.45 * blur_score + 0.30 * exp["exposure"] + 0.10 * (1 - noise)
               + 0.15 * _gauss(contrast, 0.75, 0.35))
    if fm["faces"] and fm["closed_eye_faces"] < fm["faces"]:
        quality = 0.75 * quality + 0.25 * fm["eyes_open"]

    # ---- aesthetics ----------------------------------------------------------
    if aesthetic_model is not None:
        aesthetic = float(aesthetic_model(bgr))
    else:
        aesthetic = (0.35 * comp + 0.2 * _gauss(colour, 0.45, 0.3) + 0.15 * _gauss(contrast, 0.75, 0.35)
                     + 0.15 * float(np.clip(exp["dynamic_range"] / 0.8, 0, 1)) + 0.15 * blur_score)
        if fm["faces"]:
            aesthetic = 0.8 * aesthetic + 0.2 * fm["frontal"]

    # ---- moment / emotional value -------------------------------------------
    if fm["faces"]:
        people = min(1.0, 0.55 + 0.1 * fm["faces"])
        # bigger faces = a closer, more personal photo (face width ~15% of frame scores 1.0)
        prominence = float(np.clip(np.sqrt(fm["largest_face"]) / 0.15, 0, 1))
        fm["prominence"] = prominence
        moment = 0.4 * fm["smile"] + 0.2 * fm["eyes_open"] + 0.2 * people + 0.2 * prominence
    else:
        moment = 0.25  # scenery, decor, food: useful context, rarely the best memory

    # A "blink" is someone with eyes closed while others have them open. If every
    # face has closed eyes (a sleeping baby, a prayer) it is likely intentional.
    closed = fm["closed_eye_faces"] if fm["faces"] else 0
    blink = 0 < closed < fm["faces"] if fm["faces"] else False
    if blink:
        moment *= 1 - 0.5 * closed / fm["faces"]

    issues = []
    if blur_score < 0.25:
        issues.append("blurry")
    if exp["brightness"] < 0.18 or exp["shadows_clipped"] > 0.25:
        issues.append("too_dark")
    if exp["brightness"] > 0.85 or exp["highlights_clipped"] > 0.3:
        issues.append("overexposed")
    if blink:
        issues.append("eyes_closed")
    if noise > 0.6:
        issues.append("noisy")

    overall = 0.45 * quality + 0.30 * aesthetic + 0.25 * moment
    if "blurry" in issues:
        overall *= 0.6
    if blink:
        overall *= 1 - 0.35 * closed / fm["faces"]

    m = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()}
    return Analysis(
        metrics=m, faces=faces, quality=round(float(quality), 4), aesthetic=round(float(aesthetic), 4),
        moment=round(float(moment), 4), overall=round(float(np.clip(overall, 0, 1)), 4), issues=issues,
        phash=str(imagehash.phash(img, hash_size=8)), color_hist=color_histogram(bgr),
        center_hist=color_histogram(bgr[bgr.shape[0] // 4: 3 * bgr.shape[0] // 4, bgr.shape[1] // 4: 3 * bgr.shape[1] // 4]),
    )
