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
    video_count: int = 0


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
    capture: dict | None = None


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


class VideoOut(BaseModel):
    id: str
    event_id: str
    filename: str
    size_bytes: int
    created_at: datetime
    taken_at: datetime | None
    status: str
    status_message: str | None
    duration: float | None
    width: int | None
    height: int | None
    face_count: int
    metrics: dict | None
    capture: dict | None


class CalibrationOut(BaseModel):
    model_key: str
    label: str
    samples: int
    events: int
    exposure_ev: float
    warmth: float
    tint: float
    saturation: float


# ------------------------------------------------------------------ event tags
REACTIONS = ["❤️", "😂", "🔥", "👏", "😮", "🙌"]
Box = list[float]


class GuestIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    photo_id: str | None = None
    box: Box | None = Field(default=None, min_length=4, max_length=4)


class GuestUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    photo_id: str | None = None
    box: Box | None = Field(default=None, min_length=4, max_length=4)


class GuestOut(BaseModel):
    id: str
    name: str
    photo_id: str | None = None
    box: Box | None = None


class ReactionOut(BaseModel):
    emoji: str
    count: int
    mine: bool = False
    names: list[str] = []


class HolderOut(BaseModel):
    guest: GuestOut | None = None
    photo_id: str | None = None
    box: Box | None = None
    source: str | None = None  # auto | guest
    set_by: str | None = None  # guest name
    set_at: datetime | None = None
    score: float | None = None


class TagOut(BaseModel):
    id: str
    event_id: str
    key: str
    name: str
    emoji: str
    kind: str
    detector: str | None
    auto: bool
    description: str | None = None
    status: str = "custom"  # now (UMe finds it) | scene | phase2 | guests | custom
    group: str | None = None
    photo_count: int = 0
    cover_photo_id: str | None = None
    preview_photo_ids: list[str] = []
    holder: HolderOut | None = None
    reactions: list[ReactionOut] = []


class TagPhotoOut(BaseModel):
    photo_tag_id: str
    photo_id: str
    width: int
    height: int
    score: float
    source: str
    box: Box | None = None
    is_best: bool = False
    added_by: str | None = None
    reactions: list[ReactionOut] = []


class ActivityOut(BaseModel):
    id: str
    action: str
    text: str
    guest_name: str | None = None
    photo_id: str | None = None
    created_at: datetime


class TagDetail(TagOut):
    photos: list[TagPhotoOut] = []
    activity: list[ActivityOut] = []


class TagCreate(BaseModel):
    catalogue_key: str | None = Field(default=None, max_length=40)  # a tag from GET /tag-catalogue
    name: str | None = Field(default=None, min_length=1, max_length=60)  # or a custom name
    emoji: str | None = Field(default=None, max_length=16)
    kind: str = Field(default="moment", pattern="^(moment|award)$")
    guest_id: str | None = None
    photo_id: str | None = None  # tag this photo straight away


class CatalogueEntryOut(BaseModel):
    key: str
    name: str
    emoji: str
    kind: str
    status: str
    description: str
    auto: bool
    tag_id: str | None = None  # the event's tag, when it already has this one


class CatalogueGroup(BaseModel):
    name: str
    tags: list[CatalogueEntryOut]


class TagUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    emoji: str | None = Field(default=None, min_length=1, max_length=16)


class TagPhotoAdd(BaseModel):
    photo_id: str
    guest_id: str | None = None
    box: Box | None = Field(default=None, min_length=4, max_length=4)


class HolderChange(BaseModel):
    """Give an award to someone: a named guest, a person in a photo (photo_id + box), or both."""
    guest_id: str | None = None
    photo_id: str | None = None
    box: Box | None = Field(default=None, min_length=4, max_length=4)
    by_guest_id: str | None = None
    # name: "the person UMe picked is <guest>" (keeps the photo and the reactions)
    # give: the award goes to a different person
    mode: str = Field(default="give", pattern="^(give|name)$")


class ReactionToggle(BaseModel):
    guest_id: str
    emoji: str
    photo_id: str | None = None  # react to the tag on this photo; empty = react to the award itself


class PhotoTagOut(BaseModel):
    tag_id: str
    name: str
    emoji: str
    kind: str
    photo_tag_id: str
    source: str
    box: Box | None = None
    holder_here: bool = False  # this photo shows the award's holder
    reactions: list[ReactionOut] = []
