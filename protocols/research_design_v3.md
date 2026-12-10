# HeritageGuide.AI v3 – Research design (AlUla AR tour, female university students)

## 1. Research gap
Existing AR cultural-heritage studies typically (a) evaluate the whole app against no app, so the effect of
the "intelligent" part cannot be separated from the novelty of AR; (b) describe personalisation without
evaluating the recommender itself (relevance, preference-inference accuracy, adaptation); (c) mix
gamification into the treatment, confounding it with AI; (d) rarely use a knowledge graph to drive both
recommendation and explanation; and (e) seldom study Arabic-speaking users, female university students
in Saudi Arabia, or heritage awareness as an outcome, with delayed retention almost never measured.

**This study addresses the gap by:**
1. Isolating the AI component: three conditions share the same AR content, gamification, agent core and
   exploration time; only the recommendation intelligence differs.
2. Evaluating the recommender directly (CTR, nDCG from observed engagement, explicit ratings,
   preference-inference accuracy vs. self-report, KG explanations).
3. A knowledge-graph-enhanced contextual bandit (LinUCB + questionnaire prior + KG relatedness term
   + diversity), with KG-path explanations ("Like X, this is linked to the Nabataeans").
4. A perceive–reason–act guide agent (Sana) with KG-grounded bilingual question answering.
5. Outcomes: heritage knowledge (immediate and 7-day delayed), heritage awareness (perceived knowledge
   and attitude), immersion, usability, recommendation quality, agent perception, behavioural engagement.

## 2. Research questions and hypotheses
- **RQ1** Does KG-enhanced adaptive recommendation improve knowledge acquisition and retention compared
  with rule-based and questionnaire-based (static) recommendation in a gamified AR heritage tour?
  - H1a: adaptive > static > rule on post-test (adjusted for pre-test).
  - H1b: adaptive > rule on 7-day delayed test.
- **RQ2** How accurately does the system infer visitors' interests, and how relevant are its recommendations?
  - H2a: inferred interests correlate more strongly with self-reported interests than the questionnaire-only profile.
  - H2b: CTR and engagement with recommended items are higher in the adaptive condition.
- **RQ3** Does adaptive recommendation increase heritage awareness, immersion and engagement?
  - H3: adaptive > rule on awareness (post adjusted for pre), immersion and units explored within fixed time.
- **RQ4** How do participants perceive and use the guide agent and gamification, and how are these
  associated with learning? (exploratory, correlational – no causal claims)

## 3. Design
- Between-subjects, 3 conditions (rule / static / adaptive), permuted-block randomisation in the app.
- Constant across conditions: AlUla content (11 objects × 4 units), AR viewer, points/levels/badges/quests,
  agent core (welcome, hints, AR nudges, quest prompts, Q&A), 20-minute exploration.
- Varies: recommendation logic, plus the agent's personalisation layer (adaptive only) – reported as part
  of the AI treatment.
- Sample: female students of University College of Ranyah (18+). Target ≥ 90 completed (30/group;
  ANCOVA, f = 0.33 with pre-test covariate, power .80); ideal 120 (40/group).
- Setting: campus lab or classroom with phones (Android Chrome or iPhone Safari) and printed QR codes
  from `/ar`; content placed on tables in AR ("pre-visit / remote heritage" scenario).

## 4. Procedure (all in the app, `/study/join`)
consent → demographics + interests → awareness (pre) → knowledge pre-test (form A/B) → 20-min gamified AR
tour with Sana → knowledge post-test (other form) → SUS, ResQue, immersion, gamification, agent, awareness
(post) → self-rated interests → code + PIN → 7 days later: delayed test at `/study/resume`.

## 5. Analysis (analysis/analyze.py)
ANCOVA (post and delayed ~ condition + pre), partial η²; Kruskal–Wallis with Holm-corrected pairwise tests for
scales and behaviour; Spearman correlations (labelled as associations); Cronbach's α for each scale from the
pilot; recommender metrics per condition; preference-inference ρ (inferred vs. questionnaire); performance
per device.

## 6. Before the main study
1. Ethics approval (adults only; consent in the app).
2. Pilot with ~15 students: check difficulty of forms A/B, scale reliability, timing, hotspot placement;
   re-estimate the reward weights from explicit ratings.
3. Deploy with `SECRET_KEY`, `ADMIN_PASSWORD`, persistent database; set `EXPLORE_MINUTES`, `FOLLOWUP_DAYS`.
