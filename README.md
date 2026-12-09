# Wedding Photo Finder

Guests scan a QR code, take a selfie, and instantly get every wedding photo they appear in.

* **Photographer** creates an event, drag-and-drops hundreds of photos, and prints the QR code.
* **Backend** finds every face ("window") in every photo, turns each into a 512-number
  face signature (embedding) and stores it in PostgreSQL + pgvector.
* **Guest** opens the link, agrees to the privacy notice, takes a selfie. The selfie's
  signature is compared to every face in that event by cosine similarity, and matching
  photos come back as a gallery with full-resolution downloads and a "download all" ZIP.
  The selfie is processed in memory only and never stored.

Photos are stored in **your Google Drive**. Everything runs on **Render's free plan**.

```
React (Render Static Site)  ──►  FastAPI (Render Web Service, Docker)  ──►  Google Drive
   /admin   photographer            ├─ face engine: InsightFace buffalo_sc on ONNX Runtime
   /event/:slug  guests             ├─ photo worker (in-process thread, or Celery+Redis)
                                    └─ PostgreSQL + pgvector (Render Postgres)
```

---

## 1. Repository layout

```
wedding-photo-finder/
├── render.yaml                  Render Blueprint (DB, Key Value, API, static site, optional worker)
├── docker-compose.yml           local dev stack
├── .env.example                 every setting, documented
├── .github/workflows/ci.yml     lint + tests + frontend build + Docker build
├── scripts/
│   ├── gdrive_auth.py           one-time: get your Google Drive refresh token
│   └── requirements.txt
├── backend/
│   ├── Dockerfile               python:3.11-slim, model weights baked in
│   ├── start.sh                 pgvector + migrations, then uvicorn on $PORT
│   ├── start-worker.sh          optional Celery worker entrypoint
│   ├── requirements.txt / requirements-dev.txt / pyproject.toml
│   ├── alembic.ini, alembic/    migrations (0001_initial: events, photos, faces vector(512))
│   ├── scripts/download_models.py
│   ├── app/
│   │   ├── main.py              FastAPI app, CORS, /health, startup
│   │   ├── config.py            settings + postgres:// → postgresql+psycopg:// fix
│   │   ├── database.py          engine, sessions, CREATE EXTENSION vector
│   │   ├── models.py            Event, Photo, Face (pgvector)
│   │   ├── face_service.py      SCRFD detector + ArcFace embeddings (ONNX Runtime)
│   │   ├── imaging.py           low-memory decoding, 1920px previews, 480px thumbnails
│   │   ├── storage.py           Google Drive (OAuth or service account + Shared Drive)
│   │   ├── pipeline.py          per-photo processing
│   │   ├── worker.py            queue: in-process thread or Celery
│   │   ├── security.py          admin key, PIN hashing, signed expiring links
│   │   ├── ratelimit.py
│   │   └── routes/ admin.py public.py media.py common.py
│   └── tests/                   unit, pgvector, face engine, end-to-end
└── frontend/                    Vite + React + Tailwind
    └── src/pages/ Home, AdminDashboard, AdminEvent, GuestEvent
        src/components/ UploadDropzone, SelfieCamera, Gallery
```

---

## 2. Google Drive setup (once, about 10 minutes)

Use **your own Google account** (free Gmail works; photos count against its storage).

> Why not a service account? Service accounts have **no Drive storage of their own**, so
> uploads into a normal "My Drive" folder fail with *"Service Accounts do not have storage
> quota"*. They only work with a Google Workspace **Shared Drive**. If you have one, see
> `GDRIVE_AUTH_MODE=service_account` in `.env.example`.

1. Go to <https://console.cloud.google.com/> → create a project (e.g. `wedding-photos`).
2. **APIs & Services → Library** → search **Google Drive API** → **Enable**.
3. **APIs & Services → OAuth consent screen** (also called "Google Auth Platform"):
   * User type **External**, app name "Wedding Photo Finder", your email as support/developer contact.
   * **Data access / Scopes** → add `.../auth/drive` (full Drive access, so photos you upload
     by hand into the event folder can be imported). **Use a Google account dedicated to the wedding**,
     because this permission can see everything in that account's Drive.
   * **Audience** → click **Publish app** so the status is **In production**.
     *Important:* while an app is in "Testing", Google expires its refresh tokens after
     7 days, and uploads would suddenly stop. Publishing needs a home page and privacy policy link
     (use your site and `<site>/privacy`). Because `drive` is a restricted scope, Google shows an
     "unverified app" warning when you sign in; that is fine for your own single account.
