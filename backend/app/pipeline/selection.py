"""Duplicate grouping, moment detection and best-photo selection."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import numpy as np


@dataclass
class Item:
    id: str
    phash: str
    hist: list[float]
    taken_at: datetime | None
    order: int
    overall: float
    faces: int
    issues: list[str]
    metrics: dict
    center_hist: list[float] | None = None  # colours of the middle of the frame (the subject)


def phash_distance(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def hist_similarity(a: list[float], b: list[float]) -> float:
    return float(np.minimum(np.asarray(a), np.asarray(b)).sum())


def group_duplicates(items: list[Item]) -> dict[str, int]:
    """Union-find over near-duplicate pairs. Returns photo id -> group index."""
    parent = list(range(len(items)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    hashes = [int(it.phash, 16) for it in items]
    hists = np.asarray([it.hist for it in items]) if items else np.zeros((0, 1))
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            d = bin(hashes[i] ^ hashes[j]).count("1")
            if d > 34:
                continue
            ti, tj = items[i].taken_at, items[j].taken_at
            dt = abs((ti - tj).total_seconds()) if ti is not None and tj is not None else None
            sim = float(np.minimum(hists[i], hists[j]).sum())
            same_people = abs(items[i].faces - items[j].faces) <= (1 if max(items[i].faces, items[j].faces) >= 4 else 0)
            # Burst / pose series: same scene, same people, seconds apart. Small reframing
            # moves the perceptual hash a lot, so rely on time + colour + face count here.
            ci, cj = items[i].center_hist, items[j].center_hist
            same_subject = bool(ci) and bool(cj) and hist_similarity(ci, cj) >= 0.85
            burst = dt is not None and dt <= 30 and sim >= 0.82 and d <= 34 and same_people and same_subject
            if d <= 8 or (d <= 14 and sim >= 0.8) or (dt is not None and dt <= 20 and d <= 20 and sim >= 0.85) or burst:
                parent[find(i)] = find(j)
    roots: dict[int, int] = {}
    return {it.id: roots.setdefault(find(i), len(roots)) for i, it in enumerate(items)}


def assign_moments(items: list[Item], gap_minutes: float = 8.0) -> dict[str, int]:
    """Split the event into moments using capture-time gaps (falls back to upload order)."""
    timed = sorted((it for it in items if it.taken_at), key=lambda it: it.taken_at)
    out: dict[str, int] = {}
    m = 0
    prev = None
    for it in timed:
        if prev is not None and (it.taken_at - prev).total_seconds() > gap_minutes * 60:
            m += 1
        out[it.id] = m
        prev = it.taken_at
    untimed = sorted((it for it in items if not it.taken_at), key=lambda it: it.order)
    if untimed:
        base = m + 1 if timed else 0
        chunk = max(8, len(untimed) // 10)
        for k, it in enumerate(untimed):
            out[it.id] = base + k // chunk
    return out


def default_target(n: int) -> int:
    """About 1 in 6 photos (the PRD's 50-of-300), at least 5 when available."""
    return min(n, max(5, round(n / 6)))


def _similarity(a: Item, b: Item) -> float:
    g = hist_similarity(a.hist, b.hist)
    if a.center_hist and b.center_hist:
        return 0.4 * g + 0.6 * hist_similarity(a.center_hist, b.center_hist)
    return g


def _face_bucket(n: int) -> int:
    return 0 if n == 0 else 1 if n == 1 else 2 if n <= 3 else 3


def explain(it: Item) -> str:
    m = it.metrics
    parts = []
    if m.get("sharpness", 0) > 0.75:
        parts.append("sharp")
    if m.get("exposure", 0) > 0.7:
        parts.append("well exposed")
    if m.get("composition", 0) > 0.7:
        parts.append("well composed")
    if it.faces:
        if (m.get("smile") or 0) > 0.45:
            parts.append(f"{it.faces} smiling face{'s' if it.faces > 1 else ''}")
        else:
            parts.append(f"{it.faces} face{'s' if it.faces > 1 else ''}")
        if (m.get("min_eyes_open") or 0) > 0.6:
            parts.append("eyes open")
    return ", ".join(parts).capitalize() or "Best of its moment"


def select_best(items: list[Item], dup_groups: dict[str, int], moments: dict[str, int],
                target: int) -> tuple[list[str], dict[str, str], dict[str, str]]:
    """Greedy selection balancing score, variety and moment coverage.

    Returns (selected ids in rank order, duplicate_of map, reason map).
    """
    by_group: dict[int, list[Item]] = {}
    for it in items:
        by_group.setdefault(dup_groups[it.id], []).append(it)
    duplicate_of: dict[str, str] = {}
    reps: list[Item] = []
    for group in by_group.values():
        group.sort(key=lambda it: -it.overall)
        reps.append(group[0])
        for other in group[1:]:
            duplicate_of[other.id] = group[0].id

    candidates = [it for it in reps if it.overall >= 0.3 and "blurry" not in it.issues]
    if len(candidates) < min(target, len(reps)):  # small/poor sets: relax the floor
        extra = sorted((it for it in reps if it not in candidates), key=lambda it: -it.overall)
        candidates += extra[: min(target, len(reps)) - len(candidates)]

    selected: list[Item] = []
    reasons: dict[str, str] = {}
    covered_moments: set[int] = set()
    bucket_counts = [0, 0, 0, 0]
    pool = list(candidates)
    with_faces = sum(1 for it in reps if it.faces)
    no_face_cap = max(2, round(0.1 * target)) if with_faces >= 0.5 * len(reps) else target
    while pool and len(selected) < target:
        if sum(1 for s in selected if not s.faces) >= no_face_cap:
            pool = [it for it in pool if it.faces]
            if not pool:
                break
        best, best_val = None, -1e9
        for it in pool:
            val = it.overall
            if selected:
                # only near-repeats are penalised; a shared backdrop alone is fine
                val -= 0.6 * max(0.0, max(_similarity(it, s) for s in selected) - 0.75)
            if moments.get(it.id) not in covered_moments:
                val += 0.08
            b = _face_bucket(it.faces)
            share = bucket_counts[b] / max(1, len(selected))
            val -= 0.05 * share
            if val > best_val:
                best, best_val = it, val
        pool.remove(best)
        selected.append(best)
        covered_moments.add(moments.get(best.id))
        bucket_counts[_face_bucket(best.faces)] += 1
        reasons[best.id] = explain(best)
    selected.sort(key=lambda it: -it.overall)
    return [it.id for it in selected], duplicate_of, reasons
