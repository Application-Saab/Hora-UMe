"""Automatic event tags: which photos belong to "Cake moments", who is "Best dancer".

Pure functions over the stored per-photo analysis (faces, objects, poses), so
tags can be recomputed for an event in milliseconds without opening a photo.

Two kinds of tag:
* moment: a set of photos (Best photos, Cake moments, Group photos…)
* award:  a person (Best dancer, Brightest smile), with the photos that show why.

UMe never knows *who* a person is (that is Phase 2 face identification, which
is consent-gated). An award therefore points at "the person in this photo"
(photo + box) until a guest names them or reassigns the award.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class TagPhoto:
    id: str
    metrics: dict
    overall: float = 0.0
    aesthetic: float = 0.0
    is_best: bool = False
    rank: int | None = None
    duplicate: bool = False
    issues: list[str] = field(default_factory=list)

    @property
    def faces(self) -> list[dict]:
        return self.metrics.get("faces_detail") or []

    @property
    def scene(self) -> dict:
        return self.metrics.get("scene") or {}

    def objects(self, *labels: str, min_score: float = 0.0) -> list[dict]:
        return [o for o in self.scene.get("objects", []) if o["label"] in labels and o["score"] >= min_score]


@dataclass
class Detector:
    key: str
    name: str
    emoji: str
    kind: str  # moment | award
    description: str
    keywords: tuple[str, ...] = ()
    limit: int = 40


@dataclass
class Hit:
    photo_id: str
    score: float
    box: list[float] | None = None  # the person the tag is about


@dataclass
class AwardPick:
    photo_id: str
    box: list[float]
    score: float


DETECTORS: dict[str, Detector] = {d.key: d for d in [
    Detector("best_photos", "Best photos", "⭐", "moment", "UMe's best picks of the event", ("best", "top", "favourite"),
             limit=10_000),
    Detector("cake", "Cake moments", "🎂", "moment", "The cake, the candles and the cutting",
             ("cake", "candle", "cutting")),
    Detector("dance", "Dance floor", "💃", "moment", "People dancing", ("dance floor", "dancing", "dj", "party")),
    Detector("best_dancer", "Best dancer", "🕺", "award", "The best moves of the night", ("dancer", "dance", "moves")),
    Detector("smile", "Brightest smile", "😁", "award", "The biggest, happiest smile", ("smile", "laugh", "happiest")),
    Detector("group", "Group photos", "👥", "moment", "Everyone together, looking at the camera",
             ("group", "family", "everyone", "together")),
    Detector("cheers", "Cheers & toasts", "🥂", "moment", "Glasses raised", ("cheers", "toast", "drink")),
    Detector("feast", "Food & feast", "🍽️", "moment", "Food on the table and people eating",
             ("food", "feast", "dinner", "lunch", "meal", "eat")),
    Detector("candid", "Candid moments", "📸", "moment", "Natural, unposed smiles", ("candid", "natural", "unposed")),
    Detector("details", "Décor & details", "🎈", "moment", "Decoration, venue and details without people",
             ("decor", "décor", "decoration", "detail", "venue")),
]}

DEFAULT_ORDER = list(DETECTORS)
FOOD = ("bowl", "pizza", "sandwich", "donut", "hot dog", "banana", "apple", "orange", "broccoli", "carrot", "fork",
        "spoon")


def match_detector(name: str, kind: str) -> str | None:
    """Built-in detector for a custom tag name ("Cake cutting" -> cake), or None."""
    text = name.lower()
    for d in DETECTORS.values():
        if d.kind != kind:
            continue
        if any(re.search(rf"\b{re.escape(k)}", text) for k in d.keywords):
            return d.key
    return None


def _clip(v: float) -> float:
    return max(0.0, min(1.0, v))


def _face_box(f: dict) -> list[float]:
    return [round(f["x"], 4), round(f["y"], 4), round(f["w"], 4), round(f["h"], 4)]


def _usable(p: TagPhoto) -> bool:
    return "blurry" not in p.issues


# ------------------------------------------------------------------ moment detectors
def score_cake(p: TagPhoto) -> float:
    cakes = p.objects("cake", min_score=0.5)
    if not cakes:
        return 0.0
    people = len(p.faces) or len(p.objects("person", min_score=0.5))
    if not people:
        return 0.0
    cake = max(o["score"] for o in cakes)
    knife = 0.1 if p.objects("knife", min_score=0.35) else 0.0
    return _clip(0.45 * cake + 0.15 * min(people, 4) / 4 + 0.3 * p.overall + knife)


def _dancers(p: TagPhoto, threshold: float = 0.45) -> list[dict]:
    return [q for q in p.scene.get("poses", []) if q.get("dance", 0) >= threshold]


def score_dance(p: TagPhoto) -> float:
    dancers = _dancers(p)
    if not dancers:
        return 0.0
    top = max(q["dance"] for q in dancers)
    return _clip(0.55 * top + 0.15 * min(len(dancers), 4) / 4 + 0.3 * p.overall)


def score_group(p: TagPhoto) -> float:
    m = p.metrics
    n = len(p.faces)
    if n < 5 or (m.get("frontal") or 0) < 0.6 or (m.get("eyes_open") or 0) < 0.6:
        return 0.0
    return _clip(0.6 * p.overall + 0.2 * min(n, 12) / 12 + 0.2 * (m.get("smile") or 0))


def score_cheers(p: TagPhoto) -> float:
    glasses = p.objects("wine glass", min_score=0.4)
    if not glasses or not p.faces:
        return 0.0
    # raised: the glass is up at face height, not standing on the table
    lowest_face = max(f["y"] + f["h"] for f in p.faces)
    raised = [g for g in glasses if g["box"][1] < lowest_face + 0.05]
    if not raised:
        return 0.0
    return _clip(0.4 * max(g["score"] for g in raised) + 0.15 * min(len(raised), 3) / 3 + 0.25 * p.overall
                 + 0.2 * (p.metrics.get("smile") or 0))


def score_feast(p: TagPhoto) -> float:
    if p.objects("cake", min_score=0.5):
        return 0.0
    food = p.objects(*FOOD, min_score=0.45)
    table = p.objects("dining table", min_score=0.45)
    if len(food) < 2 or not table:
        return 0.0
    return _clip(0.35 * min(len(food), 5) / 5 + 0.15 + 0.35 * p.overall + 0.15 * min(len(p.faces), 3) / 3)


def score_candid(p: TagPhoto) -> float:
    m = p.metrics
    if not p.faces or len(p.faces) > 4:
        return 0.0
    frontal, smile = m.get("frontal") or 0, m.get("smile") or 0
    if frontal > 0.6 or smile < 0.35 or p.overall < 0.45:
        return 0.0
    return _clip(0.45 * smile + 0.25 * (1 - frontal) + 0.3 * p.overall)


def score_details(p: TagPhoto) -> float:
    if p.faces or p.objects("person", min_score=0.45) or p.overall < 0.5:
        return 0.0
    return _clip(0.5 * p.aesthetic + 0.5 * p.overall)


MOMENT_SCORERS = {"cake": (score_cake, 0.4), "dance": (score_dance, 0.45), "group": (score_group, 0.45),
                  "cheers": (score_cheers, 0.4), "feast": (score_feast, 0.4), "candid": (score_candid, 0.4),
                  "details": (score_details, 0.5)}


# ------------------------------------------------------------------ award detectors
def dancer_candidates(p: TagPhoto) -> list[AwardPick]:
    out = []
    for q in _dancers(p, 0.5):
        fi = q.get("face")
        face = p.faces[fi] if fi is not None and fi < len(p.faces) else None
        # prefer dancers whose face is visible and sharp: they are the ones people can recognise
        face_bonus = 0.15 * (face.get("sharpness", 0.5) if face else 0.0)
        box = _face_box(face) if face else _upper_body(q["box"])
        out.append(AwardPick(p.id, box, _clip(0.7 * q["dance"] + 0.15 * p.overall + face_bonus)))
    return out


def smile_candidates(p: TagPhoto) -> list[AwardPick]:
    out = []
    for f in p.faces:
        if f["w"] * f["h"] < 0.004 or f.get("yaw", 0) > 0.5:
            continue
        s = f["smile"] * min(1.0, f["eyes_open"] / 0.7) * (0.5 + 0.5 * f.get("sharpness", 0.5))
        if s >= 0.5:
            out.append(AwardPick(p.id, _face_box(f), _clip(0.8 * s + 0.2 * p.overall)))
    return out


def _upper_body(box: list[float]) -> list[float]:
    x, y, w, h = box
    return [round(x, 4), round(y, 4), round(w, 4), round(min(h, w * 1.2), 4)]


AWARD_SCORERS = {"best_dancer": dancer_candidates, "smile": smile_candidates}


# ------------------------------------------------------------------ run
def run_detector(key: str, photos: list[TagPhoto]) -> tuple[list[Hit], AwardPick | None]:
    """Photos for one tag, best first, and for awards the suggested holder."""
    det = DETECTORS[key]
    if key == "best_photos":
        best = sorted((p for p in photos if p.is_best), key=lambda p: (p.rank or 1e9))
        return [Hit(p.id, round(p.overall, 4)) for p in best], None

    usable = [p for p in photos if _usable(p) and not p.duplicate]
    if key in MOMENT_SCORERS:
        fn, threshold = MOMENT_SCORERS[key]
        hits = [Hit(p.id, round(s, 4)) for p in usable if (s := fn(p)) >= threshold]
        hits.sort(key=lambda h: -h.score)
        return hits[: det.limit], None

    picks = [c for p in usable for c in AWARD_SCORERS[key](p)]
    if not picks:
        return [], None
    picks.sort(key=lambda c: -c.score)
    hits: dict[str, Hit] = {}
    for c in picks:  # one entry per photo, about its best candidate
        hits.setdefault(c.photo_id, Hit(c.photo_id, round(c.score, 4), c.box))
    return list(hits.values())[: min(det.limit, 12)], picks[0]
