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

from .catalogue import CATALOGUE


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
    hour: int | None = None  # local hour the photo was taken, if known
    front_camera: bool = False  # taken with a phone's front camera (UMe camera captures)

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


# Tags UMe fills by itself: the catalogue entries whose status is "now".
DETECTORS: dict[str, Detector] = {
    e.key: Detector(e.key, e.name, e.emoji, e.kind, e.description, e.keywords,
                    limit=10_000 if e.key == "best_photos" else 40)
    for e in CATALOGUE if e.auto
}
# created for every event; the others are added from the catalogue when someone wants them
DEFAULT_ORDER = [e.key for e in CATALOGUE if e.auto]
FOOD = ("bowl", "pizza", "sandwich", "donut", "hot dog", "banana", "apple", "orange", "broccoli", "carrot", "fork",
        "spoon")
DRINKS = ("wine glass", "bottle", "cup")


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


# ---- added with the 100-tag catalogue
def _big_faces(p: TagPhoto, min_area: float = 0.002) -> list[dict]:
    return [f for f in p.faces if f["w"] * f["h"] >= min_area and f.get("yaw", 0) <= 0.6]


def score_candles(p: TagPhoto) -> float:
    cakes = p.objects("cake", min_score=0.45)
    if not cakes:
        return 0.0
    best = 0.0
    for f in p.faces:
        pucker = f.get("pucker", 0.0)
        if pucker < 0.35:
            continue
        cx = f["x"] + f["w"] / 2
        for c in cakes:  # the face is just above the cake, roughly over it
            x, y, w, h = c["box"]
            if x - 0.5 * w <= cx <= x + 1.5 * w and f["y"] + f["h"] <= y + 0.5 * h and y - (f["y"] + f["h"]) < 0.35:
                best = max(best, 0.5 * pucker + 0.3 * c["score"] + 0.2 * p.overall)
    return _clip(best)


def _pair_close(a: list[float], b: list[float], factor: float = 1.6) -> bool:
    ax, bx = a[0] + a[2] / 2, b[0] + b[2] / 2
    return abs(ax - bx) <= factor * max(a[2], b[2]) and abs((a[1] + a[3] / 2) - (b[1] + b[3] / 2)) <= 0.5 * max(a[3], b[3])


def score_couple_dance(p: TagPhoto) -> float:
    d = sorted(_dancers(p, 0.4), key=lambda q: -q["dance"])
    if len(d) < 2 or len(d) > 3 or not _pair_close(d[0]["box"], d[1]["box"], 1.4):
        return 0.0
    return _clip(0.35 * (d[0]["dance"] + d[1]["dance"]) + 0.3 * p.overall)


def score_group_dance(p: TagPhoto) -> float:
    d = _dancers(p, 0.4)
    if len(d) < 3:
        return 0.0
    top = sorted((q["dance"] for q in d), reverse=True)[:3]
    return _clip(0.5 * sum(top) / 3 + 0.2 * min(len(d), 6) / 6 + 0.3 * p.overall)


def _laugh(f: dict) -> float:
    return f.get("jaw_open", 0.0) * f["smile"] if f["smile"] >= 0.5 else 0.0


def score_laughs(p: TagPhoto) -> float:
    s = max((_laugh(f) for f in _big_faces(p)), default=0.0)
    return _clip(0.75 * s / 0.5 + 0.25 * p.overall) if s >= 0.25 else 0.0


def score_surprise(p: TagPhoto) -> float:
    best = 0.0
    for f in _big_faces(p):
        if f["smile"] < 0.3 and f.get("jaw_open", 0) >= 0.35 and f.get("brow_up", 0) >= 0.35 and f["eyes_open"] > 0.6:
            best = max(best, 0.4 * f["jaw_open"] + 0.4 * f["brow_up"] + 0.2 * p.overall)
    return _clip(best)


def score_excitement(p: TagPhoto) -> float:
    best = 0.0
    for q in p.scene.get("poses", []):
        fi = q.get("face")
        face = p.faces[fi] if fi is not None and fi < len(p.faces) else None
        if q.get("arms_up", 0) >= 0.6 and face and face["smile"] >= 0.55:
            best = max(best, 0.45 * q["arms_up"] + 0.35 * face["smile"] + 0.2 * p.overall)
    return _clip(best)


def score_silly(p: TagPhoto) -> float:
    """Tongue out, puffed cheeks, a wink or a duck face, on a face turned to the camera
    (side-on faces mid-sentence or mid-bite fool the expression model)."""
    cake = bool(p.objects("cake", min_score=0.45))
    best = 0.0
    for f in _big_faces(p, 0.004):
        if f.get("yaw", 0) > 0.3:
            continue
        s = max(f.get("tongue_out", 0.0), f.get("cheek_puff", 0.0), f.get("wink", 0.0) * 0.9)
        if not cake and f["w"] * f["h"] >= 0.006:
            s = max(s, f.get("pucker", 0.0) * 0.8)
        best = max(best, s)
    return _clip(0.8 * best + 0.2 * p.overall) if best >= 0.5 else 0.0


