"""Scene understanding for event tags: objects and body poses.

Uses two open-source MediaPipe models (Apache-2.0), both run locally:

* Object detector (EfficientDet-Lite, the 80 COCO classes): finds cakes,
  knives, wine glasses, cups and bottles. Things outside those classes, such
  as balloons or garlands, are not detected.
* Pose landmarker: 33 body points per person, used to score how much each
  person looks like they are dancing (raised and stretched arms, bent knees,
  leaning body, one foot off the floor).

Like faces.py, this only describes what is in a photo. It never identifies
anyone. Results are stored in Photo.metrics["scene"] so they are computed once.
"""
from __future__ import annotations

import math
import os
import threading

import cv2
import numpy as np

from ..config import MODELS_DIR

SCENE_VERSION = 2  # 2: face expressions, jumps, outfit colours, warmth
_local = threading.local()
_state: dict[str, bool] = {}

OBJECT_MODEL = os.environ.get("UME_OBJECT_MODEL", "efficientdet_lite2.tflite")
POSE_MODEL = os.environ.get("UME_POSE_MODEL", "pose_landmarker_full.task")
MAX_POSES = 6

# pose landmark indices (MediaPipe BlazePose topology)
NOSE, L_SH, R_SH, L_EL, R_EL, L_WR, R_WR = 0, 11, 12, 13, 14, 15, 16
L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN = 23, 24, 25, 26, 27, 28


def _make(kind: str):
    """Create (once per thread) a MediaPipe task, or None if its model is missing."""
    obj = getattr(_local, kind, None)
    if obj is not None or _state.get(kind) is False:
        return obj
    name = OBJECT_MODEL if kind == "objects" else POSE_MODEL
    path = MODELS_DIR / name
    if not path.exists():
        _state[kind] = False
        return None
    try:
        from mediapipe.tasks.python import BaseOptions, vision

        if kind == "objects":
            opts = vision.ObjectDetectorOptions(base_options=BaseOptions(model_asset_path=str(path)),
                                                score_threshold=0.25, max_results=30)
            obj = vision.ObjectDetector.create_from_options(opts)
        else:
            opts = vision.PoseLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(path)),
                                                num_poses=MAX_POSES, min_pose_detection_confidence=0.45,
                                                min_pose_presence_confidence=0.45)
            obj = vision.PoseLandmarker.create_from_options(opts)
    except Exception:  # pragma: no cover - depends on platform wheels
        _state[kind] = False
        return None
    setattr(_local, kind, obj)
    _state[kind] = True
    return obj


def available() -> dict[str, bool]:
    return {"objects": (MODELS_DIR / OBJECT_MODEL).exists(), "poses": (MODELS_DIR / POSE_MODEL).exists()}


def _mp_image(bgr: np.ndarray):
    import mediapipe as mp

    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))


def detect_objects(bgr: np.ndarray) -> list[dict]:
    det = _make("objects")
    if det is None:
        return []
    h, w = bgr.shape[:2]
    res = det.detect(_mp_image(bgr))
    out = []
    for d in res.detections:
        c = d.categories[0]
        b = d.bounding_box
        out.append({"label": c.category_name, "score": round(float(c.score), 3),
                    "box": [round(b.origin_x / w, 4), round(b.origin_y / h, 4),
                            round(b.width / w, 4), round(b.height / h, 4)]})
    return out


# ------------------------------------------------------------------ poses
def _angle(a, b, c) -> float:
    """Angle at b (degrees) between b->a and b->c."""
    v1, v2 = np.subtract(a, b), np.subtract(c, b)
    n = np.linalg.norm(v1) * np.linalg.norm(v2)
    if n < 1e-9:
        return 180.0
    return float(np.degrees(np.arccos(np.clip(np.dot(v1, v2) / n, -1, 1))))


