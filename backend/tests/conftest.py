import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="ume-test-")
os.environ["UME_DATA_DIR"] = _tmp
os.environ.setdefault("UME_WORKERS", "2")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