def _couple_faces(p: TagPhoto) -> list[dict] | None:
    faces = [f for f in p.faces if f["w"] * f["h"] >= 0.003]
    if len(faces) != 2 or len(p.faces) > 3:
        return None
    a, b = faces
    if not _pair_close([a["x"], a["y"], a["w"], a["h"]], [b["x"], b["y"], b["w"], b["h"]], 2.2):
        return None
    if min(a["eyes_open"], b["eyes_open"]) < 0.5 or max(a.get("yaw", 0), b.get("yaw", 0)) > 0.45:
        return None
    return faces


def score_couples(p: TagPhoto) -> float:
    faces = _couple_faces(p)
    if not faces:
        return 0.0
    return _clip(0.6 * p.overall + 0.4 * sum(f["smile"] for f in faces) / 2)


def score_selfies(p: TagPhoto) -> float:
    faces = _big_faces(p, 0.0)
    if not faces:
        return 0.0
    big = [f for f in faces if f["h"] >= 0.22]
    if p.front_camera and big:
        return _clip(0.6 + 0.4 * p.overall)
    # several big faces squeezed into the frame, close to the camera
    if len(big) >= 2 and all(f["h"] >= 0.15 for f in faces[:4]):
        return _clip(0.4 + 0.3 * p.overall + 0.3 * (p.metrics.get("smile") or 0))
    return 0.0


def score_jumps(p: TagPhoto) -> float:
    top = max((q.get("jump", 0.0) for q in p.scene.get("poses", [])), default=0.0)
    return _clip(0.75 * top + 0.25 * p.overall) if top >= 0.55 else 0.0


def score_pets(p: TagPhoto) -> float:
    pets = p.objects("dog", "cat", min_score=0.5)
    return _clip(0.5 * max(o["score"] for o in pets) + 0.5 * p.overall) if pets else 0.0


def score_phones(p: TagPhoto) -> float:
    phones = p.objects("cell phone", min_score=0.45)
    if not phones or len(p.faces) < 2:
        return 0.0
    near = [f for f in p.faces for ph in phones if _pair_close([f["x"], f["y"], f["w"], f["h"]], ph["box"], 3.0)]
    return _clip(0.4 * max(o["score"] for o in phones) + 0.2 * min(len(near), 3) / 3 + 0.4 * p.overall) if near else 0.0


def score_drinks(p: TagPhoto) -> float:
    # glasses on a dinner table are part of the meal, not a drinks moment
    if score_cheers(p) >= 0.4 or not p.faces or p.objects(*FOOD, min_score=0.4) or score_feast(p) >= 0.4:
        return 0.0
    drinks = [o for o in p.objects(*DRINKS, min_score=0.5)]
    # in someone's hand: near a face, not far below on a table
    held = [d for d in drinks if any(abs((f["x"] + f["w"] / 2) - (d["box"][0] + d["box"][2] / 2)) < 3 * f["w"]
                                     and d["box"][1] - (f["y"] + f["h"]) < 4 * f["h"] for f in p.faces)]
    return _clip(0.4 * max(o["score"] for o in held) + 0.3 * p.overall + 0.3 * (p.metrics.get("smile") or 0)) \
        if held else 0.0


def score_table_talk(p: TagPhoto) -> float:
    if not p.objects("dining table", min_score=0.45) or len(p.faces) < 3:
        return 0.0
    smile = p.metrics.get("smile") or 0
    if smile < 0.35:
        return 0.0
    return _clip(0.4 * smile + 0.2 * min(len(p.faces), 6) / 6 + 0.4 * p.overall)


def score_venue(p: TagPhoto) -> float:
    people = p.objects("person", min_score=0.4)
    if len(people) < 6 or max(o["box"][3] for o in people) > 0.45 or any(f["h"] > 0.12 for f in p.faces):
        return 0.0
    return _clip(0.5 * p.aesthetic + 0.3 * p.overall + 0.2 * min(len(people), 15) / 15)


def score_table_settings(p: TagPhoto) -> float:
    if p.faces or p.objects("person", min_score=0.5) or not p.objects("dining table", min_score=0.4):
        return 0.0
    things = p.objects("cup", "wine glass", "fork", "knife", "spoon", "bowl", "vase", "bottle", min_score=0.4)
    return _clip(0.3 * min(len(things), 6) / 6 + 0.3 * p.aesthetic + 0.4 * p.overall) if len(things) >= 2 else 0.0


