# HeritageGuide.AI – Study and Measurement Protocol (v2)

This protocol answers the reviewers' comments on experimental design (Editor 2, R1-2, R2-2),
evaluation of the recommender (Editor 1 and 3, R1-1 and R1-3), technical performance
(Editor 4, R1-4) and data consistency (Editor 5, R2-3).

## 1. Design
- **Between-subjects, three conditions**, assigned automatically by the app with permuted blocks of 6
  (balanced group sizes, allocation hidden from participants):
  1. `rule` – original behaviour: next unseen item in fixed order (baseline AR guide)
  2. `static` – content-based recommendations from the questionnaire only
  3. `adaptive` – HeritageGuide.AI: questionnaire prior + online learning from behaviour (LinUCB)
- Every participant uses **the same AR interface, the same content and the same fixed exploration time**
  (default 20 min, `EXPLORE_MINUTES`). Only the recommendation logic differs, so differences can be
  attributed to the recommender and not to order, familiarity or time-on-task.
- No participant sees more than one condition, so there are no order or carry-over effects.

## 2. Sample size
One-way ANCOVA, 3 groups, α = .05, power = .80:
- medium effect f = 0.25 → **N = 158** (about 53 per group)
- with the pre-test as covariate (assumed r = .5) → **N = 119** (40 per group)
- Plan: recruit **≥ 120 completed participants** (allow ~10 % drop-out → invite ~135).

## 3. Procedure (fully in the app: `/study/join`)
| Step | Content | Time |
|---|---|---|
| Consent | information sheet; guardian consent required for participants under 18 | 2 min |
| Demographics | gender, visitor type, language, AR experience, prior AlUla visit, interests, knowledge level | 3 min |
| Pre-test | 8-item knowledge test, form A or B (counterbalanced) + "I don't know" option | 5 min |
| Exploration | AR explorer with recommendations, fixed time | 20 min |
| Post-test | the other parallel form (8 items) | 5 min |
| Questionnaires | SUS (10 items) + recommendation-quality items adapted from ResQue (8 items) | 5 min |
| Interests | self-rated interest in 8 topics (ground truth for preference inference) | 1 min |

Knowledge forms: `Mawarii/app/adaptive/knowledge_test.json`. Both forms cover the same 7 objects with one
or two items each. **Before the main study, pilot both forms with ~15 people and check that their mean
difficulty is similar.** Swap items between forms if needed.

## 4. Outcome measures
| Reviewer concern | Measure | Source |
|---|---|---|
| Learning attributable to AI | post-test adjusted for pre-test, compared across conditions (ANCOVA) | protocol export |
| Recommendation relevance | click-through rate, nDCG@3 using observed engagement, explicit 1–5 ratings of recommended vs self-selected items | impressions, events |
| Preference-inference accuracy | Spearman ρ and top-2 hit between inferred interests and self-reported interests; compared with questionnaire-only profile | sessions export |
| Adaptation behaviour | how recommendations change after each view (impression log) and change in inferred interests over the session | impressions, events |
| Comparison with simpler methods | `rule` and `static` conditions (live), plus random / popularity / ablations (simulation) | analysis/simulate.py |
| Usability / perceived quality | SUS (0–100), ResQue items | protocol export |
| Engagement | units viewed, dwell time, interactions, completion and skip rates within the fixed time | events |

## 5. Behavioural signals and reward (for the Methods section)
Per content view the app records dwell time (only while the screen is visible), user-driven 3D camera
manipulations, hotspot taps, AR entry, completion (audio finished / text confirmed / all hotspots opened /
quiz answered), skip (dwell < 5 s without completion), replay and quiz correctness. The reward is

r = clip( (0.35·d + 0.25·(1 − e^(−n/4)) + 0.20·c + 0.15·q − 0.30·s + 0.05·p) / 1.0 , 0, 1)

with d = min(1, dwell / expected duration), n = interactions, c = completion, q = quiz score,
s = skip, p = replay. These weights are **initial values**. After the pilot, re-estimate them with a
logistic regression of the explicit ratings (rating ≥ 4 vs ≤ 2) on the same signals, and report both.

## 6. Technical performance protocol
### 6.1 Logged automatically on participants' own phones (`static/js/perf_probe.js`)
- model load time (ms), rendering FPS over a 10-s window (mean, 5th percentile, worst 1-s window)
- AR session start time, AR duration, number of tracking losses, AR failures (WebXR sessions; iOS Quick
  Look and Android Scene Viewer run outside the browser and only report start/failure)
- device: user agent, CPU cores, memory class, screen, WebXR support
- Report **per device model**: number of views, mean ± SD, and the number of trials.

### 6.2 Bench tests (do on 3+ devices: one low-end Android, one high-end Android, one iPhone)
| Metric | Procedure | Trials |
|---|---|---|
| Model load time | clear cache, open each of the 7 models on Wi-Fi and on 4G | 10 per model × network × device |
| FPS in AR | place each model, walk a 2 m arc around it for 30 s; record with Android GPU Inspector / Xcode Instruments | 5 per model × device |
| Placement time | time from pressing the AR button to the model appearing, high-speed video (240 fps) | 10 per device |
| Tracking drift | place the model on a printed 1 cm grid mat, walk away 3 m and return; measure the model's displacement on the grid from video frames | 10 per device, in 2 light levels (indoor ~300 lux, outdoor shade) |
| Motion-to-photon latency | only if equipment is available: film phone + a moving reference with a 240 fps camera and count frames between real and on-screen motion (resolution ≈ 4.2 ms). If not measured, **do not report latency.** | 20 per device |
| Battery and thermals | 30 min continuous AR at 50 % brightness; battery % start/end, check for throttling | 1 per device |

Record ambient light (lux meter app), device, OS version, browser version, network and room/outdoor for
every trial in a spreadsheet; report all conditions in the paper.

## 7. Data handling and consistency
- All tables in the paper are produced by `analysis/analyze.py` from the raw exports. Do not type numbers by hand.
- Keep the raw CSV exports, the git commit hash of the app version used and the analysis output together.
- Ethics: obtain **new approval** for this interventional study, with written consent and guardian consent for
  minors. Data is linked only to anonymous participant codes.

## 8. Important deployment notes
- Render: set `SECRET_KEY` and `ADMIN_PASSWORD`; use a persistent disk or PostgreSQL so data survives
  redeploys.
- The current catalogue has 7 objects × 4 units. In simulation the adaptive model only slightly beats the
  questionnaire-only recommender on this small catalogue (see analysis/simulate.py). **Adding more
  sites/objects and giving each unit its own topic tags makes the adaptive advantage measurable.**
