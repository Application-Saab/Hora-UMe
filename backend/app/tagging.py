"""Event tags in the database: create the default tags, fill them from the
photo analysis, and keep everything people did by hand.

Rules when tags are recomputed (after new photos are processed):
* photos a guest added by hand stay;
* photos a guest removed stay removed;
* an auto-tagged photo that no longer qualifies is dropped, unless someone reacted to it;
* an award's holder is only re-picked while UMe chose it. Once a guest has
  reassigned it, it stays with that person.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .models import Event, Guest, Photo, PhotoTag, Tag, TagActivity, TagReaction
from .pipeline.tags import DEFAULT_ORDER, DETECTORS, TagPhoto, run_detector


def _now():
    return datetime.now(timezone.utc)


def tag_photos(photos: list[Photo]) -> list[TagPhoto]:
    return [TagPhoto(id=p.id, metrics=p.metrics or {}, overall=p.overall_score or 0.0,
                     aesthetic=p.aesthetic_score or 0.0, is_best=p.is_best, rank=p.rank,
                     duplicate=p.duplicate_of is not None, issues=p.issues or [])
            for p in photos if p.analyzed]


def ensure_defaults(db: Session, event: Event) -> None:
    """Create the built-in tags once per event (a deleted built-in tag is not brought back)."""
    if event.tags_seeded:
        return
    have = set(db.scalars(select(Tag.key).where(Tag.event_id == event.id)))
    for i, key in enumerate(DEFAULT_ORDER):
        if key in have:
            continue
        d = DETECTORS[key]
        db.add(Tag(event_id=event.id, key=key, name=d.name, emoji=d.emoji, kind=d.kind, detector=key, position=i))
    event.tags_seeded = True
    db.flush()


def holder_label(db: Session, tag: Tag) -> str:
    if tag.holder_guest_id:
        g = db.get(Guest, tag.holder_guest_id)
        if g:
            return g.name
    return "a guest in one of the photos" if tag.holder_photo_id else "nobody yet"


def log(db: Session, tag: Tag, action: str, text: str, guest_id: str | None = None, photo_id: str | None = None):
    db.add(TagActivity(event_id=tag.event_id, tag_id=tag.id, action=action, text=text, guest_id=guest_id,
                       photo_id=photo_id))


def fill_tag(db: Session, tag: Tag, photos: list[TagPhoto]) -> None:
    if not tag.detector or tag.detector not in DETECTORS:
        return
    hits, pick = run_detector(tag.detector, photos)
    existing = {pt.photo_id: pt for pt in db.scalars(select(PhotoTag).where(PhotoTag.tag_id == tag.id))}
    wanted = {h.photo_id: h for h in hits}
    for pid, h in wanted.items():
        pt = existing.get(pid)
        if pt is None:
            db.add(PhotoTag(tag_id=tag.id, photo_id=pid, event_id=tag.event_id, score=h.score, box=h.box))
        elif not pt.removed:
            pt.score = h.score
            if pt.source == "auto":
                pt.box = h.box
    stale = [pt for pid, pt in existing.items() if pid not in wanted and pt.source == "auto" and not pt.removed]
    if stale:
        reacted = set(db.scalars(select(TagReaction.photo_tag_id).where(
            TagReaction.photo_tag_id.in_([pt.id for pt in stale]))))
        for pt in stale:
            if pt.id not in reacted:
                db.delete(pt)

    if tag.kind == "award" and tag.holder_source in (None, "auto"):
        new = (pick.photo_id, pick.box) if pick else (None, None)
        if (tag.holder_photo_id, tag.holder_box) != new:
            had_holder = tag.holder_photo_id is not None
            tag.holder_photo_id, tag.holder_box = new
            tag.holder_score = round(pick.score, 4) if pick else None
            tag.holder_source = "auto" if pick else None
            tag.holder_set_at = _now()
            tag.holder_set_by = None
            # reactions were for the previous holder
            db.execute(delete(TagReaction).where(TagReaction.tag_id == tag.id, TagReaction.photo_tag_id.is_(None)))
            if pick:
                log(db, tag, "auto_holder", "UMe re-picked this from the new photos" if had_holder
                    else "UMe picked this from the photos", photo_id=pick.photo_id)


def retag(db: Session, event: Event, only: str | None = None) -> None:
    """Recompute every automatic tag of the event (or just the one with detector `only`)."""
    ensure_defaults(db, event)
    photos = tag_photos(list(db.scalars(select(Photo).where(Photo.event_id == event.id))))
    for tag in db.scalars(select(Tag).where(Tag.event_id == event.id)):
        if only is None or tag.detector == only:
            fill_tag(db, tag, photos)
    db.commit()


def counts(db: Session, event_id: str) -> dict[str, int]:
    rows = db.execute(select(PhotoTag.tag_id, func.count()).where(PhotoTag.event_id == event_id,
                                                                   PhotoTag.removed.is_(False))
                      .group_by(PhotoTag.tag_id))
    return {tid: n for tid, n in rows}
