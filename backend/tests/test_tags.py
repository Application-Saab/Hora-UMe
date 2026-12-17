import time

import numpy as np
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import Event, Photo
from app import tagging
from app.pipeline.scene import dance_features
from app.pipeline.tags import TagPhoto, match_detector, run_detector
from tests.helpers import jpeg, scene

client = TestClient(app)


# ------------------------------------------------------------------ pose maths
def _body(arms_up: bool, knee_bend: bool = False):
    """33 normalised landmarks of a standing person, optionally dancing."""
    pts = np.zeros((33, 2))
    pts[0] = (0.5, 0.15)                       # nose
    pts[11], pts[12] = (0.45, 0.25), (0.55, 0.25)  # shoulders
    pts[23], pts[24] = (0.46, 0.5), (0.54, 0.5)    # hips
    if arms_up:
        pts[13], pts[14] = (0.38, 0.17), (0.62, 0.17)  # elbows above shoulders
        pts[15], pts[16] = (0.33, 0.06), (0.67, 0.12)  # wrists high and out
    else:
        pts[13], pts[14] = (0.44, 0.37), (0.56, 0.37)
        pts[15], pts[16] = (0.44, 0.48), (0.56, 0.48)
    if knee_bend:
        pts[25], pts[26] = (0.40, 0.64), (0.56, 0.66)
        pts[27], pts[28] = (0.47, 0.76), (0.56, 0.84)
    else:
        pts[25], pts[26] = (0.46, 0.67), (0.54, 0.67)
        pts[27], pts[28] = (0.46, 0.84), (0.54, 0.84)
    return pts, np.ones(33)


def test_dance_score_separates_dancing_from_standing():
    standing = dance_features(*_body(False), aspect=1.0)
    dancing = dance_features(*_body(True, knee_bend=True), aspect=1.0)
    assert standing["dance"] < 0.15
    assert dancing["dance"] > 0.6
    assert dancing["arms_up"] > 0.8


# ------------------------------------------------------------------ detectors
def _tp(pid, faces=(), objects=(), poses=(), overall=0.6, **kw):
    m = {"faces_detail": list(faces), "scene": {"v": 1, "objects": list(objects), "poses": list(poses)}}
    m.update(kw.pop("metrics", {}))
    return TagPhoto(id=pid, metrics=m, overall=overall, aesthetic=overall, **kw)


FACE = {"x": 0.4, "y": 0.2, "w": 0.1, "h": 0.14, "eyes_open": 0.95, "smile": 0.9, "sharpness": 0.8, "yaw": 0.05}


def test_detectors_pick_the_right_photos():
    cake = {"label": "cake", "score": 0.8, "box": [0.4, 0.6, 0.2, 0.15]}
    glass = {"label": "wine glass", "score": 0.7, "box": [0.3, 0.2, 0.05, 0.1]}
    dancer = {"box": [0.3, 0.1, 0.3, 0.8], "face": 0, "dance": 0.8}
    photos = [
        _tp("cake", faces=[FACE], objects=[cake]),
        _tp("cake_no_people", objects=[cake]),
        _tp("weak_cake", faces=[FACE], objects=[{**cake, "score": 0.35}]),
        _tp("dance", faces=[FACE], poses=[dancer]),
        _tp("dance_dup", faces=[FACE], poses=[dancer], duplicate=True),
        _tp("still", faces=[FACE], poses=[{**dancer, "dance": 0.1}]),
        _tp("cheers", faces=[FACE], objects=[glass]),
        _tp("glass_on_table", faces=[FACE], objects=[{**glass, "box": [0.3, 0.7, 0.05, 0.1]}]),
        _tp("best", is_best=True, rank=1),
    ]
    hits = lambda key: [h.photo_id for h in run_detector(key, photos)[0]]  # noqa: E731
    assert hits("cake") == ["cake"]
    assert hits("dance") == ["dance"]
    assert hits("cheers") == ["cheers"]
    assert hits("best_photos") == ["best"]

    dancer_hits, holder = run_detector("best_dancer", photos)
    assert holder.photo_id == "dance" and holder.box == [0.4, 0.2, 0.1, 0.14]  # the dancer's face
    assert [h.photo_id for h in dancer_hits] == ["dance"]
    _, smile = run_detector("smile", photos)
    assert smile is not None


