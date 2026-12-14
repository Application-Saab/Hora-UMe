"""Per-phone calibration learned from real events.

When several different phones photograph the same event, they are shooting
the same people under the same light. So if one model's photos come out
consistently darker, cooler or more saturated than the other phones' photos at
the same events, that difference belongs to the phone, not the scene.

For every phone model, and every event where it shot alongside other models,
we compare its photos with the other phones' photos at that event, then take
the median over events. The result is a small correction the app adds on top
of its built-in profile (bounded, and trusted more as samples grow).

Corrections are cumulative: each photo records the calibration that was
already applied when it was taken, so the server always estimates the full
correction, not just the change since last time.
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Photo

MIN_EVENT_PHOTOS = 3  # per model per event


def _applied(c: dict) -> dict:
    a = c.get("calibration") or {}
    return {
        "exposure_ev": float(a.get("exposure_ev", 0) or 0),
        "warmth": float(a.get("warmth", 0) or 0),
        "tint": float(a.get("tint", 0) or 0),
        "saturation": float(a.get("saturation", 1) or 1),
    }


def compute(db: Session) -> list[dict]:
    rows = db.execute(select(Photo.event_id, Photo.capture).where(Photo.capture.is_not(None))).all()
    by_event: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    labels: dict[str, str] = {}
    for event_id, cap in rows:
        if not isinstance(cap, dict) or cap.get("source") != "ume-camera" or not cap.get("stats"):
            continue
        dev = cap.get("device") or {}
        key = dev.get("model_key")
        if not key:
            continue
        labels[key] = dev.get("label") or key
        by_event[event_id][key].append(cap)

    per_model: dict[str, list[dict]] = defaultdict(list)
    for event_id, models in by_event.items():
        models = {k: v for k, v in models.items() if len(v) >= MIN_EVENT_PHOTOS}
        if len(models) < 2:
            continue

        def med(stats, f):
            vals = [s[f] for s in stats if s.get(f) is not None]
            return float(np.median(vals)) if vals else None

        # The event's reference is the median of the phones' own medians, so the
        # majority of phones defines "normal" and one odd phone can't skew it.
        fields_ = ("y_median", "neutral_a", "neutral_b", "chroma")
        model_meds = {k: {f: med([c["stats"] for c in v], f) for f in fields_} for k, v in models.items()}
        ref = {}
        for f in fields_:
            vals = [m[f] for m in model_meds.values() if m[f] is not None]
            ref[f] = float(np.median(vals)) if len(vals) >= 2 else None
        for key, caps in models.items():
            mine = model_meds[key]
            y_m, y_o = mine["y_median"], ref["y_median"]
            a_m, a_o = mine["neutral_a"], ref["neutral_a"]
            b_m, b_o = mine["neutral_b"], ref["neutral_b"]
            c_m, c_o = mine["chroma"], ref["chroma"]
            applied = {k: float(np.mean([_applied(c)[k] for c in caps])) for k in ("exposure_ev", "warmth", "tint", "saturation")}
            per_model[key].append({
                "n": len(caps),
                "exposure_ev": applied["exposure_ev"] + (math.log2(y_o / y_m) if y_m and y_o else 0.0),
                # LAB b+ is yellow/warm: a phone that renders warmer than the others needs negative warmth.
                "warmth": applied["warmth"] + ((b_o - b_m) if b_m is not None and b_o is not None else 0.0),
                "tint": applied["tint"] + ((a_o - a_m) / 0.8 if a_m is not None and a_o is not None else 0.0),
                "saturation": applied["saturation"] * ((c_o / c_m) if c_m and c_o else 1.0),
            })

    out = []
    for key, items in per_model.items():
        out.append({
            "model_key": key,
            "label": labels.get(key, key),
            "samples": int(sum(i["n"] for i in items)),
            "events": len(items),
            "exposure_ev": round(float(np.clip(np.median([i["exposure_ev"] for i in items]), -1, 1)), 3),
            "warmth": round(float(np.clip(np.median([i["warmth"] for i in items]), -8, 8)), 2),
            "tint": round(float(np.clip(np.median([i["tint"] for i in items]), -6, 6)), 2),
            "saturation": round(float(np.clip(np.median([i["saturation"] for i in items]), 0.7, 1.3)), 3),
        })
    return sorted(out, key=lambda r: -r["samples"])
