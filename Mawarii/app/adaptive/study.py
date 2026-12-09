"""
Study + adaptive recommendation layer for HeritageGuide.AI.

Adds to the Flask app:
  tables : StudySession, BehaviorEvent, RecImpression
  API    : /api/study/start, /api/study/end, /api/events,
           /api/recommendations/v2, /api/catalog, /api/agent/*
  admin  : /admin/export/study/<sessions|events|impressions>

Experimental conditions (assigned by balanced block randomisation):
  rule     - original behaviour: next unvisited item in fixed order
  static   - content-based filtering on the questionnaire only
  adaptive - LinUCB with questionnaire prior + implicit-feedback updates
Every session keeps an adaptive *shadow* model, even when it is not used
for ranking, so preference inference can be evaluated in all conditions.
"""
import csv, io, json, os, random
from datetime import datetime

import numpy as np
from flask import jsonify, request, make_response, session as fsession
from flask_login import login_required, current_user

from app import db, User
from .recommender import (Catalog, TOPICS, AdaptiveLinUCB, RuleRec,
                          StaticProfileRec, engagement_reward)

CONDITIONS = ["rule", "static", "adaptive"]
CATALOG = Catalog.load(os.path.join(os.path.dirname(__file__), "catalog.json"))
IDX = {cid: i for i, cid in enumerate(CATALOG.ids)}
EXP = {"beginner": 1, "intermediate": 2, "expert": 3}


# ------------------------------------------------------------------ tables --
class StudySession(db.Model):
    __tablename__ = "study_sessions"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    condition = db.Column(db.String(20), nullable=False)
    session_index = db.Column(db.Integer, default=1)       # 1st/2nd session
    prior = db.Column(db.Text, default="{}")               # questionnaire
    experience = db.Column(db.Integer, default=1)
    time_budget_min = db.Column(db.Integer, default=30)
    state = db.Column(db.Text, default="{}")               # A, b, seen, remaining
    post_interests = db.Column(db.Text, default="{}")      # self-report at end
    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    ended_at = db.Column(db.DateTime)
    # ---- in-app study protocol (see study_flow.py) ----
    step = db.Column(db.String(20), default="consent")
    consent = db.Column(db.Text, default="{}")
    demographics = db.Column(db.Text, default="{}")
    pre_form = db.Column(db.String(1))                     # 'A' or 'B'
    pre_answers = db.Column(db.Text, default="{}")
    pre_score = db.Column(db.Float)
    post_answers = db.Column(db.Text, default="{}")
    post_score = db.Column(db.Float)
    explore_started = db.Column(db.DateTime)
    explore_ended = db.Column(db.DateTime)
    sus_answers = db.Column(db.Text, default="{}")
    sus_score = db.Column(db.Float)
    resque_answers = db.Column(db.Text, default="{}")


class PerfSample(db.Model):
    """Client-side technical measurements, one row per model view."""
    __tablename__ = "perf_samples"
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("study_sessions.id"))
    model_id = db.Column(db.String(80))
    device = db.Column(db.Text)                            # UA, memory, cores
    metrics = db.Column(db.Text)                           # load ms, fps, AR events
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class BehaviorEvent(db.Model):
    __tablename__ = "behavior_events"
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("study_sessions.id"))
    user_id = db.Column(db.Integer, nullable=False)
    event_type = db.Column(db.String(30), nullable=False)
    content_id = db.Column(db.String(80))
    payload = db.Column(db.Text, default="{}")
    reward = db.Column(db.Float)                           # view_end only
    client_ts = db.Column(db.Float)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class RecImpression(db.Model):
    __tablename__ = "rec_impressions"
    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.Integer, db.ForeignKey("study_sessions.id"))
    condition = db.Column(db.String(20))
    items = db.Column(db.Text)                             # ordered list
    scores = db.Column(db.Text)                            # adaptive scores
    clicked_id = db.Column(db.String(80))
    clicked_pos = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


# ----------------------------------------------------------------- helpers --
def assign_condition() -> str:
    """Permuted blocks of 6 (each condition twice) - balanced group sizes."""
    n = StudySession.query.filter_by(session_index=1).count()
    block, pos = divmod(n, 6)
    order = CONDITIONS * 2
    random.Random(1000 + block).shuffle(order)
    return order[pos]


def prior_from_user(user) -> dict:
    return {t: 0.8 for t in user.get_interests_list() if t in TOPICS}


def build_engines(s: StudySession):
    prior = json.loads(s.prior or "{}")
    ada = AdaptiveLinUCB(CATALOG, prior, experience=s.experience,
                         time_budget_min=s.time_budget_min)
    st = json.loads(s.state or "{}")
    if st:
        ada.A, ada.b = np.array(st["A"]), np.array(st["b"])
        ada.seen, ada.remaining = st["seen"], st["remaining"]
    if s.condition == "rule":
        ranker = RuleRec(CATALOG)
    elif s.condition == "static":
        ranker = StaticProfileRec(CATALOG, prior_topics=prior)
    else:
        ranker = ada
    ranker.seen = ada.seen
    return ada, ranker


