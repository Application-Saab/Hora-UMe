"""UMe API: events, photo upload, AI selection, auto-editing and review."""
from __future__ import annotations

import hashlib
import io
import logging
import os
import zipfile

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import imageio, processing
from .config import MAX_UPLOAD_MB, PREVIEW_MAX_SIDE, THUMB_MAX_SIDE
from .db import Base, engine, get_db
from .models import Event, Photo
from .pipeline.editing import STYLES, edit
from .schemas import (EVENT_TYPES, BulkReviewRequest, EditRequest, EventCreate, EventOut, EventUpdate,
                      PhotoDetail, PhotoOut, ReviewRequest, SelectionChange, StyleOut, UploadResult)
from .storage import edit_cache_key, original_key, storage, thumb_key

logging.basicConfig(level=logging.INFO)
Base.metadata.create_all(engine)

API_KEY = os.environ.get("UME_API_KEY")


def require_key(request: Request, authorization: str | None = Header(default=None), key: str | None = Query(default=None)):
    """Optional shared-key protection for a deployed prototype (accounts arrive in Phase 3).
    Image URLs may pass ?key= so <Image> components can load them."""
    if not API_KEY or request.url.path == "/health":
        return
    token = (authorization or "").removeprefix("Bearer ").strip() or key
    if token != API_KEY:
        raise HTTPException(401, "invalid or missing API key")


app = FastAPI(title="UMe API", version="0.1.0", dependencies=[Depends(require_key)])
app.add_middleware(CORSMiddleware, allow_origins=os.environ.get("UME_CORS", "*").split(","),
                   allow_methods=["*"], allow_headers=["*"])

IMAGE_HEADERS = {"Cache-Control": "private, max-age=86400"}


# ---------------------------------------------------------------- helpers
def _event_or_404(db: Session, event_id: str) -> Event:
    ev = db.get(Event, event_id)
    if ev is None:
        raise HTTPException(404, "event not found")
    return ev


def _photo_or_404(db: Session, photo_id: str) -> Photo:
    p = db.get(Photo, photo_id)
    if p is None:
        raise HTTPException(404, "photo not found")
    return p


def _event_out(ev: Event) -> EventOut:
    photos = ev.photos
    best = [p for p in photos if p.is_best]
    cover = min(best, key=lambda p: p.rank or 1e9).id if best else (photos[0].id if photos else None)
    return EventOut(
        id=ev.id, name=ev.name, event_type=ev.event_type, event_date=ev.event_date, created_at=ev.created_at,
        default_style=ev.default_style, default_intensity=ev.default_intensity, target_count=ev.target_count,
        status="processing" if processing.is_running(ev.id) else ev.status, progress=ev.progress,
        status_message=ev.status_message, photo_count=len(photos), best_count=len(best),
        approved_count=sum(p.review_status == "approved" for p in best),
        duplicate_count=sum(p.duplicate_of is not None for p in photos), cover_photo_id=cover,
    )


def _check_style(style: str) -> None:
    if style not in STYLES:
        raise HTTPException(422, f"unknown style '{style}'. Options: {', '.join(STYLES)}")


def _render(p: Photo, style: str, intensity: float, max_side: int | None) -> bytes:
    size = str(max_side) if max_side else "full"
    key = edit_cache_key(p.event_id, p.id, style, intensity, size)
    if storage.exists(key):
        return storage.get(key)
    img = imageio.open_image(storage.get(original_key(p.event_id, p.id)))
    if max_side:
        img = imageio.fit(img, max_side)
    out = edit(imageio.pil_to_bgr(img), style, intensity, p.metrics)
    data = imageio.jpeg_bytes(imageio.bgr_to_pil(out), quality=92 if max_side else 95)
    storage.put(key, data)
    return data


# ---------------------------------------------------------------- meta
@app.get("/health")
def health():
    return {"ok": True}


@app.get("/styles", response_model=list[StyleOut])
def styles():
    return [StyleOut(key=s.key, name=s.name, description=s.description) for s in STYLES.values()]


@app.get("/event-types")
def event_types():
    return EVENT_TYPES


# ---------------------------------------------------------------- events
@app.post("/events", response_model=EventOut, status_code=201)
def create_event(body: EventCreate, db: Session = Depends(get_db)):
    _check_style(body.default_style)
    ev = Event(name=body.name.strip(), event_type=body.event_type if body.event_type in EVENT_TYPES else "other",
               event_date=body.event_date, default_style=body.default_style, target_count=body.target_count)
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return _event_out(ev)


@app.get("/events", response_model=list[EventOut])
def list_events(db: Session = Depends(get_db)):
    return [_event_out(e) for e in db.scalars(select(Event).order_by(Event.created_at.desc()))]


@app.get("/events/{event_id}", response_model=EventOut)
def get_event(event_id: str, db: Session = Depends(get_db)):
    return _event_out(_event_or_404(db, event_id))


