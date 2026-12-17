import json
import time

import cv2
import numpy as np
from fastapi.testclient import TestClient

from app import imageio
from app.main import app
from app.pipeline.night import merge_burst
from tests.helpers import jpeg, scene
from tests.test_video import make_clip

client = TestClient(app)


def _event(name="Camera test"):
    return client.post("/events", json={"name": name, "event_type": "birthday"}).json()["id"]


def _noisy(img, rng, sigma=22.0):
    return np.clip(img.astype(np.float32) + rng.normal(0, sigma, img.shape), 0, 255).astype(np.uint8)


def test_night_merge_cuts_noise_aligns_and_avoids_ghosts():
    rng = np.random.default_rng(7)
    clean = scene(42, 800, 600)
    frames = []
    for i in range(5):
        m = np.float32([[1, 0, rng.uniform(-6, 6)], [0, 1, rng.uniform(-6, 6)]]) if i else np.float32([[1, 0, 0], [0, 1, 0]])
        f = cv2.warpAffine(clean, m, (800, 600), borderMode=cv2.BORDER_REFLECT)
        if i == 3:  # someone walks through one frame
            cv2.rectangle(f, (300, 200), (420, 380), (0, 0, 255), -1)
        frames.append(_noisy(f, rng))
    merged, info = merge_burst(frames)
    assert info["merged"] >= 4
    ref = frames[info["reference"]]
    # Compare against the clean scene shifted like the reference frame (frame 0 has no shift).
    inner = (slice(40, 560), slice(40, 760))
    if info["reference"] == 0:
        err_ref = np.abs(ref[inner].astype(float) - clean[inner]).mean()
        err_merged = np.abs(merged[inner].astype(float) - clean[inner]).mean()
        assert err_merged < err_ref * 0.7, (err_ref, err_merged)
    # No red ghost from the passer-by.
    patch = merged[220:360, 320:400].astype(float)
    assert (patch[..., 2] - patch[..., 1]).mean() < 60


def test_capture_upload_applies_look_on_server_and_keeps_metadata():
    eid = _event()
    cap = {
        "source": "ume-camera", "look_version": "ume-look-1", "look_applied": False,
        "look": {"warmth": 4, "contrast": 0.2}, "captured_at": "2026-12-14T18:30:05Z",
        "device": {"model_key": "samsung|sm s928b", "label": "Galaxy S24 Ultra"},
        "scene": {"level": "indoor", "light": "warm"},
    }
    img = scene(11)
    r = client.post(f"/events/{eid}/photos", files=[("files", ("cam.jpg", jpeg(img), "image/jpeg"))],
                    data={"capture": json.dumps(cap)})
    assert r.status_code == 201, r.text
    p = r.json()["added"][0]
    assert p["capture"]["look_applied"] == "server"
    assert p["capture"]["stats"]["y_median"] > 0
    assert p["taken_at"].startswith("2026-12-14T18:30:05")
    stored = imageio.pil_to_bgr(imageio.open_image(client.get(f"/photos/{p['id']}/original?size=900").content))
    assert np.abs(stored.astype(float) - img).mean() > 2  # the look changed the pixels


def test_capture_metadata_is_validated():
    eid = _event()
    r = client.post(f"/events/{eid}/photos", files=[("files", ("a.jpg", jpeg(scene(1)), "image/jpeg"))],
                    data={"capture": "{not json"})
    assert r.status_code == 422


def test_portrait_without_a_person_is_left_alone():
    eid = _event()
    cap = {"source": "ume-camera", "look_applied": True, "portrait": True}
    r = client.post(f"/events/{eid}/photos", files=[("files", ("p.jpg", jpeg(scene(12)), "image/jpeg"))],
                    data={"capture": json.dumps(cap)})
    assert r.status_code == 201
    assert r.json()["added"][0]["capture"]["portrait_result"]["applied"] is False


