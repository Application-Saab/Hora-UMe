"""Automatic photo editing: correction + one of four UMe looks.

Pipeline (all classic image processing, runs on CPU, no paid APIs):
  1. Auto white balance (gray-world, clamped so warm scenes stay warm)
  2. Auto exposure (gamma toward a target mid-tone) + gentle local contrast (CLAHE)
  3. Noise reduction when the photo is noisy
  4. Style grade: tone curve, saturation/vibrance, warmth, split toning, vignette
  5. Skin-tone protection: skin keeps natural hue and saturation
  6. Selective background enhancement (via person segmentation when available)
  7. Sharpening (unsharp mask), stronger on detail than on skin
Intensity blends the original (0) with the full edit (1).
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

import cv2
import numpy as np

from ..config import MODELS_DIR


@dataclass(frozen=True)
class Style:
    key: str
    name: str
    description: str
    exposure: float  # target mid-tone shift
    contrast: float  # S-curve strength
    saturation: float  # multiplier on chroma (non-skin)
    vibrance: float  # boost for muted colours
    warmth: float  # +warm / -cool in LAB b-channel units
    tint: float  # +magenta / -green
    shadows_lift: float  # matte / fade amount for blacks
    highlight_rolloff: float
    split_shadows: tuple[float, float]  # (a, b) offset in shadows
    split_highlights: tuple[float, float]
    vignette: float
    clarity: float
    glow: float
    background_pop: float


STYLES: dict[str, Style] = {
    s.key: s
    for s in [
        Style("natural_premium", "Natural Premium", "True-to-life colour with polished light and clean detail.",
              exposure=0.02, contrast=0.18, saturation=1.04, vibrance=0.15, warmth=1.0, tint=0.0,
              shadows_lift=0.0, highlight_rolloff=0.25, split_shadows=(0, 0), split_highlights=(0, 0),
              vignette=0.08, clarity=0.25, glow=0.0, background_pop=0.08),
        Style("bright_celebration", "Bright Celebration", "Airy, bright and colourful for parties and festivities.",
              exposure=0.07, contrast=0.14, saturation=1.14, vibrance=0.3, warmth=2.0, tint=1.0,
              shadows_lift=0.04, highlight_rolloff=0.35, split_shadows=(0, 0), split_highlights=(1.0, 2.0),
              vignette=0.0, clarity=0.2, glow=0.08, background_pop=0.18),
        Style("cinematic", "Cinematic", "Moody film look with teal shadows, warm skin and deep contrast.",
              exposure=-0.02, contrast=0.32, saturation=0.9, vibrance=0.05, warmth=1.5, tint=0.0,
              shadows_lift=0.06, highlight_rolloff=0.45, split_shadows=(-4.0, -6.0), split_highlights=(3.0, 7.0),
              vignette=0.22, clarity=0.35, glow=0.0, background_pop=0.0),
        Style("warm_family", "Warm Family", "Soft, golden tones that feel cosy and nostalgic.",
              exposure=0.04, contrast=0.1, saturation=1.0, vibrance=0.12, warmth=6.0, tint=1.5,
              shadows_lift=0.05, highlight_rolloff=0.4, split_shadows=(1.0, 2.0), split_highlights=(2.0, 6.0),
              vignette=0.12, clarity=0.1, glow=0.12, background_pop=0.05),
    ]
}

_local = threading.local()


def _segmenter():
    seg = getattr(_local, "seg", None)
    if seg is not None or getattr(_local, "seg_failed", False):
        return seg
    path = MODELS_DIR / "selfie_segmenter.tflite"
    try:
        from mediapipe.tasks.python import BaseOptions, vision

        opts = vision.ImageSegmenterOptions(base_options=BaseOptions(model_asset_path=str(path)),
                                            output_confidence_masks=True)
        _local.seg = vision.ImageSegmenter.create_from_options(opts)
    except Exception:
        _local.seg_failed = True
        return None
    return _local.seg


def person_mask(bgr: np.ndarray) -> np.ndarray | None:
    seg = _segmenter()
    if seg is None:
        return None
    import mediapipe as mp

    h, w = bgr.shape[:2]
    small = cv2.resize(bgr, (256, max(1, round(256 * h / w))), interpolation=cv2.INTER_AREA)
    rgb = np.ascontiguousarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
    res = seg.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
    if not res.confidence_masks:
        return None
    mask = res.confidence_masks[0].numpy_view().astype(np.float32)
    mask = cv2.resize(mask, (w, h), interpolation=cv2.INTER_LINEAR)
    return cv2.GaussianBlur(mask, (0, 0), max(1.0, w / 300))


def skin_mask(bgr: np.ndarray) -> np.ndarray:
    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
    cr, cb = ycrcb[..., 1].astype(np.float32), ycrcb[..., 2].astype(np.float32)
    # soft elliptical skin cluster in CrCb (works across skin tones; luminance excluded)
    d = ((cr - 152) / 18) ** 2 + ((cb - 109) / 16) ** 2
    m = np.clip(1.5 - d, 0, 1)
    return cv2.GaussianBlur(m, (0, 0), max(1.0, bgr.shape[1] / 400))


def auto_white_balance(lab: np.ndarray, strength: float = 0.5) -> np.ndarray:
    """Gray-world correction on near-neutral pixels only, so strongly coloured
    scenes (red curtains, sunsets) aren't mistaken for a colour cast."""
    a, b = lab[..., 1] - 128, lab[..., 2] - 128
    L = lab[..., 0]
    neutral = (np.sqrt(a ** 2 + b ** 2) < 18) & (L > 40) & (L < 235)
    if neutral.mean() < 0.05:
        return lab
    a_mean, b_mean = float(a[neutral].mean()), float(b[neutral].mean())
    # keep part of the scene's cast: candle-lit rooms should stay warm
    lab[..., 1] -= np.clip(a_mean, -8, 8) * strength
    lab[..., 2] -= np.clip(b_mean, -10, 10) * strength * 0.8
    return lab