@app.patch("/events/{event_id}", response_model=EventOut)
def update_event(event_id: str, body: EventUpdate, db: Session = Depends(get_db)):
    ev = _event_or_404(db, event_id)
    data = body.model_dump(exclude_unset=True)
    if "default_style" in data:
        _check_style(data["default_style"])
    reselect = "target_count" in data and data["target_count"] != ev.target_count
    for k, v in data.items():
        setattr(ev, k, v)
    db.commit()
    if reselect and ev.status == "done":
        processing.select_for_event(db, ev)
    return _event_out(ev)


@app.delete("/events/{event_id}", status_code=204)
def delete_event(event_id: str, db: Session = Depends(get_db)):
    ev = _event_or_404(db, event_id)
    db.delete(ev)
    db.commit()
    storage.delete_prefix(f"events/{event_id}")
    return Response(status_code=204)


@app.post("/events/{event_id}/photos", response_model=UploadResult, status_code=201)
async def upload_photos(event_id: str, files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    ev = _event_or_404(db, event_id)
    if processing.is_running(event_id):
        raise HTTPException(409, "event is being processed; upload again when it finishes")
    known = {p.sha256 for p in ev.photos}
    added, skipped = [], []
    for f in files:
        data = await f.read()
        name = f.filename or "photo.jpg"
        if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
            skipped.append({"filename": name, "reason": f"larger than {MAX_UPLOAD_MB} MB"})
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest in known:
            skipped.append({"filename": name, "reason": "exact duplicate already uploaded"})
            continue
        try:
            img = imageio.open_image(data)
        except Exception:
            skipped.append({"filename": name, "reason": "not a supported image"})
            continue
        p = Photo(event_id=ev.id, filename=name[:255], sha256=digest, width=img.width, height=img.height,
                  taken_at=imageio.capture_time(data))
        db.add(p)
        db.flush()
        storage.put(original_key(ev.id, p.id), data)
        storage.put(thumb_key(ev.id, p.id), imageio.jpeg_bytes(imageio.fit(img, THUMB_MAX_SIDE), 85))
        known.add(digest)
        added.append(p)
    if added:
        ev.status = "ready"
        ev.status_message = f"{len(added)} new photo(s) waiting to be processed"
    db.commit()
    return UploadResult(added=[PhotoOut.model_validate(p, from_attributes=True) for p in added], skipped=skipped)


@app.post("/events/{event_id}/process", response_model=EventOut, status_code=202)
def process(event_id: str, db: Session = Depends(get_db)):
    ev = _event_or_404(db, event_id)
    if not ev.photos:
        raise HTTPException(400, "upload photos first")
    processing.start(event_id)
    db.refresh(ev)
    return _event_out(ev)


@app.get("/events/{event_id}/photos", response_model=list[PhotoOut])
def list_photos(event_id: str, filter: str = Query("all", pattern="^(all|best|duplicates|rejected|approved|issues)$"),
                db: Session = Depends(get_db)):
    ev = _event_or_404(db, event_id)
    photos = ev.photos
    if filter == "best":
        photos = [p for p in photos if p.is_best]
    elif filter == "duplicates":
        photos = [p for p in photos if p.duplicate_of]
    elif filter == "approved":
        photos = [p for p in photos if p.review_status == "approved"]
    elif filter == "rejected":
        photos = [p for p in photos if p.review_status == "rejected"]
    elif filter == "issues":
        photos = [p for p in photos if p.issues]
    photos = sorted(photos, key=lambda p: (p.rank is None, p.rank or 0, p.created_at))
    return [PhotoOut.model_validate(p, from_attributes=True) for p in photos]


@app.post("/events/{event_id}/apply-style", response_model=EventOut)
def apply_style_to_event(event_id: str, body: EditRequest, db: Session = Depends(get_db)):
    """Set one style/intensity on every best photo (and make it the event default)."""
    ev = _event_or_404(db, event_id)
    if body.style:
        _check_style(body.style)
        ev.default_style = body.style
    if body.intensity is not None:
        ev.default_intensity = body.intensity
    for p in ev.photos:
        if p.is_best:
            p.edit_style, p.edit_intensity = ev.default_style, ev.default_intensity
    db.commit()
    return _event_out(ev)


@app.post("/events/{event_id}/review", response_model=list[PhotoOut])
def bulk_review(event_id: str, body: BulkReviewRequest, db: Session = Depends(get_db)):
    ev = _event_or_404(db, event_id)
    ids = set(body.photo_ids)
    changed = []
    for p in ev.photos:
        if p.id in ids:
            p.review_status = body.status
            changed.append(p)
    db.commit()
    return [PhotoOut.model_validate(p, from_attributes=True) for p in changed]


@app.get("/events/{event_id}/export")
def export_event(event_id: str, ids: str | None = None, edited: bool = True, db: Session = Depends(get_db)):
    """Zip of full-resolution photos. Default: approved photos, or all non-rejected best photos."""
    ev = _event_or_404(db, event_id)
    if ids:
        wanted = set(ids.split(","))
        photos = [p for p in ev.photos if p.id in wanted]
    else:
        photos = [p for p in ev.photos if p.review_status == "approved"] or \
                 [p for p in ev.photos if p.is_best and p.review_status != "rejected"]
    if not photos:
        raise HTTPException(400, "nothing to export yet")
    photos.sort(key=lambda p: p.rank or 1e9)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for i, p in enumerate(photos, 1):
            base = os.path.splitext(os.path.basename(p.filename))[0][:80] or p.id
            if edited:
                style = p.edit_style or ev.default_style
                data = _render(p, style, p.edit_intensity if p.edit_intensity is not None else ev.default_intensity, None)
                z.writestr(f"{i:03d}_{base}_UMe_{style}.jpg", data)
            else:
                z.writestr(f"{i:03d}_{os.path.basename(p.filename)}", storage.get(original_key(p.event_id, p.id)))
    safe = "".join(c if c.isalnum() else "_" for c in ev.name)[:60] or "event"
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="UMe_{safe}.zip"'})


# ---------------------------------------------------------------- photos
@app.get("/photos/{photo_id}", response_model=PhotoDetail)
def get_photo(photo_id: str, db: Session = Depends(get_db)):
    p = _photo_or_404(db, photo_id)
    out = PhotoDetail.model_validate(p, from_attributes=True)
    if out.metrics:
        out.metrics = {k: v for k, v in out.metrics.items() if k != "hist"}
    return out


@app.get("/photos/{photo_id}/thumb")
def photo_thumb(photo_id: str, db: Session = Depends(get_db)):
    p = _photo_or_404(db, photo_id)
    return Response(storage.get(thumb_key(p.event_id, p.id)), media_type="image/jpeg", headers=IMAGE_HEADERS)


@app.get("/photos/{photo_id}/original")
def photo_original(photo_id: str, size: int | None = Query(None, ge=64, le=8000), db: Session = Depends(get_db)):
    p = _photo_or_404(db, photo_id)
    data = storage.get(original_key(p.event_id, p.id))
    img = imageio.open_image(data)
    img = imageio.fit(img, size or PREVIEW_MAX_SIDE)
    return Response(imageio.jpeg_bytes(img, 90), media_type="image/jpeg", headers=IMAGE_HEADERS)


@app.get("/photos/{photo_id}/edited")
def photo_edited(photo_id: str, style: str | None = None, intensity: float | None = Query(None, ge=0, le=1),
                 full: bool = False, db: Session = Depends(get_db)):
    p = _photo_or_404(db, photo_id)
    ev = p.event
    style = style or p.edit_style or ev.default_style
    _check_style(style)
    if intensity is None:
        intensity = p.edit_intensity if p.edit_intensity is not None else ev.default_intensity
    intensity = round(intensity, 2)
    data = _render(p, style, intensity, None if full else PREVIEW_MAX_SIDE)
    return Response(data, media_type="image/jpeg", headers=IMAGE_HEADERS)


@app.put("/photos/{photo_id}/edit", response_model=PhotoOut)
def set_edit(photo_id: str, body: EditRequest, db: Session = Depends(get_db)):
    p = _photo_or_404(db, photo_id)
    if body.style:
        _check_style(body.style)
        p.edit_style = body.style
    if body.intensity is not None:
        p.edit_intensity = round(body.intensity, 2)
    db.commit()
    return PhotoOut.model_validate(p, from_attributes=True)


@app.put("/photos/{photo_id}/review", response_model=PhotoOut)
def review(photo_id: str, body: ReviewRequest, db: Session = Depends(get_db)):
    p = _photo_or_404(db, photo_id)
    p.review_status = body.status
    db.commit()
    return PhotoOut.model_validate(p, from_attributes=True)


@app.put("/photos/{photo_id}/selection", response_model=PhotoOut)
def change_selection(photo_id: str, body: SelectionChange, db: Session = Depends(get_db)):
    """Manually add a photo to, or remove it from, the best collection."""
    p = _photo_or_404(db, photo_id)
    p.is_best = body.is_best
    if body.is_best:
        p.selection_reason = p.selection_reason or "Added by you"
        if p.edit_style is None:
            p.edit_style, p.edit_intensity = p.event.default_style, p.event.default_intensity
    db.commit()
    return PhotoOut.model_validate(p, from_attributes=True)


@app.put("/photos/{photo_id}/favourite", response_model=PhotoOut)
def favourite(photo_id: str, value: bool = True, db: Session = Depends(get_db)):
    p = _photo_or_404(db, photo_id)
    p.favourite = value
    db.commit()
    return PhotoOut.model_validate(p, from_attributes=True)


@app.delete("/photos/{photo_id}", status_code=204)
def delete_photo(photo_id: str, db: Session = Depends(get_db)):
    p = _photo_or_404(db, photo_id)
    ev_id = p.event_id
    db.delete(p)
    db.commit()
    storage.delete_prefix(original_key(ev_id, photo_id))
    storage.delete_prefix(thumb_key(ev_id, photo_id))
    return Response(status_code=204)