def test_custom_tag_names_map_to_detectors():
    assert match_detector("Cake cutting", "moment") == "cake"
    assert match_detector("Best dancer", "award") == "best_dancer"
    assert match_detector("Biggest laugh", "award") == "smile"
    assert match_detector("Family photos", "moment") == "group"
    assert match_detector("Mehndi hands", "moment") is None


# ------------------------------------------------------------------ API
def _wait_done(event_id, timeout=120):
    t = time.time()
    while time.time() - t < timeout:
        ev = client.get(f"/events/{event_id}").json()
        if ev["status"] in ("done", "error"):
            return ev
        time.sleep(0.3)
    raise AssertionError("processing timed out")


def _fake_scene(event_id):
    """Synthetic test photos have no cakes or dancers, so give two of them some."""
    db = SessionLocal()
    try:
        photos = sorted(db.query(Photo).filter(Photo.event_id == event_id).all(), key=lambda p: p.filename)
        a, b = photos[0], photos[1]
        for p, dance in ((a, 0.85), (b, 0.7)):
            p.metrics = {**p.metrics, "faces_detail": [FACE],
                         "scene": {"v": 1, "objects": [{"label": "cake", "score": 0.9, "box": [0.4, 0.6, 0.2, 0.2]}],
                                   "poses": [{"box": [0.3, 0.1, 0.3, 0.8], "face": 0, "dance": dance}]}}
            p.issues, p.duplicate_of = [], None
        db.commit()
        tagging.retag(db, db.get(Event, event_id))
        return a.id, b.id
    finally:
        db.close()


