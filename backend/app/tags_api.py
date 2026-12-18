"""Event tags API: tags, guests, reactions and reassigning awards."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import imageio, tagging
from .db import get_db
from .models import Event, Guest, Photo, PhotoTag, Tag, TagActivity, TagReaction
from .pipeline.catalogue import BY_KEY, CATALOGUE, GROUPS, for_event
from .pipeline.tags import DETECTORS, match_detector
from .schemas import (REACTIONS, ActivityOut, CatalogueEntryOut, CatalogueGroup, GuestIn, GuestOut, GuestUpdate, HolderChange, HolderOut, PhotoTagOut,
                      ReactionOut, ReactionToggle, TagCreate, TagDetail, TagOut, TagPhotoAdd, TagPhotoOut, TagUpdate)
from .storage import original_key, storage

router = APIRouter()


# ------------------------------------------------------------------ helpers
def _event(db: Session, event_id: str) -> Event:
    ev = db.get(Event, event_id)
    if ev is None:
        raise HTTPException(404, "event not found")
    return ev


def _tag(db: Session, tag_id: str) -> Tag:
    t = db.get(Tag, tag_id)
    if t is None:
        raise HTTPException(404, "tag not found")
    return t


def _guest(db: Session, guest_id: str | None, event_id: str, required: bool = False) -> Guest | None:
    if not guest_id:
        if required:
            raise HTTPException(422, "tell UMe who you are first (guest_id)")
        return None
    g = db.get(Guest, guest_id)
    if g is None or g.event_id != event_id:
        raise HTTPException(422, "unknown guest for this event")
    return g


def _photo_in(db: Session, photo_id: str, event_id: str) -> Photo:
    p = db.get(Photo, photo_id)
    if p is None or p.event_id != event_id:
        raise HTTPException(422, "photo is not part of this event")
    return p


def _check_box(box):
    if box is not None and not (all(0 <= v <= 1 for v in box) and box[2] > 0 and box[3] > 0):
        raise HTTPException(422, "box must be x, y, width, height between 0 and 1")


def _now():
    return datetime.now(timezone.utc)


def _guest_out(g: Guest | None) -> GuestOut | None:
    return GuestOut(id=g.id, name=g.name, photo_id=g.photo_id, box=g.box) if g else None


def _names(db: Session, event_id: str) -> dict[str, str]:
    return dict(db.execute(select(Guest.id, Guest.name).where(Guest.event_id == event_id)).all())


def _summaries(rows: list[TagReaction], names: dict[str, str], me: str | None) -> list[ReactionOut]:
    by: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        by[r.emoji].append(r.guest_id)
    return [ReactionOut(emoji=e, count=len(by[e]), mine=me in by[e], names=[names.get(g, "Guest") for g in by[e]])
            for e in REACTIONS if by.get(e)]


def _tag_out(db: Session, t: Tag, me: str | None, names: dict[str, str], counts: dict[str, int],
             previews: dict[str, list[str]], tag_reactions: dict[str, list[TagReaction]], cls=TagOut, **extra):
    holder = None
    if t.kind == "award":
        holder = HolderOut(guest=_guest_out(db.get(Guest, t.holder_guest_id)) if t.holder_guest_id else None,
                           photo_id=t.holder_photo_id, box=t.holder_box, source=t.holder_source,
                           set_by=names.get(t.holder_set_by) if t.holder_set_by else None, set_at=t.holder_set_at,
                           score=t.holder_score)
    pv = previews.get(t.id, [])
    cover = t.holder_photo_id if t.kind == "award" and t.holder_photo_id else (pv[0] if pv else None)
    entry = BY_KEY.get(t.key) or BY_KEY.get(t.detector or "")
    return cls(id=t.id, event_id=t.event_id, key=t.key, name=t.name, emoji=t.emoji, kind=t.kind, detector=t.detector,
               auto=t.detector is not None, description=entry.description if entry else None,
               status=entry.status if entry else ("now" if t.detector else "custom"),
               group=entry.group if entry else None,
               photo_count=counts.get(t.id, 0), cover_photo_id=cover, preview_photo_ids=pv[:6], holder=holder,
               reactions=_summaries(tag_reactions.get(t.id, []), names, me), **extra)


def _live_photo_tags(db: Session, **where) -> list[PhotoTag]:
    q = select(PhotoTag).where(PhotoTag.removed.is_(False))
    for k, v in where.items():
        q = q.where(getattr(PhotoTag, k) == v)
    return list(db.scalars(q))


def _ordered(pts: list[PhotoTag]) -> list[PhotoTag]:
    # photos guests added first among equals, then by score
    return sorted(pts, key=lambda pt: (-pt.score, pt.created_at))


# ------------------------------------------------------------------ guests
@router.get("/events/{event_id}/guests", response_model=list[GuestOut])
def list_guests(event_id: str, db: Session = Depends(get_db)):
    _event(db, event_id)
    return [_guest_out(g) for g in db.scalars(select(Guest).where(Guest.event_id == event_id).order_by(Guest.name))]


@router.post("/events/{event_id}/guests", response_model=GuestOut, status_code=201)
def add_guest(event_id: str, body: GuestIn, db: Session = Depends(get_db)):
    """Add someone by name. Adding a name that already exists returns that guest."""
    _event(db, event_id)
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(422, "name is empty")
    for g in db.scalars(select(Guest).where(Guest.event_id == event_id)):
        if g.name.casefold() == name.casefold():
            return _guest_out(g)
    if body.photo_id:
        _photo_in(db, body.photo_id, event_id)
    _check_box(body.box)
    g = Guest(event_id=event_id, name=name, photo_id=body.photo_id, box=body.box)
    db.add(g)
    db.commit()
    return _guest_out(g)


@router.patch("/guests/{guest_id}", response_model=GuestOut)
def update_guest(guest_id: str, body: GuestUpdate, db: Session = Depends(get_db)):
    g = db.get(Guest, guest_id)
    if g is None:
        raise HTTPException(404, "guest not found")
    data = body.model_dump(exclude_unset=True)
    if data.get("photo_id"):
        _photo_in(db, data["photo_id"], g.event_id)
    _check_box(data.get("box"))
    if "name" in data:
        data["name"] = " ".join(data["name"].split())
    for k, v in data.items():
        setattr(g, k, v)
    db.commit()
    return _guest_out(g)


@router.delete("/guests/{guest_id}", status_code=204)
def delete_guest(guest_id: str, db: Session = Depends(get_db)):
    g = db.get(Guest, guest_id)
    if g is None:
        raise HTTPException(404, "guest not found")
    db.delete(g)
    db.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ tags
def _event_tags(db: Session, event_id: str, me: str | None) -> list[TagOut]:
    ev = _event(db, event_id)
    made = tagging.ensure_defaults(db, ev)
    if made:  # tags UMe learned to find since this event was last tagged
        photos = tagging.tag_photos(ev.photos)
        for t in made:
            tagging.fill_tag(db, t, photos)
    if db.new or db.dirty:
        db.commit()
    tags = list(db.scalars(select(Tag).where(Tag.event_id == event_id).order_by(Tag.position, Tag.created_at)))
    names = _names(db, event_id)
    previews: dict[str, list[str]] = defaultdict(list)
    for pt in _ordered(_live_photo_tags(db, event_id=event_id)):
        previews[pt.tag_id].append(pt.photo_id)
    counts = {k: len(v) for k, v in previews.items()}
    reactions: dict[str, list[TagReaction]] = defaultdict(list)
    for r in db.scalars(select(TagReaction).where(TagReaction.event_id == event_id,
                                                  TagReaction.photo_tag_id.is_(None))):
        reactions[r.tag_id].append(r)
    return [_tag_out(db, t, me, names, counts, previews, reactions) for t in tags]


@router.get("/events/{event_id}/tags", response_model=list[TagOut])
def list_tags(event_id: str, guest_id: str | None = None, db: Session = Depends(get_db)):
    return _event_tags(db, event_id, guest_id)


@router.get("/tag-reactions")
def reaction_choices():
    return REACTIONS


@router.get("/tag-catalogue", response_model=list[CatalogueGroup])
def tag_catalogue(event_id: str | None = None, event_type: str | None = None,
                  every: bool = Query(False, alias="all"), db: Session = Depends(get_db)):
    """The 100 tags UMe knows, in groups. With an event, each one says whether the event
    already has it, and only the tags that suit the event type are listed (unless all=true)."""
    have: dict[str, str] = {}
    if event_id:
        ev = _event(db, event_id)
        event_type = event_type or ev.event_type
        have = {t.key: t.id for t in db.scalars(select(Tag).where(Tag.event_id == event_id))}
    entries = CATALOGUE if every else for_event(event_type)
    out = []
    for group in GROUPS:
        items = [CatalogueEntryOut(key=e.key, name=e.name, emoji=e.emoji, kind=e.kind, status=e.status,
                                   description=e.description, auto=e.auto, tag_id=have.get(e.key))
                 for e in entries if e.group == group]
        if items:
            out.append(CatalogueGroup(name=group, tags=items))
    return out


@router.post("/events/{event_id}/tags", response_model=TagDetail, status_code=201)
def create_tag(event_id: str, body: TagCreate, db: Session = Depends(get_db)):
    """A new tag, picked from the catalogue (catalogue_key) or named by a guest.
    UMe fills it straight away when it can find those photos itself ("Cake cutting",
    "Best smile"); otherwise guests tag photos by hand. Adding a photo_id tags that photo too."""
    ev = _event(db, event_id)
    tagging.ensure_defaults(db, ev)
    g = _guest(db, body.guest_id, event_id)
    existing = list(db.scalars(select(Tag).where(Tag.event_id == event_id)))
    if body.catalogue_key:
        entry = BY_KEY.get(body.catalogue_key)
        if entry is None:
            raise HTTPException(404, "no such tag in the catalogue")
        if any(t.key == entry.key for t in existing):
            raise HTTPException(409, f"this event already has '{entry.name}'")
        name, emoji, kind, key = entry.name, body.emoji or entry.emoji, entry.kind, entry.key
        detector = entry.key if entry.auto else None
    else:
        name = " ".join((body.name or "").split())
        if not name:
            raise HTTPException(422, "give the tag a name")
        kind = body.kind
        detector = match_detector(name, kind)
        emoji = body.emoji or (DETECTORS[detector].emoji if detector else ("🏆" if kind == "award" else "🏷️"))
        key = f"custom-{name.lower()[:40]}"
    if any(t.name.casefold() == name.casefold() for t in existing):
        raise HTTPException(409, f"there is already a tag called '{name}'")
    photo = _photo_in(db, body.photo_id, event_id) if body.photo_id else None
    last = max((t.position for t in existing), default=0)
    t = Tag(event_id=event_id, key=key, name=name, emoji=emoji, kind=kind,
            detector=detector, position=last + 1, created_by=g.id if g else None)
    db.add(t)
    db.flush()
    tagging.log(db, t, "created", f"{g.name if g else 'Someone'} created this tag", guest_id=g.id if g else None)
    if detector:
        tagging.fill_tag(db, t, tagging.tag_photos(ev.photos))
    if photo is not None:
        db.flush()
        pt = db.scalar(select(PhotoTag).where(PhotoTag.tag_id == t.id, PhotoTag.photo_id == photo.id))
        if pt is None:
            db.add(PhotoTag(tag_id=t.id, photo_id=photo.id, event_id=event_id, score=1.0, source="manual",
                            added_by=g.id if g else None))
        tagging.log(db, t, "photo_added", f"{g.name if g else 'Someone'} added a photo",
                    guest_id=g.id if g else None, photo_id=photo.id)
    db.commit()
    return get_tag(t.id, body.guest_id, db)


@router.get("/tags/{tag_id}", response_model=TagDetail)
def get_tag(tag_id: str, guest_id: str | None = None, db: Session = Depends(get_db)):
    t = _tag(db, tag_id)
    names = _names(db, t.event_id)
    pts = _ordered(_live_photo_tags(db, tag_id=tag_id))
    photos = {p.id: p for p in db.scalars(select(Photo).where(Photo.id.in_([pt.photo_id for pt in pts])))}
    reactions = list(db.scalars(select(TagReaction).where(TagReaction.tag_id == tag_id)))
    by_pt: dict[str | None, list[TagReaction]] = defaultdict(list)
    for r in reactions:
        by_pt[r.photo_tag_id].append(r)
    out_photos = [
        TagPhotoOut(photo_tag_id=pt.id, photo_id=pt.photo_id, width=photos[pt.photo_id].width,
                    height=photos[pt.photo_id].height, score=pt.score, source=pt.source, box=pt.box,
                    is_best=photos[pt.photo_id].is_best, added_by=names.get(pt.added_by) if pt.added_by else None,
                    reactions=_summaries(by_pt.get(pt.id, []), names, guest_id))
        for pt in pts if pt.photo_id in photos
    ]
    activity = [ActivityOut(id=a.id, action=a.action, text=a.text, guest_name=names.get(a.guest_id) if a.guest_id else None,
                            photo_id=a.photo_id, created_at=a.created_at)
                for a in db.scalars(select(TagActivity).where(TagActivity.tag_id == tag_id)
                                    .order_by(TagActivity.created_at.desc()).limit(50))]
    return _tag_out(db, t, guest_id, names, {t.id: len(out_photos)}, {t.id: [p.photo_id for p in out_photos]},
                    {t.id: by_pt.get(None, [])}, cls=TagDetail, photos=out_photos, activity=activity)


@router.patch("/tags/{tag_id}", response_model=TagOut)
def update_tag(tag_id: str, body: TagUpdate, db: Session = Depends(get_db)):
    t = _tag(db, tag_id)
    data = body.model_dump(exclude_unset=True)
    if "name" in data:
        data["name"] = " ".join(data["name"].split())
    for k, v in data.items():
        setattr(t, k, v)
    db.commit()
    return next(x for x in _event_tags(db, t.event_id, None) if x.id == t.id)


@router.delete("/tags/{tag_id}", status_code=204)
def delete_tag(tag_id: str, db: Session = Depends(get_db)):
    t = _tag(db, tag_id)
    db.delete(t)
    db.commit()
    return Response(status_code=204)


@router.post("/tags/{tag_id}/photos", response_model=TagDetail, status_code=201)
def add_photo(tag_id: str, body: TagPhotoAdd, db: Session = Depends(get_db)):
    t = _tag(db, tag_id)
    _photo_in(db, body.photo_id, t.event_id)
    g = _guest(db, body.guest_id, t.event_id)
    _check_box(body.box)
    pt = db.scalar(select(PhotoTag).where(PhotoTag.tag_id == tag_id, PhotoTag.photo_id == body.photo_id))
    if pt is None:
        pt = PhotoTag(tag_id=tag_id, photo_id=body.photo_id, event_id=t.event_id, score=1.0, source="manual",
                      added_by=g.id if g else None, box=body.box)
        db.add(pt)
    else:
        pt.removed = False
        if body.box:
            pt.box = body.box
    tagging.log(db, t, "photo_added", f"{g.name if g else 'Someone'} added a photo", guest_id=g.id if g else None,
                photo_id=body.photo_id)
    db.commit()
    return get_tag(tag_id, body.guest_id, db)


@router.delete("/tags/{tag_id}/photos/{photo_id}", response_model=TagDetail)
def remove_photo(tag_id: str, photo_id: str, guest_id: str | None = None, db: Session = Depends(get_db)):
    t = _tag(db, tag_id)
    g = _guest(db, guest_id, t.event_id)
    pt = db.scalar(select(PhotoTag).where(PhotoTag.tag_id == tag_id, PhotoTag.photo_id == photo_id))
    if pt is None or pt.removed:
        raise HTTPException(404, "this photo does not have that tag")
    if pt.source == "auto":
        pt.removed = True  # remembered, so re-tagging does not add it back
        db.execute(delete(TagReaction).where(TagReaction.photo_tag_id == pt.id))
    else:
        db.delete(pt)
    tagging.log(db, t, "photo_removed", f"{g.name if g else 'Someone'} removed a photo", guest_id=g.id if g else None,
                photo_id=photo_id)
    db.commit()
    return get_tag(tag_id, guest_id, db)


@router.put("/tags/{tag_id}/holder", response_model=TagDetail)
def reassign(tag_id: str, body: HolderChange, db: Session = Depends(get_db)):
    """Give an award to someone else, or put a name to the person UMe picked."""
    t = _tag(db, tag_id)
    if t.kind != "award":
        raise HTTPException(422, "only awards (like Best dancer) have a person to reassign")
    by = _guest(db, body.by_guest_id, t.event_id)
    to = _guest(db, body.guest_id, t.event_id)
    if body.photo_id:
        _photo_in(db, body.photo_id, t.event_id)
    _check_box(body.box)
    if not to and not body.photo_id:
        raise HTTPException(422, "say who gets it: a guest, or a person in a photo")
    if body.photo_id and not body.box:
        raise HTTPException(422, "mark the person in the photo (box)")

    who = by.name if by else "Someone"
    if body.mode == "name":
        if not to or not t.holder_photo_id or body.photo_id not in (None, t.holder_photo_id):
            raise HTTPException(422, "naming needs a guest and an award holder in a photo")
    if body.mode == "name":
        # naming the person UMe picked: same award, same reactions
        text = f"{who} said this is {to.name}"
    else:
        old = tagging.holder_label(db, t)
        text = f"{who} gave it to {to.name if to else 'the person in this photo'}" + \
            (f" instead of {old}" if t.holder_photo_id or t.holder_guest_id else "")
        db.execute(delete(TagReaction).where(TagReaction.tag_id == t.id, TagReaction.photo_tag_id.is_(None)))
        if body.photo_id:
            t.holder_photo_id, t.holder_box = body.photo_id, body.box
        elif to and to.photo_id and to.box:
            t.holder_photo_id, t.holder_box = to.photo_id, to.box
        else:
            t.holder_photo_id, t.holder_box = None, None
        t.holder_score = None
    t.holder_guest_id = to.id if to else None
    t.holder_source, t.holder_set_by, t.holder_set_at = "guest", by.id if by else None, _now()
    if to and t.holder_photo_id and not to.photo_id:  # the guest now has a picture
        to.photo_id, to.box = t.holder_photo_id, t.holder_box
    if t.holder_photo_id:  # the photo that shows the holder belongs in the award's photos
        pt = db.scalar(select(PhotoTag).where(PhotoTag.tag_id == t.id, PhotoTag.photo_id == t.holder_photo_id))
        if pt is None:
            db.add(PhotoTag(tag_id=t.id, photo_id=t.holder_photo_id, event_id=t.event_id, score=1.0,
                            source="manual", added_by=by.id if by else None, box=t.holder_box))
        else:
            pt.removed = False
    tagging.log(db, t, "reassigned", text, guest_id=by.id if by else None, photo_id=t.holder_photo_id)
    db.commit()
    return get_tag(tag_id, body.by_guest_id, db)


@router.post("/tags/{tag_id}/reactions", response_model=list[ReactionOut])
def toggle_reaction(tag_id: str, body: ReactionToggle, db: Session = Depends(get_db)):
    """Tap an emoji to react; tap again to take it back."""
    t = _tag(db, tag_id)
    g = _guest(db, body.guest_id, t.event_id, required=True)
    if body.emoji not in REACTIONS:
        raise HTTPException(422, f"reactions are {' '.join(REACTIONS)}")
    pt_id = None
    if body.photo_id:
        pt = db.scalar(select(PhotoTag).where(PhotoTag.tag_id == tag_id, PhotoTag.photo_id == body.photo_id,
                                              PhotoTag.removed.is_(False)))
        if pt is None:
            raise HTTPException(404, "this photo does not have that tag")
        pt_id = pt.id
    elif t.kind != "award":
        raise HTTPException(422, "react to a photo in this tag (photo_id)")
    q = select(TagReaction).where(TagReaction.tag_id == tag_id, TagReaction.guest_id == g.id,
                                  TagReaction.emoji == body.emoji)
    q = q.where(TagReaction.photo_tag_id == pt_id) if pt_id else q.where(TagReaction.photo_tag_id.is_(None))
    existing = db.scalar(q)
    if existing:
        db.delete(existing)
    else:
        db.add(TagReaction(event_id=t.event_id, tag_id=tag_id, photo_tag_id=pt_id, guest_id=g.id, emoji=body.emoji))
    db.commit()
    rows = db.scalars(select(TagReaction).where(TagReaction.tag_id == tag_id, TagReaction.photo_tag_id == pt_id)
                      if pt_id else select(TagReaction).where(TagReaction.tag_id == tag_id,
                                                              TagReaction.photo_tag_id.is_(None)))
    return _summaries(list(rows), _names(db, t.event_id), g.id)


@router.get("/photos/{photo_id}/tags", response_model=list[PhotoTagOut])
def photo_tags(photo_id: str, guest_id: str | None = None, db: Session = Depends(get_db)):
    p = db.get(Photo, photo_id)
    if p is None:
        raise HTTPException(404, "photo not found")
    names = _names(db, p.event_id)
    out = []
    for pt in _live_photo_tags(db, photo_id=photo_id):
        t = db.get(Tag, pt.tag_id)
        rows = list(db.scalars(select(TagReaction).where(TagReaction.photo_tag_id == pt.id)))
        out.append(PhotoTagOut(tag_id=t.id, name=t.name, emoji=t.emoji, kind=t.kind, photo_tag_id=pt.id,
                               source=pt.source, box=pt.box, holder_here=t.holder_photo_id == photo_id,
                               reactions=_summaries(rows, names, guest_id)))
    order = {t: i for i, t in enumerate(db.scalars(select(Tag.id).where(Tag.event_id == p.event_id)
                                                   .order_by(Tag.position, Tag.created_at)))}
    return sorted(out, key=lambda o: order.get(o.tag_id, 1e9))


@router.get("/photos/{photo_id}/crop")
def photo_crop(photo_id: str, box: str = Query(..., description="x,y,w,h between 0 and 1"),
               size: int = Query(256, ge=32, le=1024), db: Session = Depends(get_db)):
    """A square picture of one person (a face or upper body), for award cards and guest avatars."""
    p = db.get(Photo, photo_id)
    if p is None:
        raise HTTPException(404, "photo not found")
    try:
        x, y, w, h = (float(v) for v in box.split(","))
    except ValueError as exc:
        raise HTTPException(422, "box must be x,y,w,h") from exc
    _check_box([x, y, w, h])
    img = imageio.open_image(storage.get(original_key(p.event_id, p.id)))
    W, H = img.size
    side = max(w * W, h * H) * 1.6  # some room around the face
    cx, cy = (x + w / 2) * W, (y + h / 2) * H
    side = min(side, W, H)
    left = min(max(0, cx - side / 2), W - side)
    top = min(max(0, cy - side / 2), H - side)
    crop = img.crop((round(left), round(top), round(left + side), round(top + side))).resize((size, size))
    return Response(imageio.jpeg_bytes(crop, 88), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=86400"})
