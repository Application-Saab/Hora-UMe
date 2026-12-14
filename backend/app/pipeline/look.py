"""The UMe look on the server.

Same maths as the phone's GPU shader (mobile/src/camera/look.ts); both are
checked against shared/ume_look_vectors.json so photos and videos match.

Used for: video frames, night (multi-frame) merges, and any captured photo the
phone could not process itself.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, fields

import numpy as np

LOOK_VERSION = "ume-look-1"
SKIN_CB, SKIN_CR = -0.072, 0.096
SKIN_ANGLE = math.atan2(SKIN_CR, SKIN_CB)


@dataclass
class LookParams:
    wb: list[float] = field(default_factory=lambda: [1.0, 1.0, 1.0])
    exposureEV: float = 0.0
    contrast: float = 0.12
    shadows: float = 0.06
    highlights: float = 0.08
    saturation: float = 1.05
    vibrance: float = 0.15
    skinProtect: float = 1.0
    skinHuePull: float = 0.1
    warmth: float = 1.0
    tint: float = 0.0
    strength: float = 1.0

    @classmethod
    def from_dict(cls, d: dict | None) -> "LookParams":
        """Build from the phone's look parameters, clamped to the same safe ranges."""
        p = cls()
        if not d:
            return p
        for f in fields(cls):
            if f.name in d and d[f.name] is not None:
                setattr(p, f.name, list(map(float, d[f.name]))[:3] if f.name == "wb" else float(d[f.name]))
        p.wb = [float(np.clip(v, 0.7, 1.4)) for v in (p.wb + [1.0, 1.0, 1.0])[:3]]
        p.exposureEV = float(np.clip(p.exposureEV, -1, 1))
        p.contrast = float(np.clip(p.contrast, -0.2, 0.4))
        p.shadows = float(np.clip(p.shadows, 0, 0.4))
        p.highlights = float(np.clip(p.highlights, 0, 0.4))
        p.saturation = float(np.clip(p.saturation, 0.7, 1.3))
        p.vibrance = float(np.clip(p.vibrance, 0, 0.5))
        p.skinProtect = float(np.clip(p.skinProtect, 0, 1))
        p.skinHuePull = float(np.clip(p.skinHuePull, 0, 0.5))
        p.warmth = float(np.clip(p.warmth, -8, 8))
        p.tint = float(np.clip(p.tint, -6, 6))
        p.strength = float(np.clip(p.strength, 0, 1))
        return p


def to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def to_srgb(l: np.ndarray) -> np.ndarray:
    l = np.maximum(l, 0)
    return np.where(l <= 0.0031308, l * 12.92, 1.055 * l ** (1 / 2.4) - 0.055)