def test_tags_reactions_and_reassigning():
    eid = client.post("/events", json={"name": "Aarav turns 5", "event_type": "birthday"}).json()["id"]
    files = [("files", (f"IMG_{i}.jpg", jpeg(scene(700 + i)), "image/jpeg")) for i in range(8)]
    assert client.post(f"/events/{eid}/photos", files=files).status_code == 201
    client.post(f"/events/{eid}/process")
    assert _wait_done(eid)["status"] == "done"

    tags = {t["key"]: t for t in client.get(f"/events/{eid}/tags").json()}
    assert {"best_photos", "cake", "dance", "best_dancer", "smile", "group"} <= set(tags)
    assert tags["best_photos"]["photo_count"] == client.get(f"/events/{eid}").json()["best_count"]

    a, b = _fake_scene(eid)
    tags = {t["key"]: t for t in client.get(f"/events/{eid}/tags").json()}
    assert tags["cake"]["photo_count"] == 2
    dancer = tags["best_dancer"]
    assert dancer["kind"] == "award" and dancer["holder"]["photo_id"] == a and dancer["holder"]["source"] == "auto"
    tag_photos = client.get(f"/events/{eid}/photos", params={"tag": tags["cake"]["id"]}).json()
    assert {p["id"] for p in tag_photos} == {a, b}

    # guests: same name twice is one guest
    priya = client.post(f"/events/{eid}/guests", json={"name": "Priya"}).json()
    assert client.post(f"/events/{eid}/guests", json={"name": " priya "}).json()["id"] == priya["id"]
    rahul = client.post(f"/events/{eid}/guests", json={"name": "Rahul"}).json()

    # reactions toggle, and need a guest
    tid = dancer["id"]
    r = client.post(f"/tags/{tid}/reactions", json={"guest_id": priya["id"], "emoji": "🔥"}).json()
    assert r == [{"emoji": "🔥", "count": 1, "mine": True, "names": ["Priya"]}]
    client.post(f"/tags/{tid}/reactions", json={"guest_id": rahul["id"], "emoji": "🔥"})
    r = client.post(f"/tags/{tid}/reactions", json={"guest_id": priya["id"], "emoji": "🔥"}).json()
    assert r[0]["count"] == 1 and not r[0]["mine"]
    assert client.post(f"/tags/{tid}/reactions", json={"guest_id": rahul["id"], "emoji": "💩"}).status_code == 422
    pr = client.post(f"/tags/{tags['cake']['id']}/reactions",
                     json={"guest_id": priya["id"], "emoji": "❤️", "photo_id": b}).json()
    assert pr[0]["count"] == 1

    # naming the auto-picked person keeps the reactions
    d = client.put(f"/tags/{tid}/holder", json={"guest_id": rahul["id"], "by_guest_id": priya["id"],
                                                     "mode": "name"}).json()
    assert d["holder"]["guest"]["name"] == "Rahul" and d["holder"]["photo_id"] == a
    assert d["reactions"][0]["count"] == 1
    assert d["activity"][0]["text"] == "Priya said this is Rahul"
    assert client.get(f"/events/{eid}/guests").json()[1]["photo_id"] == a  # Rahul now has a picture

    # reassigning to the person in another photo starts fresh
    box = [0.4, 0.2, 0.1, 0.14]
    d = client.put(f"/tags/{tid}/holder", json={"photo_id": b, "box": box, "by_guest_id": rahul["id"]}).json()
    assert d["holder"]["photo_id"] == b and d["holder"]["guest"] is None and d["reactions"] == []
    assert d["activity"][0]["text"] == "Rahul gave it to the person in this photo instead of Rahul"
    d = client.put(f"/tags/{tid}/holder", json={"guest_id": priya["id"], "photo_id": b, "box": box}).json()
    assert d["holder"]["guest"]["name"] == "Priya"
    # giving it to a guest with no picture: no face is shown for them
    neha = client.post(f"/events/{eid}/guests", json={"name": "Neha"}).json()
    d = client.put(f"/tags/{tid}/holder", json={"guest_id": neha["id"]}).json()
    assert d["holder"]["guest"]["name"] == "Neha" and d["holder"]["photo_id"] is None
    assert d["activity"][0]["text"] == "Someone gave it to Neha instead of Priya"
    d = client.put(f"/tags/{tid}/holder", json={"guest_id": priya["id"], "photo_id": b, "box": box}).json()

    # moment tags can't be reassigned; removing a photo sticks after re-tagging
    assert client.put(f"/tags/{tags['cake']['id']}/holder", json={"guest_id": priya["id"]}).status_code == 422
    d = client.delete(f"/tags/{tags['cake']['id']}/photos/{b}", params={"guest_id": priya["id"]}).json()
    assert [p["photo_id"] for p in d["photos"]] == [a]
    db = SessionLocal()
    tagging.retag(db, db.get(Event, eid))
    db.close()
    detail = client.get(f"/tags/{tags['cake']['id']}").json()
    assert [p["photo_id"] for p in detail["photos"]] == [a]
    # a guest-assigned award is not re-picked by UMe
    assert client.get(f"/tags/{tid}").json()["holder"]["guest"]["name"] == "Priya"

    # custom tags: a known name is filled automatically, others are tagged by hand
    c = client.post(f"/events/{eid}/tags", json={"name": "Cake cutting", "guest_id": priya["id"]}).json()
    assert c["detector"] == "cake" and c["emoji"] == "🎂" and len(c["photos"]) == 2
    m = client.post(f"/events/{eid}/tags", json={"name": "Mehndi hands", "emoji": "🖐️"}).json()
    assert m["detector"] is None and m["photos"] == []
    assert client.post(f"/events/{eid}/tags", json={"name": "mehndi hands"}).status_code == 409
    m = client.post(f"/tags/{m['id']}/photos", json={"photo_id": b, "guest_id": rahul["id"]}).json()
    assert m["photos"][0]["added_by"] == "Rahul"

    pt = client.get(f"/photos/{b}/tags", params={"guest_id": priya["id"]}).json()
    names = [t["name"] for t in pt]
    assert "Mehndi hands" in names and "Best dancer" in names
    assert next(t for t in pt if t["name"] == "Best dancer")["holder_here"]

    crop = client.get(f"/photos/{a}/crop", params={"box": "0.4,0.2,0.1,0.14", "size": 128})
    assert crop.status_code == 200 and crop.headers["content-type"] == "image/jpeg"
    assert client.get(f"/photos/{a}/crop", params={"box": "2,0,1,1"}).status_code == 422

    # deleting a photo or the event cleans up
    assert client.delete(f"/photos/{b}").status_code == 204
    assert client.get(f"/tags/{tid}").json()["holder"]["photo_id"] is None
    assert client.delete(f"/events/{eid}").status_code == 204
    assert client.get(f"/tags/{tid}").status_code == 404
