#!/usr/bin/env sh
# Downloads the open-source models UMe uses (all Apache-2.0 / BSD-compatible, commercial use allowed).
set -eu
DIR="${1:-$(dirname "$0")/models}"
mkdir -p "$DIR"
MP=https://storage.googleapis.com/mediapipe-models
CV=https://raw.githubusercontent.com/opencv/opencv/4.x/data/haarcascades
fetch() { [ -s "$DIR/$2" ] || curl -fsSL -o "$DIR/$2" "$1"; }
fetch "$MP/face_landmarker/face_landmarker/float16/1/face_landmarker.task" face_landmarker.task
fetch "$MP/image_segmenter/selfie_segmenter/float16/latest/selfie_segmenter.tflite" selfie_segmenter.tflite
# event tags: objects (cake, glasses, food) and body poses (dancing)
fetch "$MP/object_detector/efficientdet_lite2/float16/latest/efficientdet_lite2.tflite" efficientdet_lite2.tflite
fetch "$MP/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task" pose_landmarker_full.task
fetch "$CV/haarcascade_frontalface_default.xml" haarcascade_frontalface_default.xml
echo "models ready in $DIR"