def test_burst_endpoint_makes_one_night_photo():
    eid = _event()
    rng = np.random.default_rng(3)
    base = scene(13)
    files = [("files", (f"n{i}.jpg", jpeg(_noisy(base, rng)), "image/jpeg")) for i in range(4)]
    cap = {"source": "ume-camera", "look_applied": False, "look": {}, "mode": "night"}
    r = client.post(f"/events/{eid}/bursts", files=files, data={"capture": json.dumps(cap)})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["filename"].endswith("_night.jpg")
    assert body["capture"]["night"]["merged"] == 4
    assert client.get(f"/events/{eid}").json()["photo_count"] == 1
    assert client.post(f"/events/{eid}/bursts", files=files[:1]).status_code == 422
    assert client.post(f"/events/{eid}/bursts", files=files, data={"capture": json.dumps(cap)}).status_code == 409


def test_video_upload_process_and_stream(tmp_path):
    eid = _event()
    clip = tmp_path / "clip.mp4"
    make_clip(clip, n=45)
    cap = {"source": "ume-camera", "look": {"warmth": 2}, "look_applied": False}
    r = client.post(f"/events/{eid}/videos", files={"file": ("clip.mp4", clip.read_bytes(), "video/mp4")},
                    data={"capture": json.dumps(cap)})
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    t = time.time()
    while time.time() - t < 120:
        v = client.get(f"/videos/{vid}").json()
        if v["status"] in ("done", "error"):
            break
        time.sleep(0.3)
    assert v["status"] == "done", v
    assert v["metrics"]["stabilised"] is True
    assert v["duration"] > 1.4
    assert client.get(f"/events/{eid}").json()["video_count"] == 1
    assert client.get(f"/videos/{vid}/thumb").headers["content-type"] == "image/jpeg"
    part = client.get(f"/videos/{vid}/file", headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100
    assert client.post(f"/events/{eid}/videos", files={"file": ("again.mp4", clip.read_bytes(), "video/mp4")}).status_code == 409
    assert client.delete(f"/videos/{vid}").status_code == 204
    assert client.get(f"/events/{eid}/videos").json() == []


def test_calibration_learns_a_darker_phone_from_shared_events():
    cal_before = {r["model_key"]: r for r in client.get("/camera/profiles").json()}
    assert "dim|phone" not in cal_before
    for e in range(2):
        eid = _event(f"Party {e}")
        for k, (model, gain) in enumerate((("dim|phone", 0.7), ("ref|phone", 1.0), ("ref2|phone", 1.0))):
            rng = np.random.default_rng(k)
            for i in range(4):
                # same scenes for every phone (it's one party), each with its own sensor noise
                img = scene(100 + e * 10 + i).astype(np.float32) * gain + rng.normal(0, 2, (600, 900, 3))
                img = np.clip(img, 0, 255).astype(np.uint8)
                cap = {"source": "ume-camera", "look_applied": True, "device": {"model_key": model, "label": model}}
                client.post(f"/events/{eid}/photos", files=[("files", (f"{model}{i}.jpg", jpeg(img), "image/jpeg"))],
                            data={"capture": json.dumps(cap)})
    cal = {r["model_key"]: r for r in client.get("/camera/profiles").json()}
    dim = cal["dim|phone"]
    assert dim["events"] == 2 and dim["samples"] == 8
    assert 0.6 < dim["exposure_ev"] <= 1.0, dim  # 0.7x brightness in sRGB is about +0.75 EV darker
    assert abs(cal["ref|phone"]["exposure_ev"]) < 0.3


def test_old_database_gets_the_new_column(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from app import db as dbmod

    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE photos (id VARCHAR(32) PRIMARY KEY)"))
    orig = dbmod.engine
    dbmod.engine = eng
    try:
        dbmod.ensure_columns()
        dbmod.ensure_columns()  # idempotent
    finally:
        dbmod.engine = orig
    assert "capture" in {c["name"] for c in inspect(eng).get_columns("photos")}