def _smoothstep(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def look_rgb(rgb: np.ndarray, p: LookParams) -> np.ndarray:
    """Apply the look to float RGB in 0..1, shape (..., 3). Returns the same shape."""
    rgb = np.clip(rgb.astype(np.float64), 0, 1)
    gain = 2.0 ** p.exposureEV
    lin = to_linear(rgb) * np.asarray(p.wb) * gain

    Y = lin @ np.array([0.2126, 0.7152, 0.0722])
    Yc = Y.copy()
    X = gain * max(p.wb) - 0.8
    if X > 0.2:
        L = X * 0.2 / (X - 0.2)
        hi = Y > 0.8
        x = Y[hi] - 0.8
        Yc[hi] = 0.8 + x / (1 + x / L)
    y = to_srgb(Yc)
    y = y + p.contrast * (y - 0.5) * (1 - np.abs(2 * y - 1))
    y = y + p.shadows * 4 * y * (1 - y) ** 3
    y = y - p.highlights * 4 * y ** 3 * (1 - y)
    y = np.clip(y, 0, 1)
    Yt = to_linear(y)
    lin = lin * (Yt / np.maximum(Y, 1e-5))[..., None]
    m = lin.max(axis=-1)
    t = np.where(m > 1, np.clip((m - 1) / np.maximum(m - Yt, 1e-5), 0, 1), 0)[..., None]
    lin = lin + (Yt[..., None] - lin) * t
    e = to_srgb(np.clip(lin, 0, 1))
    er, eg, eb = e[..., 0], e[..., 1], e[..., 2]

    yy = 0.299 * er + 0.587 * eg + 0.114 * eb
    cb = -0.168736 * er - 0.331264 * eg + 0.5 * eb
    cr = 0.5 * er - 0.418688 * eg - 0.081312 * eb
    chroma = np.sqrt(cb * cb + cr * cr)
    d_ang = SKIN_ANGLE - np.arctan2(cr, cb)
    d_ang = np.where(d_ang > math.pi, d_ang - 2 * math.pi, d_ang)
    d_ang = np.where(d_ang < -math.pi, d_ang + 2 * math.pi, d_ang)
    hue_w = np.clip(1 - (np.abs(d_ang) - 0.3) / 0.2, 0, 1)
    chroma_w = _smoothstep(0.02, 0.05, chroma) * (1 - _smoothstep(0.25, 0.35, chroma))
    skin = np.where(chroma > 0.01, hue_w * chroma_w * _smoothstep(0.08, 0.2, yy) * p.skinProtect, 0.0)
    d_ang = np.where(chroma > 0.01, d_ang, 0.0)

    sat = p.saturation * (1 + p.vibrance * np.clip(1 - chroma / 0.16, 0, 1))
    s = sat + (np.clip(sat, 0.97, 1.03) - sat) * skin
    rot = d_ang * p.skinHuePull * skin
    cs, sn = np.cos(rot), np.sin(rot)
    cb, cr = (cb * cs - cr * sn) * s, (cb * sn + cr * cs) * s
    wf = 1 - 0.5 * skin
    cb = cb - p.warmth * 0.006 * wf
    cr = cr + (p.warmth * 0.003 + p.tint * 0.004) * wf
    out = np.stack([yy + 1.402 * cr, yy - 0.344136 * cb - 0.714136 * cr, yy + 1.772 * cb], axis=-1)
    out = np.clip(out, 0, 1)
    return rgb + (out - rgb) * p.strength


# ---------------------------------------------------------------- fast path for images and video
LUT_SIZE = 65


def build_lut(p: LookParams, size: int = LUT_SIZE) -> np.ndarray:
    """3D lookup table of the look, indexed [r, g, b] -> rgb (float32)."""
    g = np.linspace(0, 1, size)
    r, gg, b = np.meshgrid(g, g, g, indexing="ij")
    return look_rgb(np.stack([r, gg, b], axis=-1), p).astype(np.float32)


def write_cube(lut: np.ndarray, path: str) -> None:
    """Write an Adobe .cube file (red varies fastest), which ffmpeg's lut3d filter reads."""
    n = lut.shape[0]
    with open(path, "w") as f:
        f.write(f"TITLE \"{LOOK_VERSION}\"\nLUT_3D_SIZE {n}\n")
        np.savetxt(f, lut.transpose(2, 1, 0, 3).reshape(-1, 3), fmt="%.6f")


class LookRenderer:
    """Applies the look with ffmpeg's lut3d filter (tetrahedral interpolation, ~30 ms per
    1080p frame). One renderer per image size; reuse it for every frame of a video."""

    def __init__(self, params: LookParams, width: int, height: int):
        import fractions
        import os
        import tempfile

        import av

        fd, self._cube = tempfile.mkstemp(suffix=".cube")
        os.close(fd)
        write_cube(build_lut(params), self._cube)
        self._av = av
        self._graph = av.filter.Graph()
        src = self._graph.add_buffer(width=width, height=height, format="bgr24", time_base=fractions.Fraction(1, 1000))
        lut = self._graph.add("lut3d", f"file={self._cube}:interp=tetrahedral")
        sink = self._graph.add("buffersink")
        src.link_to(lut)
        lut.link_to(sink)
        self._graph.configure()
        self._pts = 0

    def __call__(self, bgr: np.ndarray) -> np.ndarray:
        frame = self._av.VideoFrame.from_ndarray(np.ascontiguousarray(bgr), format="bgr24")
        frame.pts = self._pts
        self._pts += 1
        self._graph.push(frame)
        return self._graph.pull().to_ndarray(format="bgr24")

    def close(self) -> None:
        import os

        try:
            os.unlink(self._cube)
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def apply_look_bgr(bgr: np.ndarray, p: LookParams) -> np.ndarray:
    h, w = bgr.shape[:2]
    with LookRenderer(p, w, h) as render:
        return render(bgr)
