"""UMe video processing.

Two passes over the clip:

Pass 1 (analysis, on a small copy of each frame)
  - camera motion between frames (feature tracking), to measure and remove shake
  - brightness and colour of each frame, to find flicker and white-balance drift
  - faces every half second (detection only, no identification), and a
    "best moment" score used to choose the thumbnail

Pass 2 (render)
  - stabilisation: the camera path is smoothed and each frame is shifted and
    slightly zoomed to follow the smooth path. Skipped when the phone already
    stabilised the clip well (most modern phones do).
  - exposure and colour consistency: sudden brightness jumps and colour drift
    are evened out toward a smooth version of the clip's own levels
  - the UMe look (same as photos), via ffmpeg's lut3d filter
  - H.264 MP4 with the original audio copied across

All open source: OpenCV (Apache-2.0), PyAV/FFmpeg. Note: the H.264 encoder in
PyAV's wheels is libx264 (GPL). That is fine for running on UMe's own servers;
if the server software is ever shipped to customers, switch to a hardware or
OpenH264 encoder.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

import av
import cv2
import numpy as np

from .faces import detect_faces
from .look import LookParams, LookRenderer, to_linear, to_srgb

log = logging.getLogger(__name__)

ANALYSIS_WIDTH = 480
SHAKE_THRESHOLD = 0.0025  # residual shake (fraction of frame width) below which we leave the clip alone
MAX_ZOOM = 1.12


@dataclass
class Analysis:
    fps: float
    width: int
    height: int
    rotation: int
    n: int = 0
    motion: list[tuple[float, float, float]] = field(default_factory=list)  # dx, dy, da per frame (analysis scale)
    rgb_means: list[tuple[float, float, float]] = field(default_factory=list)  # linear-light channel means
    sharpness: list[float] = field(default_factory=list)
    faces: dict[int, list] = field(default_factory=dict)


def _rotate(img: np.ndarray, rotation: int) -> np.ndarray:
    k = (rotation // 90) % 4
    return np.ascontiguousarray(np.rot90(img, k)) if k else img


def _rotation_of(frame: av.VideoFrame) -> int:
    try:
        return int(round((frame.rotation or 0) / 90.0)) * 90 % 360
    except Exception:
        return 0


def analyse(path: str, faces_every_s: float = 0.5, with_faces: bool = True) -> Analysis:
    with av.open(path) as c:
        vs = c.streams.video[0]
        vs.codec_context.thread_type = "AUTO"
        fps = float(vs.average_rate or vs.guessed_rate or 30)
        a: Analysis | None = None
        prev = None
        face_step = max(1, round(fps * faces_every_s))
        for i, frame in enumerate(c.decode(vs)):
            if a is None:
                rot = _rotation_of(frame)
                w, h = (frame.width, frame.height) if rot % 180 == 0 else (frame.height, frame.width)
                a = Analysis(fps=fps, width=w, height=h, rotation=rot)
            bgr = _rotate(frame.to_ndarray(format="bgr24"), a.rotation)
            s = ANALYSIS_WIDTH / bgr.shape[1]
            small = cv2.resize(bgr, (ANALYSIS_WIDTH, max(2, round(bgr.shape[0] * s))), interpolation=cv2.INTER_AREA)
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            a.motion.append(_motion(prev, gray))
            prev = gray
            lin = to_linear(small[..., ::-1].reshape(-1, 3) / 255.0)
            a.rgb_means.append(tuple(float(v) for v in lin.mean(axis=0)))
            a.sharpness.append(float(cv2.Laplacian(gray, cv2.CV_32F).var()))
            if with_faces and i % face_step == 0:
                fs = 640 / max(bgr.shape[:2])
                face_img = cv2.resize(bgr, (round(bgr.shape[1] * fs), round(bgr.shape[0] * fs)), interpolation=cv2.INTER_AREA) if fs < 1 else bgr
                try:
                    a.faces[i] = detect_faces(face_img)
                except Exception:  # face model missing: carry on without faces
                    a.faces[i] = []
            a.n += 1
    if a is None:
        raise ValueError("video has no frames")
    return a


def _motion(prev: np.ndarray | None, gray: np.ndarray) -> tuple[float, float, float]:
    if prev is None:
        return 0.0, 0.0, 0.0
    pts = cv2.goodFeaturesToTrack(prev, maxCorners=200, qualityLevel=0.01, minDistance=20, blockSize=3)
    if pts is None or len(pts) < 8:
        return 0.0, 0.0, 0.0
    nxt, status, _ = cv2.calcOpticalFlowPyrLK(prev, gray, pts, None)
    ok = status.reshape(-1) == 1
    if ok.sum() < 8:
        return 0.0, 0.0, 0.0
    m, _ = cv2.estimateAffinePartial2D(pts[ok], nxt[ok])
    if m is None:
        return 0.0, 0.0, 0.0
    return float(m[0, 2]), float(m[1, 2]), float(math.atan2(m[1, 0], m[0, 0]))


def _smooth(x: np.ndarray, sigma: float) -> np.ndarray:
    """Gaussian smoothing along time. Ends are padded by point reflection, which keeps
    steady trends (a smooth pan, a slow fade) intact right up to the first and last frame."""
    if sigma <= 0 or len(x) < 3:
        return x.copy()
    r = min(int(math.ceil(sigma * 3)), len(x) - 1)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    pad = np.pad(x, [(r, r)] + [(0, 0)] * (x.ndim - 1), mode="reflect", reflect_type="odd")
    if x.ndim == 1:
        return np.convolve(pad, k, mode="valid")
    return np.stack([np.convolve(pad[:, j], k, mode="valid") for j in range(x.shape[1])], axis=1)


@dataclass
class Plan:
    stabilise: bool
    shake_before: float
    shake_after: float
    zoom: float
    corrections: np.ndarray  # per frame dx, dy, da (full-resolution pixels / radians)
    gains: np.ndarray  # per frame linear-light RGB gains
    flicker_before: float
    flicker_after: float
    colour_drift_before: float
    colour_drift_after: float
    thumb_index: int


def plan(a: Analysis) -> Plan:
    n = a.n
    motion = np.array(a.motion, dtype=np.float64).reshape(n, 3)
    traj = np.cumsum(motion, axis=0)
    smooth = _smooth(traj, sigma=max(2.0, a.fps * 0.5))
    resid = traj - smooth
    shake = float(np.sqrt((resid[:, :2] ** 2).sum(axis=1).mean()) / ANALYSIS_WIDTH) if n > 1 else 0.0
    scale = a.width / ANALYSIS_WIDTH
    stabilise = shake > SHAKE_THRESHOLD and n > 5
    corr = np.zeros((n, 3))
    zoom = 1.0
    if stabilise:
        corr = -resid.copy()
        corr[:, :2] *= scale
        need = np.percentile(np.abs(corr[:, :2]), 95, axis=0)
        zoom = float(np.clip(1 + 2 * max(need[0] / a.width, need[1] / a.height) + 0.01, 1.02, MAX_ZOOM))
        # If the shake is bigger than the crop we allow, damp the correction to fit.
        limit = np.array([(zoom - 1) / 2 * a.width, (zoom - 1) / 2 * a.height])
        corr[:, :2] = np.clip(corr[:, :2], -limit, limit)

    # Exposure and colour consistency: follow a smooth version of the clip's own levels.
    rgb = np.maximum(np.array(a.rgb_means).reshape(n, 3), 1e-4)
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722])
    log_l = np.log(lum)
    target_l = _smooth(log_l, sigma=max(2.0, a.fps * 0.75))
    ratios = np.log(rgb / lum[:, None])
    target_r = _smooth(ratios, sigma=max(2.0, a.fps * 1.5))
    log_gain = (target_l - log_l)[:, None] + (target_r - ratios)
    gains = np.exp(np.clip(log_gain, math.log(0.8), math.log(1.25)))

    def flicker(x):
        return float(np.std(np.diff(x))) if len(x) > 2 else 0.0

    after_l = log_l + np.log(gains @ np.array([0.2126, 0.7152, 0.0722]))
    drift_before = float(np.abs(ratios - ratios.mean(axis=0)).max()) if n else 0.0
    after_r = ratios + np.log(gains) - np.log(gains @ np.array([0.2126, 0.7152, 0.0722]))[:, None]
    drift_after = float(np.abs(after_r - after_r.mean(axis=0)).max()) if n else 0.0

    # Residual shake after correction (what's left when a correction had to be capped).
    resid_after = resid[:, :2] + corr[:, :2] / scale
    shake_after = float(np.sqrt((resid_after ** 2).sum(axis=1).mean()) / ANALYSIS_WIDTH) if n > 1 else 0.0

    return Plan(stabilise=stabilise, shake_before=round(shake, 5), shake_after=round(shake_after, 5),
                zoom=zoom, corrections=corr, gains=gains,
                flicker_before=round(flicker(log_l), 5), flicker_after=round(flicker(after_l), 5),
                colour_drift_before=round(drift_before, 4), colour_drift_after=round(drift_after, 4),
                thumb_index=choose_thumbnail(a))


def choose_thumbnail(a: Analysis) -> int:
    """Best moment: sharp, well exposed, faces with open eyes and smiles; avoids the first/last 0.3 s."""
    n = a.n
    margin = min(int(a.fps * 0.3), n // 4)
    candidates = list(a.faces.keys()) or list(range(0, n, max(1, int(a.fps // 2))))
    candidates = [i for i in candidates if margin <= i < n - margin] or [n // 2]
    sharp = np.array(a.sharpness)
    s_norm = sharp / (np.percentile(sharp, 90) + 1e-6)
    rgb = np.array(a.rgb_means)
    best, best_score = candidates[0], -1e9
    for i in candidates:
        y = float(to_srgb(np.array(rgb[i] @ np.array([0.2126, 0.7152, 0.0722]))))
        exposure = 1 - min(1.0, abs(y - 0.48) / 0.4)
        faces = a.faces.get(i, [])
        face_score = 0.0
        if faces:
            face_score = 0.5 + 0.3 * float(np.mean([f.eyes_open for f in faces])) + 0.2 * float(np.mean([f.smile for f in faces]))
        score = 0.4 * min(1.0, float(s_norm[i])) + 0.25 * exposure + 0.35 * face_score
        if score > best_score:
            best, best_score = i, score
    return best


def _gain_lut(g: np.ndarray) -> np.ndarray:
    """Per-channel 8-bit LUT (BGR order) applying linear-light gains to sRGB values."""
    v = np.arange(256) / 255.0
    chans = [np.clip(to_srgb(np.clip(to_linear(v) * gc, 0, 1)) * 255 + 0.5, 0, 255) for gc in g[::-1]]
    return np.stack(chans, axis=-1).astype(np.uint8).reshape(1, 256, 3)


def render(path: str, out_path: str, thumb_path: str | None, a: Analysis, p: Plan, look: LookParams | None,
           crf: int = 20) -> dict:
    w, h = a.width - a.width % 2, a.height - a.height % 2
    with av.open(path) as src, av.open(out_path, "w", format="mp4", options={"movflags": "+faststart"}) as dst:
        vin = src.streams.video[0]
        vin.codec_context.thread_type = "AUTO"
        ain = src.streams.audio[0] if src.streams.audio else None
        rate = vin.average_rate or vin.guessed_rate or 30
        vout = dst.add_stream("libx264", rate=rate)
        vout.codec_context.width, vout.codec_context.height, vout.codec_context.pix_fmt = w, h, "yuv420p"
        vout.codec_context.options = {"crf": str(crf), "preset": "veryfast"}
        vout.codec_context.time_base = vin.time_base
        aout = None
        if ain is not None:
            try:
                aout = dst.add_stream_from_template(ain)
            except Exception:
                log.warning("could not copy audio stream; video will be silent")
        renderer = LookRenderer(look, w, h) if look is not None else None
        centre = (a.width / 2, a.height / 2)
        i = 0
        first_pts = None
        try:
            for packet in src.demux(*(s for s in (vin, ain) if s is not None)):
                if packet.stream is ain:
                    if aout is not None and packet.dts is not None:
                        packet.stream = aout
                        dst.mux(packet)
                    continue
                for frame in packet.decode():
                    if i >= a.n:
                        break
                    bgr = _rotate(frame.to_ndarray(format="bgr24"), a.rotation)
                    if p.stabilise:
                        dx, dy, da = p.corrections[i]
                        m = cv2.getRotationMatrix2D(centre, math.degrees(da), p.zoom)
                        m[0, 2] += dx
                        m[1, 2] += dy
                        bgr = cv2.warpAffine(bgr, m, (a.width, a.height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
                    if not np.allclose(p.gains[i], 1, atol=0.004):
                        bgr = cv2.LUT(bgr, _gain_lut(p.gains[i]))
                    bgr = np.ascontiguousarray(bgr[:h, :w])
                    if renderer is not None:
                        bgr = renderer(bgr)
                    if thumb_path and i == p.thumb_index:
                        s = min(1.0, 1280 / max(w, h))
                        t = cv2.resize(bgr, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else bgr
                        cv2.imwrite(thumb_path, t, [cv2.IMWRITE_JPEG_QUALITY, 88])
                    out = av.VideoFrame.from_ndarray(bgr, format="bgr24")
                    if frame.pts is not None:
                        first_pts = frame.pts if first_pts is None else first_pts
                        out.pts = frame.pts - first_pts
                    else:
                        out.pts = i
                    out.time_base = vin.time_base
                    for pkt in vout.encode(out):
                        dst.mux(pkt)
                    i += 1
            for pkt in vout.encode():
                dst.mux(pkt)
        finally:
            if renderer is not None:
                renderer.close()
    return {"frames": i, "width": w, "height": h}


def faces_summary(a: Analysis) -> dict:
    timeline = [
        {"t": round(i / a.fps, 2), "count": len(fs), "boxes": [[round(f.x, 3), round(f.y, 3), round(f.w, 3), round(f.h, 3)] for f in fs]}
        for i, fs in sorted(a.faces.items())
    ]
    with_faces = [e for e in timeline if e["count"]]
    step = (timeline[1]["t"] - timeline[0]["t"]) if len(timeline) > 1 else 0.5
    return {
        "max_faces": max((e["count"] for e in timeline), default=0),
        "seconds_with_faces": round(len(with_faces) * step, 1),
        "first_face_at": with_faces[0]["t"] if with_faces else None,
        "timeline": timeline,
    }


def process_video(path: str, out_path: str, thumb_path: str, look: LookParams | None) -> dict:
    """Full pipeline. Returns metrics for the database (JSON-safe)."""
    a = analyse(path)
    p = plan(a)
    r = render(path, out_path, thumb_path, a, p, look)
    return {
        "duration": round(a.n / a.fps, 2), "fps": round(a.fps, 2), "frames": r["frames"],
        "width": r["width"], "height": r["height"], "rotation": a.rotation,
        "stabilised": p.stabilise, "stabilisation_zoom": round(p.zoom, 3),
        "shake_before": p.shake_before, "shake_after": p.shake_after,
        "flicker_before": p.flicker_before, "flicker_after": p.flicker_after,
        "colour_drift_before": p.colour_drift_before, "colour_drift_after": p.colour_drift_after,
        "thumbnail_time": round(p.thumb_index / a.fps, 2),
        "look": look is not None,
        "faces": faces_summary(a),
    }
