import io
import time
import zipfile

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import jpeg, scene

client = TestClient(app)


def _wait_done(event_id, timeout=120):
    t = time.time()
    while time.time() - t < timeout:
        ev = client.get(f"/events/{event_id}").json()
        if ev["status"] in ("done", "error"):
            return ev
        time.sleep(0.3)
    raise AssertionError("processing timed out")


def test_full_event_flow():
    ev = client.post("/events", json={"name": "Sahaj's birthday", "event_type": "birthday"}).json()
    eid = ev["id"]
    files = []
    for i in range(10):
        img = scene(500 + i)
        files.append(("files", (f"IMG_{i}.jpg", jpeg(img), "image/jpeg")))
        if i < 3:  # near-duplicate burst shots
            files.append(("files", (f"IMG_{i}b.jpg", jpeg(np.roll(img, 5, axis=1)), "image/jpeg")))
    files.append(("files", ("blurry.jpg", jpeg(cv2.GaussianBlur(scene(999), (0, 0), 8)), "image/jpeg")))
    files.append(("files", ("again.jpg", jpeg(scene(500)), "image/jpeg")))  # exact duplicate of IMG_0
    files.append(("files", ("notes.txt", b"hello", "text/plain")))
    r = client.post(f"/events/{eid}/photos", files=files)
    assert r.status_code == 201, r.text
    body = r.json()
    assert len(body["added"]) == 14
    reasons = {s["filename"]: s["reason"] for s in body["skipped"]}
    assert "exact duplicate" in reasons["again.jpg"]
    assert "not a supported image" in reasons["notes.txt"]

    assert client.post(f"/events/{eid}/process").status_code == 202
    ev = _wait_done(eid)
    assert ev["status"] == "done", ev
    assert ev["duplicate_count"] >= 3
    assert ev["best_count"] == 5  # 14 photos -> auto target 5

    best = client.get(f"/events/{eid}/photos", params={"filter": "best"}).json()
    assert len(best) == 5
    assert all(p["selection_reason"] for p in best)
    assert all(p["edit_style"] == "natural_premium" for p in best)
    names = {p["filename"] for p in best}
    assert "blurry.jpg" not in names
    allp = client.get(f"/events/{eid}/photos").json()
    by_name = {p["filename"]: p for p in allp}
    for i in range(3):
        a, b = by_name[f"IMG_{i}.jpg"], by_name[f"IMG_{i}b.jpg"]
        assert a["duplicate_group"] == b["duplicate_group"]
        assert not (a["is_best"] and b["is_best"])

    pid = best[0]["id"]
    detail = client.get(f"/photos/{pid}").json()
    assert "sharpness" in detail["metrics"] and "hist" not in detail["metrics"]
    for url in (f"/photos/{pid}/thumb", f"/photos/{pid}/original", f"/photos/{pid}/edited",
                f"/photos/{pid}/edited?style=cinematic&intensity=0.5"):
        r = client.get(url)
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg", url
    assert client.get(f"/photos/{pid}/edited?style=nope").status_code == 422

    r = client.put(f"/photos/{pid}/edit", json={"style": "warm_family", "intensity": 0.6}).json()
    assert r["edit_style"] == "warm_family" and r["edit_intensity"] == 0.6
    assert client.put(f"/photos/{pid}/review", json={"status": "approved"}).json()["review_status"] == "approved"
    client.post(f"/events/{eid}/review", json={"photo_ids": [best[1]["id"]], "status": "approved"})

    z = client.get(f"/events/{eid}/export")
    assert z.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert len(names) == 2 and "warm_family" in names[0]

    # changing the target re-runs selection without re-analysing
    ev = client.patch(f"/events/{eid}", json={"target_count": 8}).json()
    assert ev["best_count"] == 8
    ev = client.post(f"/events/{eid}/apply-style", json={"style": "cinematic"}).json()
    assert ev["default_style"] == "cinematic"

    assert client.delete(f"/events/{eid}").status_code == 204
    assert client.get(f"/events/{eid}").status_code == 404


def test_styles_and_validation():
    keys = [s["key"] for s in client.get("/styles").json()]
    assert keys == ["natural_premium", "bright_celebration", "cinematic", "warm_family"]
    assert client.post("/events", json={"name": ""}).status_code == 422
    assert client.post("/events", json={"name": "x", "default_style": "bad"}).status_code == 422
    eid = client.post("/events", json={"name": "Empty"}).json()["id"]
    assert client.post(f"/events/{eid}/process").status_code == 400


def test_api_key_protects_everything_but_health(monkeypatch):
    import app.main as m
    monkeypatch.setattr(m, "API_KEY", "secret")
    assert client.get("/health").status_code == 200
    assert client.get("/styles").status_code == 401
    assert client.get("/styles", headers={"Authorization": "Bearer secret"}).status_code == 200
    assert client.get("/styles?key=secret").status_code == 200
