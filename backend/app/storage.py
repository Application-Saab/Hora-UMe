"""File storage. Local disk now; the interface is small so an S3-compatible
backend can replace it without touching the rest of the app."""
from __future__ import annotations

from pathlib import Path

from .config import DATA_DIR


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root

    def path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("invalid storage key")
        return p

    def put(self, key: str, data: bytes) -> None:
        p = self.path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(p)

    def get(self, key: str) -> bytes:
        return self.path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self.path(key).exists()

    def delete_prefix(self, prefix: str) -> None:
        import shutil

        p = self.path(prefix)
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        elif p.exists():
            p.unlink()


storage = LocalStorage(DATA_DIR / "files")


def original_key(event_id: str, photo_id: str) -> str:
    return f"events/{event_id}/original/{photo_id}"


def thumb_key(event_id: str, photo_id: str) -> str:
    return f"events/{event_id}/thumb/{photo_id}.jpg"


def edit_cache_key(event_id: str, photo_id: str, style: str, intensity: float, size: str) -> str:
    return f"events/{event_id}/edits/{photo_id}_{style}_{round(intensity * 100)}_{size}.jpg"


def video_key(event_id: str, video_id: str, kind: str) -> str:
    """kind: 'original', 'processed.mp4' or 'thumb.jpg'."""
    return f"events/{event_id}/videos/{video_id}/{kind}"
