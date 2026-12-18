import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Event(Base):
    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200))
    event_type: Mapped[str] = mapped_column(String(40), default="other")
    event_date: Mapped[str | None] = mapped_column(String(20), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    default_style: Mapped[str] = mapped_column(String(40), default="natural_premium")
    default_intensity: Mapped[float] = mapped_column(Float, default=0.8)
    # None means "auto" (about 1 in 6 photos, as in the PRD's 50-of-300 example).
    target_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="empty")  # empty|ready|processing|done|error
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tags_seeded: Mapped[bool] = mapped_column(Boolean, default=False)
    seeded_keys: Mapped[list | None] = mapped_column(JSON, nullable=True)  # automatic tags already created

    photos: Mapped[list["Photo"]] = relationship(
        back_populates="event", cascade="all, delete-orphan", order_by="Photo.created_at"
    )
    videos: Mapped[list["Video"]] = relationship(
        back_populates="event", cascade="all, delete-orphan", order_by="Video.created_at"
    )


class Photo(Base):
    __tablename__ = "photos"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    analyzed: Mapped[bool] = mapped_column(Boolean, default=False)
    metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    phash: Mapped[str | None] = mapped_column(String(32), nullable=True)
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    aesthetic_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    moment_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    face_count: Mapped[int] = mapped_column(Integer, default=0)
    issues: Mapped[list | None] = mapped_column(JSON, nullable=True)

    duplicate_group: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duplicate_of: Mapped[str | None] = mapped_column(String(32), nullable=True)
    moment_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_best: Mapped[bool] = mapped_column(Boolean, default=False)
    selection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    edit_style: Mapped[str | None] = mapped_column(String(40), nullable=True)
    edit_intensity: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|approved|rejected
    favourite: Mapped[bool] = mapped_column(Boolean, default=False)
    # Set for photos taken with the UMe camera: phone, scene, settings and look used (Phase 4).
    capture: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    event: Mapped[Event] = relationship(back_populates="photos")


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    taken_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|processing|done|error
    status_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    face_count: Mapped[int] = mapped_column(Integer, default=0)
    metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    capture: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    event: Mapped[Event] = relationship(back_populates="videos")


# ------------------------------------------------------------------ event tags
# Tags group an event's photos ("Cake moments") or name a person ("Best dancer").
# UMe fills them automatically; guests react to them and can reassign awards.


class Guest(Base):
    """Someone at the event, by name. Stands in for accounts until Phase 3, so guests
    can react and reassign tags. Being a guest grants no access to any photo."""

    __tablename__ = "guests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    # optional picture: a face in one of the event's photos (normalised x, y, w, h)
    photo_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    box: Mapped[list | None] = mapped_column(JSON, nullable=True)


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(60))  # detector key for built-in tags, "custom-…" otherwise
    name: Mapped[str] = mapped_column(String(60))
    emoji: Mapped[str] = mapped_column(String(16), default="🏷️")
    kind: Mapped[str] = mapped_column(String(10), default="moment")  # moment | award
    detector: Mapped[str | None] = mapped_column(String(40), nullable=True)  # None: people tag photos by hand
    position: Mapped[int] = mapped_column(Integer, default=100)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)  # guest id

    # award tags: who holds it. Either a named guest, or "the person in this photo" (photo + box), or both.
    holder_guest_id: Mapped[str | None] = mapped_column(ForeignKey("guests.id", ondelete="SET NULL"), nullable=True)
    holder_photo_id: Mapped[str | None] = mapped_column(ForeignKey("photos.id", ondelete="SET NULL"), nullable=True)
    holder_box: Mapped[list | None] = mapped_column(JSON, nullable=True)
    holder_source: Mapped[str | None] = mapped_column(String(10), nullable=True)  # auto | guest
    holder_set_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    holder_set_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    holder_score: Mapped[float | None] = mapped_column(Float, nullable=True)


class PhotoTag(Base):
    __tablename__ = "photo_tags"
    __table_args__ = (UniqueConstraint("tag_id", "photo_id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    tag_id: Mapped[str] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), index=True)
    photo_id: Mapped[str] = mapped_column(ForeignKey("photos.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    source: Mapped[str] = mapped_column(String(10), default="auto")  # auto | manual
    # a guest took this tag off the photo: kept so re-tagging does not put it back
    removed: Mapped[bool] = mapped_column(Boolean, default=False)
    added_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    box: Mapped[list | None] = mapped_column(JSON, nullable=True)  # the person this tag is about, if any
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TagReaction(Base):
    """A guest's emoji on an award (photo_tag_id empty) or on one tagged photo."""

    __tablename__ = "tag_reactions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    tag_id: Mapped[str] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), index=True)
    photo_tag_id: Mapped[str | None] = mapped_column(ForeignKey("photo_tags.id", ondelete="CASCADE"), nullable=True,
                                                     index=True)
    guest_id: Mapped[str] = mapped_column(ForeignKey("guests.id", ondelete="CASCADE"))
    emoji: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TagActivity(Base):
    """What happened to a tag, newest first in the app: picked by UMe, reassigned, photo added…"""

    __tablename__ = "tag_activity"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    tag_id: Mapped[str] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(20))  # auto_holder | reassigned | photo_added | photo_removed | created
    guest_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    photo_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
