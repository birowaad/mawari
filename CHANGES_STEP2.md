# Step 2 – Adaptive engine wired into the live app

## What changed
- `Mawarii/app/adaptive/recommender.py` – the adaptive engine (LinUCB + questionnaire prior,
  implicit-feedback reward, context terms, diversified top-k) and the baselines.
- `Mawarii/app/adaptive/catalog.json` – 28 content units (7 existing 3D models × intro / hotspots /
  in-depth / quiz). **Fill the `TODO` texts (EN + AR).**
- `Mawarii/app/adaptive/study.py` – study tables, condition assignment, event logging, the
  `/api/recommendations/v2` and `/api/agent/*` endpoints the pages already call, CSV exports.
- `Mawarii/app/static/js/tracker.js` – measures dwell time (only while visible), 3D camera
  interactions, AR entry, completion, skips, recommendation clicks and 1–5 ratings.
- `Mawarii/app/templates/heritage.html` – loads the tracker, shows real recommendations,
  asks for a rating every 3rd item.
- `Mawarii/app/__init__.py` – secret key and admin password come from environment variables;
  registers the study layer.
- Moved unused code (`models.py`, `ai_agent.py`, `recommendation_engine.py`, `routes/`) to
  `legacy_unused/`. None of it was imported by the running app.

## Render settings (Environment tab)
- `SECRET_KEY` = a long random string (required, otherwise logins reset on every restart)
- `ADMIN_PASSWORD` = your admin password (the old `admin123` default is removed)
- Use a persistent disk or PostgreSQL for the database: Render's free filesystem is wiped
  on redeploy, so **study data would be lost**.

## Study API
| Endpoint | Purpose |
|---|---|
| POST `/api/study/start` | new session; condition assigned by permuted blocks (rule/static/adaptive) |
| GET `/api/recommendations/v2?k=3` | ranked list for the session's condition; logs an impression |
| POST `/api/events` | behaviour events (view_start, view_end, interaction, rec_click, rating) |
| POST `/api/study/end` | body `{"interests": {"nabataean": 5, ...}}` – self-reported interests |
| GET `/admin/export/study/{sessions,events,impressions}` | CSVs for analysis |

Every session also runs the adaptive model in the background (shadow), so inferred interests
can be compared with self-reported interests in all three conditions.

# Step 3 – AR experience + full study protocol in the app

## AR
- New **Smart AR Explorer** (`/explore`, and `/study/explore` during the study): every content unit opens
  a real 3D model with an AR button (WebXR on Android Chrome, Scene Viewer fallback, Quick Look on iOS –
  model-viewer generates the USDZ automatically).
- **Real hotspots** placed on each model, **real quizzes**, Arabic/English text and speech for every unit.
- 3D models compressed for mobile: 122 MB → 13 MB total (`static/models/opt/`), e.g. oasis 49 MB → 6 MB.
- model-viewer 3.5.0 and the meshopt decoder are self-hosted (pinned version, no dependence on a CDN at the site).
- Virtual Tour: the sample helmet model is removed; real models are used where they exist.
- Routes that pointed to missing templates (500 errors) now redirect to the explorer; `/admin/users` works.
- `static/models/qasr_al_farid.usdz` in the repo is a Git LFS pointer (133 bytes), not the real file.
  Qasr al-Farid currently uses the Sketchfab viewer with its own AR button. **A GLB of Qasr al-Farid is
  needed** to give it the same hotspots, tracking and AR measurements as the other models.

## Study protocol (in the app)
- `/study/join` → consent (guardian consent for under-18) → demographics + interests → pre-test (form A/B)
  → fixed-time exploration → post-test (other form) → SUS + recommendation-quality questionnaire
  → self-rated interests → done.
- `perf_probe.js` logs load time, FPS, AR start time, tracking losses and device info per model view.
- New exports: `/admin/export/study/protocol` and `/admin/export/study/perf`.

## Analysis
- `analysis/analyze.py` builds every results table (sample, knowledge ANCOVA, SUS/ResQue, engagement,
  recommendation metrics, preference-inference accuracy, performance per device) from the exports.
- `analysis/simulate.py` runs the simulation study on the real app catalogue.
- `protocols/study_and_measurement_protocol.md` describes the design, sample size and bench tests.
