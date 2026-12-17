"""Background video processing jobs (one at a time by default: video is CPU heavy)."""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from .config import VIDEO_WORKERS
from .db import SessionLocal
from .models import Video
from .pipeline.look import LookParams
from .pipeline.video import process_video
from .storage import storage, video_key

log = logging.getLogger("ume.videos")
_executor = ThreadPoolExecutor(max_workers=max(1, VIDEO_WORKERS), thread_name_prefix="ume-video")
_active: set[str] = set()
_lock = threading.Lock()


def _run(video_id: str) -> None:
    db = SessionLocal()
    try:
        v = db.get(Video, video_id)
        if v is None:
            return
        v.status, v.status_message = "processing", "Stabilising, evening out light and colour, applying the UMe look"
        db.commit()
        cap = v.capture or {}
        # Videos get the UMe look unless the phone says it already applied one.
        look = None if cap.get("look_applied") is True else LookParams.from_dict(cap.get("look"))
        src = storage.path(video_key(v.event_id, v.id, "original"))
        out = storage.path(video_key(v.event_id, v.id, "processed.mp4"))
        thumb = storage.path(video_key(v.event_id, v.id, "thumb.jpg"))
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp.mp4")
        metrics = process_video(str(src), str(tmp), str(thumb), look)
        tmp.replace(out)
        v.metrics = metrics
        v.duration, v.width, v.height = metrics["duration"], metrics["width"], metrics["height"]
        v.face_count = metrics["faces"]["max_faces"]
        v.status = "done"
        bits = ["stabilised" if metrics["stabilised"] else "already steady"]
        if metrics["flicker_after"] < metrics["flicker_before"] * 0.8:
            bits.append("light evened out")
        if metrics["faces"]["max_faces"]:
            bits.append(f"up to {metrics['faces']['max_faces']} faces")
        v.status_message = ", ".join(bits).capitalize()
        db.commit()
    except Exception as exc:
        log.exception("video processing failed")
        db.rollback()
        v = db.get(Video, video_id)
        if v:
            v.status, v.status_message = "error", f"Processing failed: {exc}"
            db.commit()
    finally:
        db.close()
        with _lock:
            _active.discard(video_id)


def start(video_id: str) -> bool:
    with _lock:
        if video_id in _active:
            return False
        _active.add(video_id)
    _executor.submit(_run, video_id)
    return True


def is_active(video_id: str) -> bool:
    with _lock:
        return video_id in _active


def resume_pending() -> None:
    """Re-queue videos that were waiting or mid-way when the server stopped."""
    db = SessionLocal()
    try:
        for v in db.scalars(select(Video).where(Video.status.in_(["queued", "processing"]))):
            start(v.id)
    finally:
        db.close()
