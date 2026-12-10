"""
In-app study protocol (between-subjects, 3 conditions, fixed exploration time).

  /study/join     anonymous participant account (code P0001 ...), no email
  /study          redirects to the participant's current step
  steps: consent -> demographics -> pretest -> explore -> posttest
         -> questionnaire -> interests -> done
Knowledge test: two parallel forms (A/B); form order counterbalanced by
session id (odd: A then B, even: B then A). Option order is shuffled per
participant; submitted values are the original option indices.
"""
import json, os, random, secrets
from datetime import datetime

from flask import render_template, request, redirect, url_for, session as fsession, abort
from flask_login import login_user, login_required, current_user

from app import db, User

HERE = os.path.dirname(__file__)
KTEST = json.load(open(os.path.join(HERE, "knowledge_test.json"), encoding="utf-8"))
QUEST = json.load(open(os.path.join(HERE, "questionnaires.json"), encoding="utf-8"))
STEPS = ["consent", "demographics", "awareness", "pretest", "explore", "posttest",
         "questionnaire", "interests", "done", "followup", "finished"]
FOLLOWUP_DAYS = float(os.environ.get("FOLLOWUP_DAYS", 7))
EXPLORE_MINUTES = int(os.environ.get("EXPLORE_MINUTES", 20))
TOPIC_LABELS = {"architecture": ("Architecture", "العمارة"),
                "history": ("History & stories", "التاريخ والقصص"),
                "artifacts": ("Artifacts", "القطع الأثرية"),
                "nature": ("Nature & landscape", "الطبيعة"),
                "nabataean": ("Nabataean civilisation", "الحضارة النبطية"),
                "culture": ("Culture & traditions", "الثقافة والتقاليد"),
                "epigraphy": ("Inscriptions", "النقوش"),
                "daily_life": ("Daily life in the past", "الحياة اليومية قديمًا"),
                "trade": ("Trade & pilgrimage routes", "التجارة وطرق الحج")}


def form_items(s, which):
    form = s.pre_form if which == "pre" else ("B" if s.pre_form == "A" else "A")
    from .study import CATALOG
    tour = {it["model_id"] for it in CATALOG.items}
    items = [q for q in KTEST if q["form"] == form and q["model_id"] in tour]
    out = []
    for qi, q in enumerate(items):
        order = list(range(len(q["options"])))
        random.Random(s.id * 1000 + int(q["id"][1:])).shuffle(order)
        out.append(dict(q, order=order))
    return form, out


def score_test(items, form_data):
    answers, correct = {}, 0
    for q in items:
        v = form_data.get(q["id"])
        answers[q["id"]] = int(v) if v not in (None, "") else None
        correct += int(answers[q["id"]] == q["answer"])
    return answers, round(100.0 * correct / len(items), 2)


def sus_score(ans):
    total = 0
    for i in range(1, 11):
        r = ans[f"SUS{i}"]
        total += (r - 1) if i % 2 else (5 - r)
    return total * 2.5