def dance_features(pts: np.ndarray, vis: np.ndarray, aspect: float) -> dict | None:
    """Score one body. `pts` are normalised (x, y) landmarks, `vis` their visibility,
    `aspect` = width / height of the image (so x and y distances are comparable)."""
    p = pts.copy()
    p[:, 0] *= aspect
    ok = vis > 0.5
    if not (ok[L_SH] and ok[R_SH]):
        return None
    sh_mid = (p[L_SH] + p[R_SH]) / 2
    sw = float(np.linalg.norm(p[L_SH] - p[R_SH]))
    if ok[L_HIP] and ok[R_HIP]:
        hip_mid = (p[L_HIP] + p[R_HIP]) / 2
        torso = float(np.linalg.norm(sh_mid - hip_mid))
    else:
        hip_mid, torso = None, 0.0
    T = max(torso, sw * 1.6, 1e-3)

    raised, extension, elbows = [], [], []
    for sh, el, wr in ((L_SH, L_EL, L_WR), (R_SH, R_EL, R_WR)):
        if ok[wr]:
            raised.append(float(np.clip((p[sh][1] - p[wr][1]) / (0.6 * T), 0, 1)))
            extension.append(float(np.clip((abs(p[wr][0] - sh_mid[0]) / T - 0.45) / 0.6, 0, 1)))
        if ok[el]:
            elbows.append(float(np.clip((p[sh][1] - p[el][1]) / (0.3 * T) + 0.3, 0, 1)))
    arms_up = max(raised, default=0.0)
    both_up = min(raised) if len(raised) == 2 else 0.0
    arm_ext = max(extension, default=0.0)
    elbow_up = max(elbows, default=0.0)
    asym = 0.0
    if ok[L_WR] and ok[R_WR]:
        asym = float(np.clip(abs(p[L_WR][1] - p[R_WR][1]) / T - 0.15, 0, 0.6) / 0.6)

    lean = 0.0
    if hip_mid is not None:
        v = sh_mid - hip_mid
        lean = float(np.clip((abs(math.degrees(math.atan2(v[0], -v[1]))) - 8) / 22, 0, 1))

    legs = 0.0
    if all(ok[i] for i in (L_HIP, L_KN, L_AN)) or all(ok[i] for i in (R_HIP, R_KN, R_AN)):
        bends = []
        for hip, kn, an in ((L_HIP, L_KN, L_AN), (R_HIP, R_KN, R_AN)):
            if ok[hip] and ok[kn] and ok[an]:
                bends.append(float(np.clip((168 - _angle(p[hip], p[kn], p[an])) / 45, 0, 1)))
        lift = 0.0
        if ok[L_AN] and ok[R_AN]:
            lift = float(np.clip((abs(p[L_AN][1] - p[R_AN][1]) / T - 0.12) / 0.4, 0, 1))
        legs = max(max(bends, default=0.0), lift)
    jump = 0.0
    if all(ok[i] for i in (L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN)):
        # both legs tucked at the same height: typical of a jump caught mid-air
        tuck = min(float(np.clip((150 - _angle(p[h], p[k], p[a])) / 50, 0, 1))
                   for h, k, a in ((L_HIP, L_KN, L_AN), (R_HIP, R_KN, R_AN)))
        level = 1 - float(np.clip(abs(p[L_AN][1] - p[R_AN][1]) / (0.25 * T), 0, 1))
        jump = tuck * level * (0.6 + 0.4 * arms_up)

    score = (0.32 * arms_up + 0.12 * both_up + 0.16 * arm_ext + 0.08 * elbow_up + 0.10 * asym
             + 0.12 * legs + 0.10 * lean)
    # a person with arms down and a straight body is not dancing, whatever else is going on
    if arms_up < 0.15 and arm_ext < 0.15 and legs < 0.3:
        score *= 0.4
    return {"dance": round(float(np.clip(score * 1.25, 0, 1)), 3), "arms_up": round(arms_up, 3),
            "arm_extension": round(arm_ext, 3), "legs": round(legs, 3), "lean": round(lean, 3), "jump": round(jump, 3)}


def _match_face(nose_xy, faces: list[dict]) -> int | None:
    """Index of the detected face that belongs to this body, if any."""
    best, best_d = None, 1e9
    for i, f in enumerate(faces):
        cx, cy = f["x"] + f["w"] / 2, f["y"] + f["h"] / 2
        if f["x"] - 0.3 * f["w"] <= nose_xy[0] <= f["x"] + 1.3 * f["w"] and \
                f["y"] - 0.3 * f["h"] <= nose_xy[1] <= f["y"] + 1.3 * f["h"]:
            d = math.hypot(cx - nose_xy[0], cy - nose_xy[1])
            if d < best_d:
                best, best_d = i, d
    return best


