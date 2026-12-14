"""Run the UMe Phase 1 pipeline on a folder of photos, without the API.

usage: python scripts/run_folder.py PHOTO_DIR OUT_DIR [--target N] [--style KEY]
Writes OUT_DIR/results.json, thumbnails, and edited previews of the best picks.
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app import imageio  # noqa: E402
from app.pipeline.analysis import analyze  # noqa: E402
from app.pipeline.editing import STYLES, edit  # noqa: E402
from app.pipeline.selection import Item, assign_moments, default_target, group_duplicates, select_best  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("src")
ap.add_argument("out")
ap.add_argument("--target", type=int)
ap.add_argument("--style", default="natural_premium")
ap.add_argument("--workers", type=int, default=4)
ap.add_argument("--all-styles", action="store_true", help="render every style for the top picks")
args = ap.parse_args()

src, out = Path(args.src), Path(args.out)
(out / "thumb").mkdir(parents=True, exist_ok=True)
(out / "edit").mkdir(parents=True, exist_ok=True)
files = sorted(p for p in src.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".heic"})


def work(p: Path):
    data = p.read_bytes()
    img = imageio.open_image(data)
    small = imageio.fit(img, 1024)
    a = analyze(small)
    imageio.fit(img, 480).save(out / "thumb" / f"{p.stem}.jpg", quality=82)
    return p, a, imageio.capture_time(data), img.size


t0 = time.time()
with ThreadPoolExecutor(args.workers) as pool:
    results = list(pool.map(work, files))
t_analyse = time.time() - t0

items = [Item(p.stem, a.phash, a.color_hist, taken, i, a.overall, len(a.faces), a.issues, a.metrics, a.center_hist)
         for i, (p, a, taken, _) in enumerate(results)]
groups = group_duplicates(items)
moments = assign_moments(items)
target = args.target or default_target(len(items))
selected, dup_of, reasons = select_best(items, groups, moments, target)
rank = {pid: i + 1 for i, pid in enumerate(selected)}


def render(p: Path, a, style: str, size: int):
    img = imageio.fit(imageio.open_image(p.read_bytes()), size)
    return imageio.bgr_to_pil(edit(imageio.pil_to_bgr(img), style, 0.8, a.metrics))


by_id = {p.stem: (p, a) for p, a, _, _ in results}
t1 = time.time()
for pid in selected:
    p, a = by_id[pid]
    render(p, a, args.style, 1400).save(out / "edit" / f"{pid}_{args.style}.jpg", quality=86)
    imageio.fit(imageio.open_image(p.read_bytes()), 1400).save(out / "edit" / f"{pid}_original.jpg", quality=86)
    if args.all_styles and rank[pid] <= 6:
        for s in STYLES:
            if s != args.style:
                render(p, a, s, 1400).save(out / "edit" / f"{pid}_{s}.jpg", quality=86)
t_edit = time.time() - t1

rows = []
for (p, a, taken, size), it in zip(results, items):
    rows.append({
        "id": it.id, "file": p.name, "taken_at": taken.isoformat() if taken else None, "size": size,
        "overall": a.overall, "quality": a.quality, "aesthetic": a.aesthetic, "moment": a.moment,
        "faces": len(a.faces), "issues": a.issues, "group": groups[it.id], "moment_index": moments[it.id],
        "duplicate_of": dup_of.get(it.id), "rank": rank.get(it.id), "reason": reasons.get(it.id),
        "metrics": {k: v for k, v in a.metrics.items() if k != "hist"},
    })
summary = {
    "photos": len(rows), "target": target, "selected": len(selected),
    "duplicate_groups": len(set(groups.values())), "set_aside_as_similar": len(dup_of),
    "moments": len(set(moments.values())), "seconds_analysis": round(t_analyse, 1),
    "seconds_editing": round(t_edit, 1), "style": args.style,
}
json.dump({"summary": summary, "photos": rows}, open(out / "results.json", "w"), indent=1, default=str)
print(json.dumps(summary, indent=1))
