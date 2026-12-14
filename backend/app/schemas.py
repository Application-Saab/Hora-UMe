from datetime import datetime

from pydantic import BaseModel, Field

EVENT_TYPES = ["birthday", "wedding", "anniversary", "family_gathering", "reunion", "office_party", "other"]


class EventCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    event_type: str = "other"
    event_date: str | None = None
    default_style: str = "natural_premium"
    target_count: int | None = Field(default=None, ge=1, le=2000)


class EventUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    event_type: str | None = None
    event_date: str | None = None
    default_style: str | None = None
    default_intensity: float | None = Field(default=None, ge=0, le=1)
    target_count: int | None = Field(default=None, ge=1, le=2000)


class EventOut(BaseModel):
    id: str
    name: str
    event_type: str
    event_date: str | None
    created_at: datetime
    default_style: str
    default_intensity: float
    target_count: int | None
    status: str
    progress: float
    status_message: str | None
    photo_count: int = 0
    best_count: int = 0
    approved_count: int = 0
    duplicate_count: int = 0
    cover_photo_id: str | None = None


class PhotoOut(BaseModel):
    id: str
    event_id: str
    filename: str
    width: int
    height: int
    taken_at: datetime | None
    analyzed: bool
    quality_score: float | None
    aesthetic_score: float | None
    moment_score: float | None
    overall_score: float | None
    face_count: int
    issues: list[str] | None
    is_best: bool
    rank: int | None
    duplicate_of: str | None
    duplicate_group: int | None
    moment_index: int | None
    selection_reason: str | None
    edit_style: str | None
    edit_intensity: float | None
    review_status: str
    favourite: bool


class PhotoDetail(PhotoOut):
    metrics: dict | None


class EditRequest(BaseModel):
    style: str | None = None
    intensity: float | None = Field(default=None, ge=0, le=1)


class ReviewRequest(BaseModel):
    status: str = Field(pattern="^(pending|approved|rejected)$")


class BulkReviewRequest(BaseModel):
    photo_ids: list[str]
    status: str = Field(pattern="^(pending|approved|rejected)$")


class SelectionChange(BaseModel):
    is_best: bool


class StyleOut(BaseModel):
    key: str
    name: str
    description: str


class UploadResult(BaseModel):
    added: list[PhotoOut]
    skipped: list[dict]