def score_golden_hour(p: TagPhoto) -> float:
    w = p.scene.get("warmth", 0.0) or 0.0
    b = p.metrics.get("brightness") or 0.5
    if w < 0.18 or not 0.25 <= b <= 0.7:
        return 0.0
    if p.hour is not None and not 16 <= p.hour <= 19:
        return 0.0
    if p.hour is None and w < 0.28:  # without a time, only clearly golden light counts
        return 0.0
    return _clip(0.5 * min(w / 0.35, 1) + 0.5 * p.overall)


def score_night(p: TagPhoto) -> float:
    b = p.metrics.get("brightness") or 0.5
    late = p.hour is not None and (p.hour >= 19 or p.hour <= 4)
    if not (late and b < 0.4) and b >= 0.22:
        return 0.0
    return _clip(0.4 + 0.6 * p.overall) if p.overall >= 0.35 else 0.0


def colour_theme(photos: list[TagPhoto]) -> tuple[int | None, list[Hit]]:
    """The event's main outfit colour, if a clear one exists, and the photos where most people wear it."""
    counts: dict[int, int] = {}
    total = 0
    for p in photos:
        for hue in p.scene.get("outfits", []):
            if hue >= 0:
                counts[hue] = counts.get(hue, 0) + 1
                total += 1
    if total < 12:
        return None, []
    hue, n = max(counts.items(), key=lambda kv: kv[1])
    if n < 0.4 * total:  # no dress code: colours are spread out
        return None, []
    hits = []
    for p in photos:
        o = [h for h in p.scene.get("outfits", []) if h >= 0]
        share = sum(1 for h in o if h == hue) / len(o) if o else 0
        if len(o) >= 2 and share >= 0.6:
            hits.append(Hit(p.id, round(_clip(0.5 * share + 0.5 * p.overall), 4)))
    return hue, sorted(hits, key=lambda h: -h.score)


MOMENT_SCORERS = {"cake": (score_cake, 0.4), "dance": (score_dance, 0.45), "group": (score_group, 0.45),
                  "cheers": (score_cheers, 0.4), "feast": (score_feast, 0.4), "candid": (score_candid, 0.4),
                  "details": (score_details, 0.5), "candles": (score_candles, 0.4),
                  "couple_dance": (score_couple_dance, 0.45), "group_dance": (score_group_dance, 0.45),
                  "laughs": (score_laughs, 0.45), "surprise": (score_surprise, 0.4),
                  "excitement": (score_excitement, 0.45), "silly": (score_silly, 0.45),
                  "couples": (score_couples, 0.5), "selfies": (score_selfies, 0.45), "jumps": (score_jumps, 0.45),
                  "pets": (score_pets, 0.4), "phones": (score_phones, 0.4), "drinks": (score_drinks, 0.45),
                  "table_talk": (score_table_talk, 0.45), "venue": (score_venue, 0.45),
                  "table_settings": (score_table_settings, 0.45), "golden_hour": (score_golden_hour, 0.45),
                  "night": (score_night, 0.45)}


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


def laugh_candidates(p: TagPhoto) -> list[AwardPick]:
    return [AwardPick(p.id, _face_box(f), _clip(0.8 * _laugh(f) / 0.6 + 0.2 * p.overall))
            for f in _big_faces(p, 0.004) if _laugh(f) >= 0.3]


def couple_candidates(p: TagPhoto) -> list[AwardPick]:
    faces = _couple_faces(p)
    if not faces:
        return []
    a, b = faces
    x0, y0 = min(a["x"], b["x"]), min(a["y"], b["y"])
    x1, y1 = max(a["x"] + a["w"], b["x"] + b["w"]), max(a["y"] + a["h"], b["y"] + b["h"])
    return [AwardPick(p.id, [round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)],
                      _clip(score_couples(p)))]


AWARD_SCORERS = {"best_dancer": dancer_candidates, "smile": smile_candidates, "loudest_laugh": laugh_candidates,
                 "best_couple": couple_candidates}


# ------------------------------------------------------------------ run
def run_detector(key: str, photos: list[TagPhoto]) -> tuple[list[Hit], AwardPick | None]:
    """Photos for one tag, best first, and for awards the suggested holder."""
    det = DETECTORS[key]
    if key == "best_photos":
        best = sorted((p for p in photos if p.is_best), key=lambda p: (p.rank or 1e9))
        return [Hit(p.id, round(p.overall, 4)) for p in best], None

    usable = [p for p in photos if _usable(p) and not p.duplicate]
    if key == "colour_theme":
        return colour_theme(usable)[1][: det.limit], None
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