def save_state(s: StudySession, ada: AdaptiveLinUCB):
    s.state = json.dumps(dict(A=ada.A.tolist(), b=ada.b.tolist(),
                              seen=[int(i) for i in ada.seen],
                              remaining=float(ada.remaining)))


def active_session(user_id):
    sid = fsession.get("study_session_id")
    s = StudySession.query.get(sid) if sid else None
    if s and s.user_id == user_id and s.ended_at is None:
        return s
    return (StudySession.query.filter_by(user_id=user_id, ended_at=None)
            .order_by(StudySession.id.desc()).first())


def start_session(user, condition=None):
    prev = StudySession.query.filter_by(user_id=user.id).count()
    prefs = user.get_preferences()
    s = StudySession(user_id=user.id,
                     condition=condition or assign_condition(),
                     session_index=prev + 1,
                     prior=json.dumps(prior_from_user(user)),
                     experience=EXP.get(user.experience_level, 1),
                     time_budget_min=int(prefs.get("tour_duration", 30)))
    db.session.add(s); db.session.commit()
    fsession["study_session_id"] = s.id
    return s


def item_json(i, reason=None):
    it = CATALOG.items[i]
    return dict(id=it["id"], name=it["model_name"], title=it["title"],
                media=it["media"], depth=it["depth"],
                duration_sec=it["duration_sec"], model_id=it["model_id"],
                model_kind=it["model_kind"], model_url=it["model_url"],
                title_ar=it.get("title_ar"), model_name_ar=it.get("model_name_ar"),
                text_en=it.get("text_en"), text_ar=it.get("text_ar"),
                hotspots=it.get("hotspots"), quiz=it.get("quiz"),
                reason=reason)


def reason_for(ada, i):
    th = ada.theta[:len(TOPICS)]
    t = np.array([CATALOG.items[i]["topics"].get(k, 0) for k in TOPICS])
    top = TOPICS[int(np.argmax(th * t))]
    return top          # topic key; the page shows a translated label


def csv_response(rows, header, name):
    out = io.StringIO(); w = csv.writer(out)
    w.writerow(header); w.writerows(rows)
    r = make_response(out.getvalue())
    r.headers["Content-Disposition"] = f"attachment; filename={name}.csv"
    r.headers["Content-Type"] = "text/csv"
    return r


