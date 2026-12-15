# UMe

**Capture moments. We take care of the memories.**

UMe is an intelligent camera and memory platform. This repository holds the
mobile app (React Native / Expo, Android + iOS + web) and the UMe server
(Python / FastAPI), which does all AI work with open-source models. There is
no per-photo paid API cost.

## What works today (Phase 1: AI Photo Intelligence)

| Feature | How |
|---|---|
| Events | Create an event (birthday, wedding, …), add photos from the gallery or capture with the camera |
| Upload | Batched multi-photo upload, exact-duplicate skipping (SHA-256), EXIF orientation and capture time, HEIC support |
| Quality analysis | Sharpness (whole frame, sharpest region, faces), exposure and clipping, noise, contrast, colourfulness |
| Faces and moments | MediaPipe Face Landmarker: faces, eyes open/closed, smiles, head turn. Detection only, no identification |
| Composition | Subject position (faces or spectral-residual saliency) against thirds/centre, faces cut by the frame |
| Aesthetic ranking | Weighted score of quality, aesthetics and moment value, with a pluggable learned-model hook |
| Duplicate detection | Perceptual hash + colour histogram + capture time, grouped with union-find; best shot of each burst kept |
| Best-photo selection | Greedy selection that balances score, variety, moment coverage (capture-time gaps) and group/solo mix. Default about 1 in 6 (50 of 300), adjustable per event |
| Automatic editing | White balance, exposure, local contrast, noise reduction, skin-tone protection, background enhancement (person segmentation), sharpening |
| Styles | Natural Premium, Bright Celebration, Cinematic, Warm Family, with 0 to 100% intensity |
| Human review | Before/after wipe and press-to-compare, approve/reject, per-photo style and intensity, add/remove from best picks, favourites |
| Export | Full-resolution edited photos as a ZIP (share sheet on phones), or save a single photo to the phone's library |

## Run it

### Server

```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python download_models.py       # ~4 MB of open-source models
uvicorn app.main:app --host 0.0.0.0 --port 8000
pytest -q                       # tests
```

Linux servers need `libegl1 libgles2` for MediaPipe (`apt-get install libegl1 libgles2`).

Running on Windows without Docker, production deployment (HTTPS server + Android APK): see [DEPLOY.md](DEPLOY.md).

Or locally with Docker (PostgreSQL + API):

```bash
UME_API_KEY=choose-a-secret docker compose up --build
```

Settings (environment variables): `DATABASE_URL` (SQLite by default, PostgreSQL in compose),
`UME_DATA_DIR`, `UME_API_KEY` (optional shared key until accounts arrive in Phase 3),
`UME_WORKERS`, `UME_MAX_UPLOAD_MB`, `UME_CORS`.

### App

```bash
cd mobile
npm install
npx expo start          # scan the QR code with Expo Go on Android or iOS
npx expo start --web    # or open in a browser
```

In the app, open **Profile** and set the server address (for example
`http://192.168.1.20:8000` on your Wi-Fi). Store builds: `npx eas-cli build`.

## Architecture

```
mobile/ (Expo Router)                     backend/app/
  src/app/(tabs)/index      Events          main.py          REST API
  src/app/(tabs)/memories   Best/favourites processing.py    event job: analyse → group → select
  src/app/(tabs)/camera     Capture         pipeline/faces.py      MediaPipe face landmarks
  src/app/(tabs)/settings   Server/privacy  pipeline/analysis.py   quality, composition, moment scores
  src/app/event/[id]        Event + review  pipeline/selection.py  duplicates, moments, best-photo picker
  src/app/photo/[id]        Before/after    pipeline/editing.py    auto-correction + 4 styles
  src/lib/api.ts            API client      storage.py       local disk (S3-compatible later)
```

Processing runs in a thread pool inside the API process (about 0.1 s per photo
on a 4-core CPU). The job is plain Python, so it can move to Celery/Redis
workers without changes.

## Models and licences

| Model | Use | Licence |
|---|---|---|
| MediaPipe Face Landmarker | faces, eyes, smiles, head pose | Apache-2.0 |
| MediaPipe Selfie Segmenter | person/background mask for editing | Apache-2.0 |
| OpenCV Haar cascade | small-face proposals | BSD-3 / Intel licence |

Deliberately **not** used: InsightFace pretrained recognition weights and NIMA/AVA
aesthetic weights, because their licences or training data restrict commercial use.
Phase 2 will use a face-recognition model whose weights allow commercial use.

## Privacy

- Photos are processed on the UMe server you run, and never sent to third-party AI APIs.
- Photos are never used to train models.
- Phase 1 detects faces only to judge photo quality (eyes open, smiles). It does not identify anyone.
- Face recognition (Phase 2) will require explicit opt-in consent per person, keep identity
  matching separate from sharing permission, and support template deletion.

## Roadmap

1. **AI Photo Intelligence** – done (this release)
2. **Face Identification** – consented face registration, matching, correction, person albums
3. **Automatic Memory Sharing** – accounts, guests via link/QR, permissions, delivery, notifications
4. **UMe Camera** – native camera module (VisionCamera), device profiles, consistent colour, video
5. **UMe Memory Network** – personal library, family collections, search by person/event/date, video search