def auto_exposure(L: np.ndarray, shift: float) -> np.ndarray:
    """Correct exposure only when the photo is clearly dark or bright; well-exposed
    (e.g. professional) photos are left alone apart from the style's own shift."""
    l = L / 255.0
    med = float(np.clip(np.median(l), 0.05, 0.95))
    lo, hi = 0.4, 0.62
    target = med if lo <= med <= hi else med + 0.65 * ((lo if med < lo else hi) - med)
    target = float(np.clip(target + shift, 0.25, 0.7))
    gamma = np.clip(np.log(target) / np.log(med), 0.6, 1.6)
    return np.power(l, gamma) * 255.0


def tone_curve(L: np.ndarray, contrast: float, lift: float, rolloff: float) -> np.ndarray:
    x = L / 255.0
    s = x + contrast * (x - 0.5) * (1 - np.abs(2 * x - 1))  # smooth S-curve
    s = lift + s * (1 - lift)  # matte blacks
    hi = np.clip((s - 0.8) / 0.2, 0, 1)  # soft highlight shoulder
    s = s - rolloff * 0.08 * hi ** 2
    return np.clip(s, 0, 1) * 255.0


def edit(bgr: np.ndarray, style_key: str = "natural_premium", intensity: float = 0.8,
         metrics: dict | None = None) -> np.ndarray:
    style = STYLES.get(style_key, STYLES["natural_premium"])
    intensity = float(np.clip(intensity, 0.0, 1.0))
    metrics = metrics or {}
    src = bgr
    h, w = src.shape[:2]
    work = src

    noise = metrics.get("noise")
    if noise is None:
        from .analysis import noise_level

        noise = noise_level(cv2.cvtColor(cv2.resize(src, (800, round(800 * h / w))), cv2.COLOR_BGR2GRAY))
    if noise > 0.3:
        hval = float(np.clip(3 + 10 * (noise - 0.3), 3, 9))
        work = cv2.fastNlMeansDenoisingColored(work, None, hval, hval * 0.8, 5, 15)

    skin = skin_mask(work)
    person = person_mask(work) if style.background_pop > 0 else None

    lab = cv2.cvtColor(work, cv2.COLOR_BGR2LAB).astype(np.float32)
    lab = auto_white_balance(lab)

    # local contrast on luminance
    L8 = np.clip(lab[..., 0], 0, 255).astype(np.uint8)
    clahe = cv2.createCLAHE(clipLimit=1.6 + style.clarity, tileGridSize=(8, 8))
    L = 0.65 * lab[..., 0] + 0.35 * clahe.apply(L8).astype(np.float32)
    L = auto_exposure(L, style.exposure)
    L = tone_curve(L, style.contrast, style.shadows_lift, style.highlight_rolloff)
    if style.glow > 0:
        blur = cv2.GaussianBlur(L, (0, 0), max(2.0, w / 120))
        L = L + style.glow * np.clip(blur - L, 0, None) + style.glow * 0.35 * (blur - L)
    lab[..., 0] = L

    a = lab[..., 1] - 128
    b = lab[..., 2] - 128
    chroma = np.sqrt(a ** 2 + b ** 2)
    vib = 1 + style.vibrance * np.clip(1 - chroma / 40, 0, 1)
    sat = style.saturation * vib
    if person is not None and style.background_pop > 0:
        sat = sat * (1 + style.background_pop * (1 - person))
    # skin keeps a near-natural saturation: at most a slight boost, never a big change
    skin_sat = np.clip(sat, 0.95, 1.05)
    sat = skin * skin_sat + (1 - skin) * sat
    a, b = a * sat, b * sat

    # warmth / tint (lighter on skin to keep tones natural)
    wf = 1 - 0.4 * skin
    b = b + style.warmth * wf
    a = a + style.tint * wf
    # split toning by luminance
    lum = L / 255.0
    sh = np.clip(1 - lum * 2, 0, 1)
    hl = np.clip(lum * 2 - 1, 0, 1)
    a = a + style.split_shadows[0] * sh + style.split_highlights[0] * hl
    b = b + style.split_shadows[1] * sh * (1 - 0.6 * skin) + style.split_highlights[1] * hl

    lab[..., 1] = a + 128
    lab[..., 2] = b + 128
    out = cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR).astype(np.float32)

    if style.vignette > 0:
        yy, xx = np.ogrid[:h, :w]
        r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2) / np.sqrt(2)
        vig = 1 - style.vignette * np.clip((r - 0.45) / 0.55, 0, 1) ** 2
        out *= vig[..., None]

    # sharpen: unsharp mask, half strength on skin
    radius = max(0.8, w / 1500)
    blur = cv2.GaussianBlur(out, (0, 0), radius)
    amount = (0.45 + 0.4 * style.clarity) * (1 - 0.5 * skin)[..., None]
    out = out + amount * (out - blur)

    out = np.clip(out, 0, 255)
    if intensity < 1:
        out = src.astype(np.float32) * (1 - intensity) + out * intensity
    return out.astype(np.uint8)


def composition_crop(bgr: np.ndarray, metrics: dict, max_crop: float = 0.12) -> np.ndarray:
    """Gentle crop that moves the subject toward a stronger position.

    Never crops more than `max_crop` of either side and never cuts faces.
    """
    h, w = bgr.shape[:2]
    cx, cy = metrics.get("subject_x"), metrics.get("subject_y")
    if cx is None or cy is None:
        return bgr
    scale = 1 - max_crop
    cw, ch = int(w * scale), int(h * scale)
    tx = min((1 / 3, 0.5, 2 / 3), key=lambda t: abs(t - cx))
    ty = min((1 / 3, 0.45, 2 / 3), key=lambda t: abs(t - cy))
    x0 = int(np.clip(cx * w - tx * cw, 0, w - cw))
    y0 = int(np.clip(cy * h - ty * ch, 0, h - ch))
    return bgr[y0:y0 + ch, x0:x0 + cw]
