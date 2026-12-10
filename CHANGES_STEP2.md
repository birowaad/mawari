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

# Step 4 – QR fix + smarter, more immersive experience
- **"Error: Not enough credits left"** came from echo3D (the QR codes on the AR Collection page pointed to
  go.echo3d.com and the free credits ran out). The QR codes and buttons now open the platform's own AR pages:
  `/ar/<model>` (e.g. `/ar/qasr_al_farid`, `/ar/desert_cliff`), with QR images from `/qrcode/ar/<model>`.
  No third-party credits are needed any more.
- QR visitors no longer need to register: an anonymous guest account (G00001…) is created automatically, so
  recommendations are personalised from the first scan. Guest/public sessions always use the adaptive
  engine and are **excluded from the study** (separate `is_study` flag; randomisation counts study sessions only).
- Explorer: "Next for you" suggestion inside the 3D/AR view (also visible during WebXR AR, so visitors can
  move to the next item without leaving AR); hotspot tap flies the camera to the point and shows/narrates a
  caption; narration starts automatically inside AR; desert ambience; reset view; neutral environment
  lighting and soft shadows; "What the guide has learned about you" panel (live inferred interests).
- Recommendations exclude the item currently on screen; one recommendation request per view.
- Desert cliff and rock models compressed (41 MB → 1.8 MB, 51 MB → 2.4 MB).

# Step 5 – Multi-site Saudi heritage (AlUla + Historic Jeddah)
- Catalogue: 14 objects × 4 units = 56 units across 4 groups (Hegra, AlUla Valley, Historic Jeddah,
  Arabian traditions). New objects: AlUla Old Town, traditional AlUla house, Elephant Rock, Historic Jeddah
  (Al-Balad), Al-Balad merchant façade, carved doorway, roshan of Beit Jokhdar.
- Each unit now has its own topic tags (the in-depth unit stresses history/trade/daily life, the hotspot unit
  stresses architecture or nature), which gives the adaptive engine more to learn from.
- New topic `trade` (trade & pilgrimage routes), learnable only from behaviour.
- Knowledge test: 11 items per form, both forms cover AlUla and Jeddah.
- New objects are shown through the Sketchfab embed (with its AR button) until a GLB is added.
  `tools/add_model.sh <model_id> <file.glb>` compresses a downloaded model into
  `static/models/opt/<model_id>.glb`; on restart the object switches automatically to the native viewer
  with hotspots, camera fly-to, WebXR AR and performance logging.
- 3D credits are shown under every model (required by CC-BY licences).

# Step 6 – Real downloadable models (CC licences) integrated
Downloaded from the Objaverse mirror of Sketchfab, compressed for mobile, verified licences via the Sketchfab API:
| object | file | source / licence |
|---|---|---|
| Hegra rock-cut tomb (new) | opt/hegra_tomb.glb (3.6 MB) | kiznyvisuals, CC BY 4.0 |
| Al-Balad house entrance (new) | opt/jeddah_entrance.glb (0.4 MB) | Novxlab, CC BY 4.0 |
| Room in an old Jeddah house (new) | opt/jeddah_interior.glb (1.0 MB) | christophe.moulherat, CC BY-NC-SA 4.0 (non-commercial; share derivatives alike) |
| Al-Shaq canyon, Tabuk (new site) | opt/shaqri_canyon.glb (2.2 MB) | arizonaguide, CC BY 4.0 |
| Nabataean painted juglet (replaces generic pottery) | opt/nabataean_juglet.glb (2.8 MB, from 96 MB) | petragarden, CC BY 4.0 |
- Roshan object now uses the real "Al Balad Door and Balcony" scan (manusainz, CC BY) via Sketchfab embed;
  the earlier Beit Jokhdar item was a gypsum detail, not a roshan.
- Catalogue: 18 objects, 72 units, 5 groups (Hegra, AlUla Valley, Historic Jeddah, Tabuk, Arabian traditions);
  10 objects native (hotspots + WebXR AR + performance logging), 8 via Sketchfab embed.
- Knowledge test: 12 items per form.
- New page `/ar`: printable QR codes for every AR object, grouped by site.
- Hotspot positions are placed automatically from each model's bounding box; check them on a phone and
  adjust in explore.html (placeHotspots) if a point falls off the object.

# Step 7 – AlUla gamified AR tour with KG-enhanced recommendations and the Sana guide agent
- Tour focused on AlUla (env `TOUR_SITES`, default hegra,alula_valley,heritage_culture): 11 objects, 44 units.
  Public `/ar` pages still show every site (incl. Jeddah, Tabuk).
- `adaptive/kg.py`: AlUla heritage knowledge graph (25 concepts, 47 triples: civilisation, place, route,
  material, function, process, craft, period).
- Recommender: knowledge-graph relatedness term (eta) added to LinUCB; explanations follow KG paths.
- `adaptive/game_agent.py`:
  - Gamification (same in every condition): points, 6 levels, 5 badges, 6 KG quests, computed on the
    server from logged events.
  - Guide agent "Sana": welcome, skip recovery, hotspot hints, AR nudges, quest prompts, consolidation
    quiz, interest-shift messages (adaptive only); rate-limited; every message and response logged.
  - Bilingual question answering over catalogue texts + KG facts (hybrid TF-IDF), logged.
- Study: heritage-awareness scale pre/post, immersion, gamification and agent scales, code + PIN,
  7-day delayed test (`/study/resume`, env `FOLLOWUP_DAYS`); automatic DB column migration.
- Analysis: awareness ANCOVA, delayed retention, Cronbach's alpha, agent/gamification metrics, correlations.
- Bootstrap and icons self-hosted (no CDN needed at the venue); on phones the menu no longer covers the viewer.
- Tracking events are sent in order (serialised requests).
- `protocols/research_design_v3.md`: research gap, RQs, hypotheses, design, sample, analysis.

# Step 8 – New identity: Athar (أثَر)
- Name: **Athar | أثَر** – "Your adaptive AR heritage companion / رفيقك الذكي في رحلة التراث بالواقع المعزز".
  Replaces HeritageGuide.AI / Mawari everywhere (title, header, footer, about, register, PWA manifest).
- New logo (`static/image/athar-logo.svg`): Nabataean stepped tomb façade under a night sky with an AI spark;
  PWA icons generated in `static/icons/` (were missing before).
- Theme "desert night & sandstone": night-indigo header, terracotta primary, lantern-gold accent, warm sand
  background; dark mode in deep indigo. All old green/gold hard-coded colours replaced.
