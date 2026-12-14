"""Runtime configuration, read from environment variables."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("UME_DATA_DIR", BASE_DIR / "data"))
MODELS_DIR = Path(os.environ.get("UME_MODELS_DIR", BASE_DIR / "models"))
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DATA_DIR / 'ume.db'}")
ANALYSIS_MAX_SIDE = int(os.environ.get("UME_ANALYSIS_MAX_SIDE", "1024"))
PREVIEW_MAX_SIDE = int(os.environ.get("UME_PREVIEW_MAX_SIDE", "1600"))
THUMB_MAX_SIDE = int(os.environ.get("UME_THUMB_MAX_SIDE", "480"))
WORKERS = int(os.environ.get("UME_WORKERS", str(max(1, (os.cpu_count() or 2) - 1))))
MAX_UPLOAD_MB = int(os.environ.get("UME_MAX_UPLOAD_MB", "40"))

DATA_DIR.mkdir(parents=True, exist_ok=True)
MAX_VIDEO_MB = int(os.environ.get("UME_MAX_VIDEO_MB", "600"))
VIDEO_WORKERS = int(os.environ.get("UME_VIDEO_WORKERS", "1"))
