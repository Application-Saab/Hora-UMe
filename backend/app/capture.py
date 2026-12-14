"""Photos and bursts that arrive from the UMe camera (Phase 4).

The phone sends each capture with a small JSON description: which phone and
correction profile, the light it measured, the settings it chose and the exact
UMe look parameters. The server uses it to:
  - finish anything the phone couldn't do itself (apply the look when the GPU
    step failed, merge night bursts, blur the background for portraits)
  - learn per-phone corrections from real events (see calibration.py)
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import cv2
import numpy as np
from PIL import Image

from . import imageio
from .pipeline.look import LookParams, apply_look_bgr
from .pipeline.night import merge_burst
from .pipeline.portrait import portrait_blur

MAX_CAPTURE_JSON = 16_000


class CaptureError(ValueError):
    pass


def parse_capture(raw: str | None) -> dict | None:
    if not raw:
        return None
    if len(raw) > MAX_CAPTURE_JSON:
        raise CaptureError("capture metadata too large")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CaptureError(f"capture metadata is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise CaptureError("capture metadata must be an object")
    return data


def captured_at(capture: dict | None) -> datetime | None:
    raw = (capture or {}).get("captured_at")
    if not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def colour_stats(img: Image.Image) -> dict:
    """Small set of numbers used to compare phones shooting the same event:
    mid-tone brightness, colour cast of near-neutral areas, and overall colourfulness."""
    small = imageio.fit(img, 320)
    rgb = np.asarray(small, dtype=np.float32) / 255.0
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    Y = lin @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    lab = cv2.cvtColor((rgb * 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
    a, b, L = lab[..., 1] - 128, lab[..., 2] - 128, lab[..., 0]
    chroma = np.sqrt(a * a + b * b)
    neutral = (chroma < 14) & (L > 50) & (L < 235)
    return {
        "y_median": round(float(np.median(Y)), 5),
        "neutral_a": round(float(a[neutral].mean()), 3) if neutral.mean() > 0.03 else None,
        "neutral_b": round(float(b[neutral].mean()), 3) if neutral.mean() > 0.03 else None,
        "chroma": round(float(chroma.mean()), 3),
    }


def finish_photo(data: bytes, capture: dict | None) -> tuple[bytes, dict | None, Image.Image]:
    """Apply server-side steps a UMe capture still needs. Returns (bytes to store, capture, image)."""
    img = imageio.open_image(data)
    if not capture or capture.get("source") != "ume-camera":
        return data, capture, img
    capture = dict(capture)
    changed = False
    bgr = None
    if capture.get("look_applied") is False and capture.get("look"):
        bgr = apply_look_bgr(imageio.pil_to_bgr(img), LookParams.from_dict(capture["look"]))
        capture["look_applied"] = "server"
        changed = True
    if capture.get("portrait"):
        bgr = bgr if bgr is not None else imageio.pil_to_bgr(img)
        bgr, info = portrait_blur(bgr)
        capture["portrait_result"] = info
        changed = changed or info.get("applied", False)
    if changed and bgr is not None:
        img = imageio.bgr_to_pil(bgr)
        data = imageio.jpeg_bytes(img, 95)
    capture["stats"] = colour_stats(img)
    return data, capture, img


def merge_night(frames: list[bytes], capture: dict | None) -> tuple[bytes, dict, Image.Image]:
    imgs = [imageio.pil_to_bgr(imageio.open_image(f)) for f in frames]
    merged, info = merge_burst(imgs)
    capture = dict(capture or {})
    capture["night"] = info
    look = capture.get("look")
    if look is not None and capture.get("look_applied") is not True:
        merged = apply_look_bgr(merged, LookParams.from_dict(look))
        capture["look_applied"] = "server"
    if capture.get("portrait"):
        merged, pinfo = portrait_blur(merged)
        capture["portrait_result"] = pinfo
    img = imageio.bgr_to_pil(merged)
    capture["stats"] = colour_stats(img)
    return imageio.jpeg_bytes(img, 95), capture, img
