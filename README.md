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

## Phase 4: UMe Camera

The **Capture** tab is now UMe's own camera (photo, portrait, night and video), built on
[VisionCamera 5](https://github.com/mrousavy/react-native-vision-camera) and
[React Native Skia](https://shopify.github.io/react-native-skia/) (both MIT).

| Feature | How |
|---|---|
| Capture | Photo, portrait, night and video; front/rear; flash (screen flash on front cameras), torch for video; lens buttons (0.5x/1x/3x…) and pinch zoom; tap to focus; 3 s / 10 s timer; HDR auto/on/off; photo size and video 720p/1080p/4K at 30/60 fps |
| Per-phone tuning | `src/camera/capabilities.ts` reads what each camera supports. `profiles.ts` picks a correction profile per maker (iPhone, Pixel, Galaxy, Xiaomi, OnePlus/OPPO/vivo, Motorola, generic) plus a front-camera layer and low-memory limits. The server learns per-model corrections from events where several phones shot together (`GET /camera/profiles`, `backend/app/calibration.py`) |
| Light-aware | `light.ts`: scene brightness (EV) from ISO, shutter and aperture, light colour from white balance, backlight and contrast from a live preview histogram. Decides exposure bias, HDR, low-light boost, flash hint, multi-frame night shots and small look adjustments per shot |
| UMe look | `look.ts`: one colour signature with skin-tone protection and a gentle pull toward natural skin hue. Runs as a GPU shader on the phone; the same maths runs on the server (`pipeline/look.py`). Both are checked against `shared/ume_look_vectors.json` |
| Night shots | The phone captures 3-6 frames; the server aligns them, merges without ghosts and cleans colour noise (`pipeline/night.py`) |
| Portrait | Background blur behind people with the open-source person segmenter (`pipeline/portrait.py`); depth data is captured where the phone has a depth camera |
| Video | Phone stabilisation and white-balance lock while recording; then the server stabilises (if still shaky), evens out brightness flicker and colour drift, applies the UMe look, picks the best-moment thumbnail and detects faces (`pipeline/video.py`) |
| Into events | Every capture is queued and uploaded in the background with retries, and saved to the phone's photos by default |

The camera needs a **development build** (it does not run in Expo Go):

```bash
cd mobile
npx eas-cli@latest build --profile development --platform android   # or ios
npx expo start --dev-client
```

Mobile tests (look maths, GPU shader parity via CanvasKit, profiles, light logic): `npm test`.

## Event tags, reactions and awards

An event of 300 to 500 photos gets automatic **tags** after processing. Each tag is either a set of
photos (a *moment*) or a title for one person (an *award*). Guests react to tags with emoji and
can give an award to someone else.

| Tag | Kind | How UMe fills it |
|---|---|---|
| ⭐ Best photos | moment | The event's best picks (follows any picks you add or remove) |
| 🎂 Cake moments | moment | A cake found by the object detector, with people around it (a knife nearby counts as cake cutting) |
| 💃 Dance floor | moment | People whose body pose looks like dancing: arms up and out, bent knees, leaning, one foot off the floor |
| 🕺 Best dancer | award | The strongest dancing pose of the event, ideally with a clear face |
| 😁 Brightest smile | award | The biggest smile on a sharp, open-eyed face turned to the camera |
| 👥 Group photos | moment | 5 or more faces, looking at the camera, eyes open |
| 🥂 Cheers & toasts | moment | Wine glasses raised to face height |
| 🍽️ Food & feast | moment | Several plates, bowls or food on a table |
| 📸 Candid moments | moment | Smiling people not looking at the camera |
| 🎈 Décor & details | moment | Good photos with no people in them |

### The tag catalogue (100 tags)

`backend/app/pipeline/catalogue.py` lists 100 tags in 10 groups (rituals, dance, emotions, people,
candid, food, décor, style, awards, story of the day). Each has a status:

| Status | Tags | How it is filled |
|---|---|---|
| `now` | 31 | UMe finds the photos itself. Created for every event whose type suits them |
| `scene` | 57 | Needs an image-text model (planned). Guests tag photos by hand until then |
| `phase2` | 11 | Needs to know who is who (Phase 2). Guests tag by hand until then |
| `guests` | 1 | Always tagged by guests |

The 21 automatic tags added with the catalogue:

| Tag | Signal |
|---|---|
| 🕯️ Candle blowing | Pursed lips (face blendshapes) just above a cake |
| 👫 Couple dance · 👯 Group dance | Two dancing poses side by side · three or more dancers |
| 😂 Big laughs · 🤣 Loudest laugh (award) | Open jaw on a big smile |
| 😮 Surprise | Open jaw and raised brows without a smile |
| 🤩 Excitement | Arms up with a smile |
| 🤪 Silly faces | Tongue out, puffed cheeks, a wink or a duck face, on a face turned to the camera |
| 💑 Couple shots · Best couple (award) | Exactly two people close together, both looking at the camera |
| 🤳 Selfies | UMe-camera front camera, or several big faces squeezed into the frame |
| 🦘 Jumps and action | Both knees tucked with feet level |
| 🐶 Pets · 📱 Phone moments | Dog or cat · a phone held near people |
| 🍹 Drinks and mocktails | A glass or bottle held near a face, away from a meal |
| 🪑 Table talk · 🍴 Table settings | Three or more smiling people at a table · a laid table with nobody in it |
| 🏛️ Venue wide shots | Many small people, no close faces |
| 🎨 Colour theme | The event's dress-code colour, when 40% or more of outfits share one hue |
| 🌇 Golden hour · 🌙 Night moments | Warm light between 4 and 7 pm · a dark, good photo after 7 pm |

The times come from EXIF or, for UMe-camera photos, the phone's local hour sent with the capture.

- **Picking tags.** `GET /tag-catalogue?event_id=` lists the tags that suit the event, each marked
  with `tag_id` if the event already has it (`all=true` lists all 100). `POST /events/{id}/tags`
  with `catalogue_key` creates one, and `photo_id` tags that photo straight away. In the app,
  *New tag* opens the catalogue with a search box, and a photo's *Add tag* lists the event's tags
  and then the rest of the catalogue.
- **Custom tags.** Anyone can also name their own tag. If its name matches something UMe detects
  ("Cake cutting", "Biggest laugh", "Family photos"), UMe fills it straight away. Others
  ("Mehndi hands") are filled by guests from the photo screen.
- **Older events.** An event tagged before a new automatic tag existed gets it the next time its
  tags are opened, filled from the photos it already has. A tag a guest deleted is not brought back.
  The new face and scene signals (`scene` v2) are added the next time you tap **Find best photos**.
- **Reactions.** ❤️ 😂 🔥 👏 😮 🙌 on an award, or on any tagged photo. Tap again to take it back.
- **Reassigning awards.** UMe doesn't know *who* people are (that is Phase 2 face identification),
  so an award first points at "the person in this photo". A guest can put a name to them, or give
  the award to another guest or to someone in another photo. Every change is kept in the tag's history.
- **Guests.** Until accounts arrive in Phase 3, each phone picks a name per event ("Who are you?").
  A guest is only a name: it grants no access to anything.
- **Re-processing keeps people's changes.** Photos guests added stay, photos they removed stay
  removed, and an award a guest reassigned is not re-picked.

Models: MediaPipe object detector (EfficientDet-Lite2, COCO classes) and MediaPipe pose landmarker,
both Apache-2.0, run on the UMe server. Older events get them the next time you tap **Find best photos**.
Code: `backend/app/pipeline/scene.py`, `pipeline/tags.py`, `tagging.py`, `tags_api.py`; app screens
`src/app/tag/[id].tsx`, `src/components/TagStrip.tsx`.

## Run it

### Server

```bash
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
./download_models.sh            # ~26 MB of open-source models
uvicorn app.main:app --host 0.0.0.0 --port 8000
pytest -q                       # tests
```

Linux servers need `libegl1 libgles2` for MediaPipe (`apt-get install libegl1 libgles2`).

Or with Docker (PostgreSQL + API):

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
| MediaPipe Object Detector (EfficientDet-Lite2) | cakes, glasses, food for event tags | Apache-2.0 |
| MediaPipe Pose Landmarker | body poses for dancing tags | Apache-2.0 |
| OpenCV Haar cascade | small-face proposals | BSD-3 / Intel licence |
| FFmpeg via PyAV | video decode/encode, lut3d colour | LGPL; the PyAV wheel's H.264 encoder (libx264) is GPL, fine for UMe's own servers, swap for OpenH264/hardware if the server is ever distributed |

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