4. **Credentials → Create credentials → OAuth client ID** → type **Desktop app** →
   **Download JSON** (save as `client_secret.json`, never commit it).
5. On your laptop:
   ```bash
   pip install -r scripts/requirements.txt
   python scripts/gdrive_auth.py ~/Downloads/client_secret.json
   ```
   Sign in, click **Continue** on the "unverified app" screen (it is your own app), and copy
   the printed `GDRIVE_CLIENT_ID`, `GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`.

The app creates a **"Wedding Photo Finder"** folder in your Drive with one sub-folder per
event (`originals/`, `previews/`, `thumbs/`). Files stay private. Guests get them through
signed links that expire after 24 hours.

---

## 3. Push to GitHub

Create an **empty** repository on GitHub (no README), e.g. `wedding-photo-finder`. Then:

```bash
cd wedding-photo-finder
git init
git add .
git commit -m "Wedding Photo Finder: FastAPI + pgvector + React, Render blueprint"
git branch -M main
git remote add origin https://github.com/<your-username>/wedding-photo-finder.git
git push -u origin main
```

Open the **Actions** tab: the CI workflow should go green (about 5 minutes).
`render.yaml` uses `autoDeployTrigger: checksPass`, so Render only deploys commits that pass CI.

---

## 4. Deploy on Render (Blueprint)

1. <https://dashboard.render.com/> → **New → Blueprint** → connect GitHub → pick the repo.
2. Render reads `render.yaml` and lists the services. It asks for the `sync: false` values:

   | Service | Variable | Value |
   |---|---|---|
   | wedding-api | `GDRIVE_CLIENT_ID` / `GDRIVE_CLIENT_SECRET` / `GDRIVE_REFRESH_TOKEN` | from step 2.5 |
   | wedding-api | `CORS_ORIGINS` | `https://wedding-frontend.onrender.com` |
   | wedding-api | `PUBLIC_FRONTEND_URL` | `https://wedding-frontend.onrender.com` |
   | wedding-frontend | `VITE_API_BASE_URL` | `https://wedding-api.onrender.com` |

   If a name is already taken, Render adds a suffix (e.g. `wedding-api-x7k2.onrender.com`).
   Fill in your best guess now and correct it in step 4.
3. Click **Apply**. The first API build takes about 5 to 8 minutes.
4. When it finishes, open each service and check its real URL (top of the page). If it differs:
   * **wedding-api → Environment**: fix `CORS_ORIGINS` and `PUBLIC_FRONTEND_URL` → Save (it redeploys).
   * **wedding-frontend → Environment**: fix `VITE_API_BASE_URL` → Save, then
     **Manual Deploy → Clear build cache & deploy** (Vite bakes this URL in at build time).
5. Check: `https://<api>/health` → `{"status":"ok"}`, and `https://<api>/health?deep=1` also checks the DB.
6. Get your photographer password: **wedding-api → Environment → `ADMIN_SECRET_KEY`** (reveal).
7. Open `https://<frontend>/admin` → sign in → **Check storage** (shows your Google account) →
   create the event → upload photos → download the QR code.

---

## 5. Free plan: what to expect

| Limit | What it means here |
|---|---|
| Web service: 512 MB RAM, 0.1 CPU, sleeps after 15 min idle | The whole app runs in one process (about 260 MB peak, measured with 24 MP JPEGs). Face processing is slow on 0.1 CPU: plan for very roughly **5 to 10 s per photo**, so 1,000 photos take a few hours. **Keep the event page open during processing**: it polls every 4 s, which keeps the server awake. The first visit after a sleep takes about a minute. |
| Free Postgres expires 30 days after creation | Create the DB close to the wedding, or upgrade it to a paid plan before day 30 (after expiry there is a short grace period, then it is deleted). 1 GB holds embeddings for well over 100,000 faces. |
| Key Value (Redis) free, no persistence | Not used in the default `QUEUE_MODE=inprocess`. Postgres is the queue, so restarts never lose uploads; unfinished photos resume automatically. |