# ------------------------------------------------------------------ routes --
def register_study(app, admin_required):

    from .study_flow import register_flow
    register_flow(app)

    with app.app_context():
        db.create_all()

    @app.route("/api/catalog")
    def api_catalog():
        return jsonify([item_json(i) for i in range(len(CATALOG.items))])

    @app.route("/api/study/start", methods=["POST"])
    @login_required
    def api_study_start():
        data = request.get_json(silent=True) or {}
        cond = data.get("condition")
        if cond is not None and (cond not in CONDITIONS
                                 or not current_user.is_admin()):
            cond = None                         # only admins may force
        s = start_session(current_user, cond)
        return jsonify(session_id=s.id, session_index=s.session_index)

    @app.route("/api/study/end", methods=["POST"])
    @login_required
    def api_study_end():
        s = active_session(current_user.id)
        if not s:
            return jsonify(error="no active session"), 400
        data = request.get_json(silent=True) or {}
        # self-reported interest per topic (1-5) for inference accuracy
        s.post_interests = json.dumps(data.get("interests", {}))
        s.ended_at = datetime.utcnow()
        db.session.commit()
        fsession.pop("study_session_id", None)
        return jsonify(status="ended")

    @app.route("/api/events", methods=["POST"])
    @login_required
    def api_events():
        s = active_session(current_user.id) or start_session(current_user)
        events = request.get_json(silent=True) or []
        if isinstance(events, dict):
            events = [events]
        ada, _ = build_engines(s)
        updated = False
        for ev in events:
            etype, cid = ev.get("type"), ev.get("content_id")
            reward = None
            if etype == "view_end" and cid in IDX:
                i = IDX[cid]
                reward = engagement_reward(ev, CATALOG.items[i]["duration_sec"])
                if i not in ada.seen:
                    ada.update(i, reward, ev.get("dwell_sec", 0))
                    updated = True
            if etype == "rec_click":
                imp = RecImpression.query.get(ev.get("impression_id"))
                if imp and imp.session_id == s.id and imp.clicked_id is None:
                    imp.clicked_id, imp.clicked_pos = cid, ev.get("position")
            db.session.add(BehaviorEvent(
                session_id=s.id, user_id=current_user.id, event_type=etype,
                content_id=cid, payload=json.dumps(ev), reward=reward,
                client_ts=ev.get("ts")))
        if updated:
            save_state(s, ada)
        db.session.commit()
        return jsonify(status="ok", n=len(events))

    @app.route("/api/recommendations/v2")
    @login_required
    def api_recommendations():
        s = active_session(current_user.id) or start_session(current_user)
        k = min(int(request.args.get("k", 3)), 6)
        ada, ranker = build_engines(s)
        recs = [int(i) for i in ranker.recommend(k)]
        sc = ada.scores()
        imp = RecImpression(session_id=s.id, condition=s.condition,
                            items=json.dumps([CATALOG.ids[i] for i in recs]),
                            scores=json.dumps([round(float(sc[i]), 4) for i in recs]))
        db.session.add(imp); db.session.commit()
        return jsonify(impression_id=imp.id, recommendations=[
            item_json(i, reason_for(ada, i) if s.condition == "adaptive" else None)
            for i in recs])

    # ---- endpoints the existing dashboard.html already calls ------------
    @app.route("/api/agent/insights")
    @login_required
    def api_agent_insights():
        s = active_session(current_user.id)
        if not s:
            return jsonify(message="Start exploring to get insights!", insights=[])
        ada, ranker = build_engines(s)
        nxt = ranker.recommend(1)
        return jsonify(insights=[f"You have explored {len(ada.seen)} items."],
                       inferred_interests=ada.inferred_interests(),
                       engagement_score=len(ada.seen),
                       next_recommendation=item_json(nxt[0]) if nxt else None)

    @app.route("/api/agent/learning-path")
    @app.route("/api/agent/contextual")
    @login_required
    def api_agent_path():
        s = active_session(current_user.id) or start_session(current_user)
        _, ranker = build_engines(s)
        recs = [item_json(int(i)) for i in ranker.recommend(4)]
        return jsonify(recommendations=recs, learning_path=recs)

    @app.route("/api/perf", methods=["POST"])
    def api_perf():
        d = request.get_json(silent=True) or {}
        s = active_session(current_user.id) if current_user.is_authenticated else None
        db.session.add(PerfSample(session_id=s.id if s else None,
                                  model_id=str(d.get("model_id"))[:80],
                                  device=json.dumps(d.get("device", {}))[:4000],
                                  metrics=json.dumps(d.get("metrics", {}))[:8000]))
        db.session.commit()
        return jsonify(status="ok")

    # ---- exports for analysis --------------------------------------------
    @app.route("/admin/export/study/<what>")
    @login_required
    @admin_required
    def export_study(what):
        if what == "sessions":
            rows = [[s.id, s.user_id, s.condition, s.session_index, s.prior,
                     s.experience, s.time_budget_min, s.post_interests,
                     json.dumps(dict(zip(TOPICS, build_engines(s)[0]
                                         .theta[:len(TOPICS)].round(4).tolist()))),
                     s.started_at, s.ended_at]
                    for s in StudySession.query.all()]
            return csv_response(rows, ["session_id", "user_id", "condition",
                                       "session_index", "prior", "experience",
                                       "time_budget_min", "post_interests",
                                       "inferred_interests", "started_at",
                                       "ended_at"], "study_sessions")
        if what == "perf":
            rows = [[p.id, p.session_id, p.model_id, p.device, p.metrics, p.created_at]
                    for p in PerfSample.query.all()]
            return csv_response(rows, ["id", "session_id", "model_id", "device",
                                       "metrics", "created_at"], "perf_samples")
        if what == "protocol":
            cols = ["id", "user_id", "condition", "step", "consent", "demographics",
                    "pre_form", "pre_answers", "pre_score", "post_answers",
                    "post_score", "explore_started", "explore_ended",
                    "sus_answers", "sus_score", "resque_answers", "post_interests"]
            rows = [[getattr(s, c) for c in cols] for s in StudySession.query.all()]
            return csv_response(rows, cols, "study_protocol")
        if what == "events":
            rows = [[e.id, e.session_id, e.user_id, e.event_type, e.content_id,
                     e.reward, e.client_ts, e.created_at, e.payload]
                    for e in BehaviorEvent.query.all()]
            return csv_response(rows, ["id", "session_id", "user_id", "type",
                                       "content_id", "reward", "client_ts",
                                       "server_ts", "payload"], "behavior_events")
        if what == "impressions":
            rows = [[r.id, r.session_id, r.condition, r.items, r.scores,
                     r.clicked_id, r.clicked_pos, r.created_at]
                    for r in RecImpression.query.all()]
            return csv_response(rows, ["id", "session_id", "condition", "items",
                                       "scores", "clicked_id", "clicked_pos",
                                       "created_at"], "rec_impressions")
        return "unknown export", 404
