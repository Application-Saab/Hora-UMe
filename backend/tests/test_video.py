import fractions
import math

import av
import cv2
import numpy as np

from app.pipeline import video
from app.pipeline.look import LookParams
from tests.helpers import scene


def make_clip(path, n=60, fps=30, shake=6.0, flicker=True, audio=True, seed=3):
    """Synthetic handheld clip: a detailed scene with random jitter, brightness flicker and a tone."""
    rng = np.random.default_rng(seed)
    base = scene(seed, 760, 520)
    w, h = 640, 360
    with av.open(str(path), "w", format="mp4") as c:
        vs = c.add_stream("libx264", rate=fps)
        vs.codec_context.width, vs.codec_context.height, vs.codec_context.pix_fmt = w, h, "yuv420p"
        a_s = c.add_stream("aac", rate=44100) if audio else None
        if a_s is not None:
            a_s.codec_context.layout = "mono"
        for i in range(n):
            dx, dy = rng.normal(0, shake, 2) + (i * 0.8, 0)  # slow pan + shake
            m = np.float32([[1, 0, -40 - dx], [0, 1, -60 - dy]])
            img = cv2.warpAffine(base, m, (w, h), borderMode=cv2.BORDER_REFLECT)
            if flicker and i % 7 == 3:
                img = np.clip(img.astype(np.float32) * 1.25, 0, 255).astype(np.uint8)
            f = av.VideoFrame.from_ndarray(img, format="bgr24")
            f.pts = i
            f.time_base = fractions.Fraction(1, fps)
            for p in vs.encode(f):
                c.mux(p)
        for p in vs.encode():
            c.mux(p)
        if a_s is not None:
            sr, total = 44100, int(44100 * n / fps)
            t = np.arange(total) / sr
            pcm = (0.2 * np.sin(2 * math.pi * 440 * t)).astype(np.float32)
            for k in range(0, total, 1024):
                chunk = pcm[k:k + 1024].reshape(1, -1)
                af = av.AudioFrame.from_ndarray(chunk, format="fltp", layout="mono")
                af.sample_rate = sr
                af.pts = k
                for p in a_s.encode(af):
                    c.mux(p)
            for p in a_s.encode():
                c.mux(p)


def test_video_pipeline_stabilises_evens_exposure_and_keeps_audio(tmp_path):
    src, out, thumb = tmp_path / "in.mp4", tmp_path / "out.mp4", tmp_path / "thumb.jpg"
    make_clip(src)
    m = video.process_video(str(src), str(out), str(thumb), LookParams())
    assert m["stabilised"] is True
    assert m["flicker_after"] < m["flicker_before"] * 0.6
    assert 1.9 < m["duration"] < 2.1
    assert thumb.exists() and cv2.imread(str(thumb)) is not None
    assert m["faces"]["max_faces"] == 0

    # Measure the real result: re-analyse the rendered file.
    before = video.plan(video.analyse(str(src), with_faces=False))
    after = video.plan(video.analyse(str(out), with_faces=False))
    assert after.shake_before < before.shake_before * 0.5, (before.shake_before, after.shake_before)
    assert after.flicker_before < before.flicker_before * 0.6, (before.flicker_before, after.flicker_before)
    with av.open(str(out)) as c:
        assert c.streams.audio, "audio track was dropped"
        assert c.streams.video[0].codec_context.name == "h264"


def test_steady_clip_is_left_unstabilised(tmp_path):
    src, out, thumb = tmp_path / "in.mp4", tmp_path / "out.mp4", tmp_path / "t.jpg"
    make_clip(src, n=30, shake=0.0, flicker=False, audio=False)
    m = video.process_video(str(src), str(out), str(thumb), None)
    assert m["stabilised"] is False
    assert m["stabilisation_zoom"] == 1.0