**Faster processing (paid):** uncomment `wedding-worker` in `render.yaml`, set
`QUEUE_MODE=celery` on `wedding-api`, push. Add more workers to process in parallel.
For better accuracy on a ≥2 GB instance, set `MODEL_PACK=buffalo_l` (also in the Dockerfile `ENV`).

---

## 6. How matching works (and tuning)

1. Each photo is decoded at reduced scale (JPEG DCT scaling, so a 24 MP file never fully
   loads), EXIF-rotated, and shrunk to a 1280 px working copy.
2. **SCRFD** finds faces + 5 landmarks. Faces smaller than 40×40 px or with confidence < 0.6
   are dropped (background crowd, blur).
3. Each face is aligned to the standard 112×112 ArcFace template and passed through
   **ArcFace (MobileFaceNet, WebFace600K)** → 512-D vector, L2-normalised.
4. Search: `1 - (embedding <=> selfie) >= threshold`, filtered to the event, best score per photo.
   An exact scan (no ANN index) is used deliberately: per event it is fast, and it never misses matches.

`MATCH_THRESHOLD` (default 0.42, can also be set per event in the dashboard):
lower = more photos found, but more look-alikes; higher = stricter. On the test image, the same person
scored about 0.94 and different people scored below 0.15.

The face engine runs InsightFace's models directly on ONNX Runtime, using a small numpy port of
InsightFace's pre- and post-processing. The `insightface` Python package costs about 110 MB per process
just to import (matplotlib, scipy, albumentations), which would not fit a 512 MB instance. A parity test
(`tests/test_face_engine.py`) checks that the outputs match the reference package exactly.

**Licence note:** InsightFace's pretrained models are released for **non-commercial research use**.
Fine for a personal/friends' wedding; for a paid photography business, check InsightFace's licensing.

---

## 7. Privacy

* Guests must tick a consent box. The selfie is read into memory, turned into one embedding,
  compared, and discarded: it is never written to disk, Drive, logs or the database.
* Photo links are signed and expire after 24 hours. Optional event PIN. Search and PIN attempts are rate-limited.
* Deleting an event deletes its Drive folder and all embeddings.

---

## 8. Uploading photos directly in Google Drive

Each event has an **originals** folder in Drive (`Wedding Photo Finder/<event>/originals`).
The event page's **Upload in Google Drive** box has a button that opens it.

* Put photos (JPEG, PNG, WebP) into that folder from the Drive website or app. Sub-folders are fine.
* The app checks the folder every 5 minutes (`DRIVE_SYNC_MINUTES`) while the server is awake, or
  click **Sync now**. New photos are queued for face processing.
* Deleting a photo in Drive removes it from the app at the next sync.
* Videos, HEIC and other files are skipped and listed after a sync.
* Don't edit the `previews` and `thumbs` folders: the app manages them.

## 9. Guest search ON/OFF and close date

On each event page (photographer login) the **Guest search** card has:

* **ON/OFF switch.** When it's OFF, guests only see "Search is closed". PIN entry, selfie search
  and ZIP downloads are all blocked. Photos in Drive and face data are **not** deleted, and you can
  switch it back ON at any time.
* **Close search automatically after: date.** Search stays open for that whole day, then closes
  by itself (time zone: `APP_TIMEZONE`, default `Asia/Kolkata`). Click **Remove** to clear the date.

Photo links that guests already received keep working until they expire (24 hours), then stop.

## 10. Local development

```bash
cp .env.example backend/.env        # fill in GDRIVE_* values
docker compose up --build           # db + redis + api on :8000
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Without Docker:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python scripts/download_models.py --dir models
export MODEL_DIR=$PWD/models DATABASE_URL=postgres://wedding:wedding@localhost:5432/wedding
alembic upgrade head && uvicorn app.main:app --reload
# tests (TEST_DATABASE_URL enables the pgvector + end-to-end tests)
TEST_DATABASE_URL=$DATABASE_URL pytest -q
```

API docs: `http://localhost:8000/docs`.