def _pose_from(lm, crop: np.ndarray, roi, W: int, H: int, faces: list[dict]) -> list[dict]:
    rx0, ry0, rx1, ry1 = roi
    cw, ch = rx1 - rx0, ry1 - ry0
    res = lm.detect(_mp_image(crop))
    out = []
    for lms in res.pose_landmarks:
        # landmarks are relative to the crop; map them back to the whole photo
        pts = np.array([[(q.x * cw + rx0) / W, (q.y * ch + ry0) / H] for q in lms], dtype=np.float64)
        vis = np.array([min(getattr(q, "visibility", 1.0) or 0.0, getattr(q, "presence", 1.0) or 1.0)
                        for q in lms])
        seen = pts[vis > 0.5]
        if len(seen) < 6:
            continue
        x0, y0 = np.clip(seen.min(axis=0), 0, 1)
        x1, y1 = np.clip(seen.max(axis=0), 0, 1)
        feats = dance_features(pts, vis, W / H)
        if feats is None:
            continue
        out.append({"box": [round(float(x0), 4), round(float(y0), 4), round(float(x1 - x0), 4), round(float(y1 - y0), 4)],
                    "face": _match_face(pts[NOSE], faces) if vis[NOSE] > 0.3 else None, **feats})
    return out


def _overlap(a, b) -> float:
    ax1, ay1, bx1, by1 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw, ih = max(0.0, min(ax1, bx1) - max(a[0], b[0])), max(0.0, min(ay1, by1) - max(a[1], b[1]))
    small = min(a[2] * a[3], b[2] * b[3])
    return iw * ih / small if small > 0 else 0.0


def detect_poses(bgr: np.ndarray, faces: list[dict], objects: list[dict] | None = None) -> list[dict]:
    """Body poses. The pose model's own detector misses people in crowds, so each
    person the object detector found is also looked at on its own."""
    lm = _make("poses")
    if lm is None:
        return []
    H, W = bgr.shape[:2]
    poses = _pose_from(lm, bgr, (0, 0, W, H), W, H, faces)
    people = sorted((o for o in (objects or []) if o["label"] == "person" and o["score"] >= 0.4
                     and o["box"][3] >= 0.25), key=lambda o: -o["box"][2] * o["box"][3])[:MAX_POSES]
    for o in people:
        if any(_overlap(o["box"], p["box"]) > 0.6 for p in poses):
            continue
        x, y, w, h = o["box"]
        pad = 0.12
        roi = (int(max(0, x - pad * w) * W), int(max(0, y - pad * h) * H),
               int(min(1, x + w * (1 + pad)) * W), int(min(1, y + h * (1 + pad)) * H))
        crop = bgr[roi[1]:roi[3], roi[0]:roi[2]]
        if crop.shape[0] < 64 or crop.shape[1] < 32:
            continue
        found = _pose_from(lm, crop, roi, W, H, faces)
        if found:  # the biggest body in the crop is the person we asked about
            poses.append(max(found, key=lambda p: p["box"][2] * p["box"][3]))
    return poses


HUE_BINS = 12  # 30 degrees each; -1 = black, white or grey


def outfit_colours(bgr: np.ndarray, objects: list[dict]) -> list[int]:
    """Main colour of each person's clothes (the torso part of their box), as a hue bin."""
    H, W = bgr.shape[:2]
    out = []
    for o in objects:
        if o["label"] != "person" or o["score"] < 0.45 or o["box"][3] < 0.2:
            continue
        x, y, w, h = o["box"]
        crop = bgr[int((y + 0.3 * h) * H):int((y + 0.7 * h) * H), int((x + 0.25 * w) * W):int((x + 0.75 * w) * W)]
        if crop.size < 300:
            continue
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(np.float32)
        colourful = hsv[(hsv[:, 1] > 70) & (hsv[:, 2] > 50)]
        if len(colourful) < 0.3 * len(hsv):
            out.append(-1)
            continue
        hist = np.bincount((colourful[:, 0] * 2 / (360 / HUE_BINS)).astype(int) % HUE_BINS, minlength=HUE_BINS)
        out.append(int(hist.argmax()))
    return out


def warmth(bgr: np.ndarray) -> float:
    """-1 (blue light) to 1 (orange light), from the mean colour."""
    b, g, r = (float(c) for c in cv2.mean(cv2.resize(bgr, (64, 64)))[:3])
    return round(float(np.clip((r - b) / 128.0, -1, 1)), 3)


def analyze_scene(bgr: np.ndarray, faces: list[dict]) -> dict:
    """Objects, poses, outfit colours and light warmth for one photo (analysis-size BGR image)."""
    objects = detect_objects(bgr)
    return {"v": SCENE_VERSION, "objects": objects, "poses": detect_poses(bgr, faces, objects),
            "outfits": outfit_colours(bgr, objects), "warmth": warmth(bgr)}
