"""Download the open-source models UMe uses. Works on Windows, macOS and Linux.

usage: python download_models.py [TARGET_DIR]
All models allow commercial use (Apache-2.0 / BSD-style licences).
"""
import sys
import urllib.request
from pathlib import Path

MP = "https://storage.googleapis.com/mediapipe-models"
CV = "https://raw.githubusercontent.com/opencv/opencv/4.x/data/haarcascades"
MODELS = {
    "face_landmarker.task": f"{MP}/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
    "selfie_segmenter.tflite": f"{MP}/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite",
    "haarcascade_frontalface_default.xml": f"{CV}/haarcascade_frontalface_default.xml",
}

target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "models"
target.mkdir(parents=True, exist_ok=True)
for name, url in MODELS.items():
    dest = target / name
    if dest.exists() and dest.stat().st_size > 0:
        print(f"ok        {name}")
        continue
    print(f"download  {name}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(dest)
print(f"models ready in {target}")
