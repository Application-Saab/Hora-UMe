"""Event processing job: analyse new photos, group duplicates, pick the best set.

Runs in a background thread pool inside the API process, which is enough
for a single event-processing machine. The job function is plain Python,
so it can be moved to Celery/RQ workers without changes.
"""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import select

from . import imageio
from .config import ANALYSIS_MAX_SIDE, WORKERS
from .db import SessionLocal
from .models import Event, Photo
from .pipeline.analysis import analyze
from .pipeline.selection import Item, assign_moments, default_target, group_duplicates, select_best
from .storage import original_key, storage

log = logging.getLogger("ume.processing")
_running: set[str] = set()
_lock = threading.Lock()
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ume-event")


def _analyze_one(event_id: str, photo_id: str):
    img = imageio.fit(imageio.open_image(storage.get(original_key(event_id, photo_id))), ANALYSIS_MAX_SIDE)
    return photo_id, analyze(img)


def process_event(event_id: str) -> None:
    db = SessionLocal()
    try:
        event = db.get(Event, event_id)
        if event is None:
            return
        photos = list(db.scalars(select(Photo).where(Photo.event_id == event_id)))
        pending = [p for p in photos if not p.analyzed]
        event.status, event.progress, event.status_message = "processing", 0.0, "Analysing photos"
        db.commit()

        total = max(1, len(pending))
        done = 0
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            futures = [pool.submit(_analyze_one, event_id, p.id) for p in pending]
            by_id = {p.id: p for p in pending}
            for fut in futures:
                try:
                    pid, a = fut.result()
                except Exception as exc:  # one bad file should not stop the event
                    log.exception("analysis failed: %s", exc)
                    done += 1
                    continue
                p = by_id[pid]
                p.metrics = {**a.metrics, "faces_detail": [f.dict() for f in a.faces], "hist": a.color_hist,
                             "center_hist": a.center_hist}
                p.quality_score, p.aesthetic_score, p.moment_score = a.quality, a.aesthetic, a.moment
                p.overall_score, p.issues, p.phash = a.overall, a.issues, a.phash
                p.face_count = len(a.faces)
                p.analyzed = True
                done += 1
                event.progress = round(0.9 * done / total, 3)
                event.status_message = f"Analysed {done} of {total} new photos"
                db.commit()

        event.status_message = "Choosing the best photos"
        db.commit()
        select_for_event(db, event)
        event.status, event.progress = "done", 1.0
        best = sum(1 for p in event.photos if p.is_best)
        event.status_message = f"Picked {best} best photos from {len(event.photos)}"
        event.processed_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:
        log.exception("processing failed")
        db.rollback()
        ev = db.get(Event, event_id)
        if ev:
            ev.status, ev.status_message = "error", f"Processing failed: {exc}"
            db.commit()
    finally:
        db.close()
        with _lock:
            _running.discard(event_id)


def select_for_event(db, event: Event) -> None:
    photos = [p for p in event.photos if p.analyzed and p.phash]
    items = [
        Item(id=p.id, phash=p.phash, hist=(p.metrics or {}).get("hist", []), taken_at=p.taken_at,
             order=i, overall=p.overall_score or 0.0, faces=p.face_count, issues=p.issues or [],
             metrics=p.metrics or {}, center_hist=(p.metrics or {}).get("center_hist"))
        for i, p in enumerate(photos)
    ]
    groups = group_duplicates(items)
    moments = assign_moments(items)
    target = event.target_count or default_target(len(items))
    selected, duplicate_of, reasons = select_best(items, groups, moments, target)
    rank = {pid: i + 1 for i, pid in enumerate(selected)}
    rest = sorted((p for p in photos if p.id not in rank), key=lambda p: -(p.overall_score or 0))
    for i, p in enumerate(rest):
        rank[p.id] = len(selected) + i + 1
    for p in photos:
        p.duplicate_group = groups.get(p.id)
        p.duplicate_of = duplicate_of.get(p.id)
        p.moment_index = moments.get(p.id)
        p.rank = rank.get(p.id)
        was_best = p.is_best
        p.is_best = p.id in reasons
        p.selection_reason = reasons.get(p.id)
        if p.is_best and not was_best and p.edit_style is None:
            p.edit_style, p.edit_intensity = event.default_style, event.default_intensity
    db.commit()


def start(event_id: str) -> bool:
    with _lock:
        if event_id in _running:
            return False
        _running.add(event_id)
    _executor.submit(process_event, event_id)
    return True


def is_running(event_id: str) -> bool:
    with _lock:
        return event_id in _running