def register_flow(app):
    from .study import StudySession, start_session, active_session

    def current_study():
        s = active_session(current_user.id)
        if s is None:
            s = (StudySession.query.filter_by(user_id=current_user.id)
                 .order_by(StudySession.id.desc()).first())
        return s

    def advance(s, nxt):
        s.step = nxt
        db.session.commit()
        return redirect(url_for("study_home"))

    @app.route("/study/join", methods=["GET", "POST"])
    def study_join():
        if request.method == "POST":
            n = User.query.filter(User.username.like("P%")).count() + 1
            code = f"P{n:04d}"
            while User.query.filter_by(username=code).first():
                n += 1; code = f"P{n:04d}"
            u = User(username=code, email=f"{code}@study.local", role="user")
            pin = f"{secrets.randbelow(10000):04d}"
            u.set_password(pin)                         # code + PIN to return for the follow-up test
            fsession["study_pin"] = pin
            db.session.add(u); db.session.commit()
            login_user(u)
            s = start_session(u, study=True)
            s.pre_form = "A" if s.id % 2 else "B"
            s.step = "consent"
            db.session.commit()
            return redirect(url_for("study_home"))
        return render_template("study.html", step="join", title="Study")

    @app.route("/study/resume", methods=["GET", "POST"])
    def study_resume():
        err = None
        if request.method == "POST":
            u = User.query.filter_by(username=request.form.get("code", "").strip().upper()).first()
            if u and u.check_password(request.form.get("pin", "").strip()):
                login_user(u)
                return redirect(url_for("study_home"))
            err = True
        return render_template("study.html", step="resume", title="Study", err=err)

    @app.route("/study")
    @login_required
    def study_home():
        s = current_study()
        if s is None:
            return redirect(url_for("study_join"))
        lang = fsession.get("language", "en")
        if s.step == "done" and s.ended_at and \
                (datetime.utcnow() - s.ended_at).total_seconds() >= FOLLOWUP_DAYS * 86400:
            s.step = "followup"; db.session.commit()
        ctx = dict(step=s.step, s=s, lang=lang, title="Study", pin=fsession.get("study_pin"),
                   followup_days=int(FOLLOWUP_DAYS),
                   explore_minutes=EXPLORE_MINUTES, quest=QUEST,
                   topics=TOPIC_LABELS)
        if s.step in ("pretest", "posttest", "followup"):
            ctx["form"], ctx["items"] = form_items(s, "pre" if s.step == "pretest" else "post")
        if s.step == "explore":
            return redirect(url_for("study_explore"))
        return render_template("study.html", **ctx)

    @app.route("/study/submit/<step>", methods=["POST"])
    @login_required
    def study_submit(step):
        s = current_study()
        if s is None or s.step != step:
            return redirect(url_for("study_home"))
        f = request.form
        if step == "consent":
            if not f.get("agree"):
                return redirect(url_for("study_home"))
            minor = f.get("age_group") == "under18"
            if minor and not (f.get("guardian_agree") and f.get("guardian_name")):
                return redirect(url_for("study_home"))
            s.consent = json.dumps(dict(agree=True, age_group=f.get("age_group"),
                                        guardian=f.get("guardian_name") if minor else None,
                                        ts=datetime.utcnow().isoformat()))
            return advance(s, "demographics")
        if step == "demographics":
            s.demographics = json.dumps({k: f.get(k) for k in
                ["gender", "visitor_type", "language", "ar_experience",
                 "visited_alula", "heritage_interest"]})
            # questionnaire interests -> prior for static/adaptive conditions
            u = current_user
            u.interests = ",".join(f.getlist("interests"))
            u.experience_level = f.get("experience_level", "beginner")
            from .study import prior_from_user, EXP
            s.prior = json.dumps(prior_from_user(u))
            s.experience = EXP.get(u.experience_level, 1)
            s.time_budget_min = EXPLORE_MINUTES
            return advance(s, "awareness")
        if step == "awareness":
            s.awareness_pre = json.dumps({q["id"]: int(f.get(q["id"], 3)) for q in QUEST["awareness"]})
            return advance(s, "pretest")
        if step in ("pretest", "posttest"):
            _, items = form_items(s, "pre" if step == "pretest" else "post")
            answers, score = score_test(items, f)
            if step == "pretest":
                s.pre_answers, s.pre_score = json.dumps(answers), score
                return advance(s, "explore")
            s.post_answers, s.post_score = json.dumps(answers), score
            return advance(s, "questionnaire")
        if step == "questionnaire":
            sus = {q["id"]: int(f.get(q["id"], 3)) for q in QUEST["sus"]}
            rq = {q["id"]: int(f.get(q["id"], 3)) for q in QUEST["resque"]}
            s.sus_answers, s.sus_score = json.dumps(sus), sus_score(sus)
            s.resque_answers = json.dumps(rq)
            s.awareness_post = json.dumps({q["id"]: int(f.get(q["id"], 3)) for q in QUEST["awareness"]})
            s.extra_scales = json.dumps({q["id"]: int(f.get(q["id"], 3))
                                         for k in ("immersion", "gamification", "agent") for q in QUEST[k]})
            return advance(s, "interests")
        if step == "interests":
            s.post_interests = json.dumps({t: int(f.get(t, 3)) for t in TOPIC_LABELS})
            s.ended_at = datetime.utcnow()
            return advance(s, "done")
        if step == "followup":
            _, items = form_items(s, "post")
            answers, score = score_test(items, f)
            s.followup_answers, s.followup_score = json.dumps(answers), score
            s.followup_at = datetime.utcnow()
            return advance(s, "finished")
        abort(400)

    @app.route("/study/explore")
    @login_required
    def study_explore():
        s = current_study()
        if s is None or s.step != "explore":
            return redirect(url_for("study_home"))
        if s.explore_started is None:
            s.explore_started = datetime.utcnow(); db.session.commit()
        elapsed = (datetime.utcnow() - s.explore_started).total_seconds()
        return render_template("explore.html", title="Explore AlUla",
                               remaining_sec=max(0, EXPLORE_MINUTES * 60 - int(elapsed)),
                               study_mode=True)

    @app.route("/study/explore/finish", methods=["POST"])
    @login_required
    def study_explore_finish():
        s = current_study()
        if s and s.step == "explore":
            s.explore_ended = datetime.utcnow()
            return advance(s, "posttest")
        return redirect(url_for("study_home"))

    @app.route("/explore")
    def free_explore():
        """Same interface outside the study (public; guest account created on first use)."""
        return render_template("explore.html", title="Explore AlUla",
                               remaining_sec=0, study_mode=False)
