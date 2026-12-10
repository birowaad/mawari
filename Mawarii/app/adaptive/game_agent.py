"""
Gamification engine + intelligent guide agent ("Sana" / سنا).

Gamification (identical in every experimental condition, so it is a constant,
not a confound): points, levels, badges and knowledge-graph quests, all
computed on the server from the logged behaviour events (single source of
truth, cannot be inflated from the browser).

Agent = perceive -> reason -> act loop:
  perceive : behaviour events, current unit, game state, learner model
  reason   : prioritised rules with rate limits (one message / 40 s)
  act      : short message + optional action (open unit, start AR, quiz)
The agent core (hints, AR nudges, quest prompts, Q&A) is the same in all
conditions; the personalisation layer (interest-based suggestions and
"I noticed you enjoy ..." messages) is active only in the adaptive condition.
"""
import json, re, time
from datetime import datetime

from flask import jsonify, request, session as fsession

from app import db
from . import kg

LEVELS = [(0, "Visitor", "زائر"), (100, "Explorer", "مستكشف"), (250, "Traveller", "رحّالة"),
          (450, "Caravan Expert", "خبير القوافل"), (700, "Heritage Guardian", "حارس التراث"),
          (1000, "AlUla Ambassador", "سفير العلا")]

BADGES = {
    "first_ar": ("AR Pioneer", "رائد الواقع المعزز", "🕶️"),
    "curious": ("Curious Mind", "عقل فضولي", "🧠"),
    "quizmaster": ("Quiz Master", "سيد الاختبارات", "🏆"),
    "nabataean": ("Friend of the Nabataeans", "صديق الأنباط", "🏛️"),
    "explorer": ("AlUla Explorer", "رحّالة العلا", "🧭"),
}


# --------------------------------------------------------------- state ----
def game_state(session_id, catalog):
    from .study import BehaviorEvent
    items = {it["id"]: it for it in catalog.items}
    ev = (BehaviorEvent.query.filter_by(session_id=session_id)
          .order_by(BehaviorEvent.id).all())
    pts, log = 0, []
    done_units, viewed_objs, quiz_ok, ar_objs, deep_objs, hs_objs = set(), set(), 0, set(), set(), set()
    units_by_obj = {}
    for e in ev:
        p = json.loads(e.payload or "{}")
        it = items.get(e.content_id)
        obj = it["model_id"] if it else None
        if e.event_type == "view_end" and it:
            if p.get("dwell_sec", 0) >= 5:
                viewed_objs.add(obj)
            if p.get("completed") and e.content_id not in done_units:
                done_units.add(e.content_id); pts += 10 * it["depth"]
                units_by_obj.setdefault(obj, set()).add(e.content_id)
                if it["media"] == "text": deep_objs.add(obj)
                if it["media"] == "hotspot3d": hs_objs.add(obj)
            if p.get("quiz_correct") == 1 and it["media"] == "quiz":
                quiz_ok += 1; pts += 20
        elif e.event_type == "interaction" and obj:
            k = p.get("kind")
            if k == "hotspot": pts += 5
            if k == "ar_enter" and obj not in ar_objs:
                ar_objs.add(obj); pts += 15
        elif e.event_type == "rating":
            pts += 2
    # quests
    quests = []
    for q in kg.QUESTS:
        if q["kind"] == "objects_viewed": prog = len(viewed_objs & set(q["objects"]))
        elif q["kind"] == "hotspots_completed": prog = len(hs_objs & set(q["objects"]))
        elif q["kind"] == "materials": prog = len(set().union(*[kg.materials_of(o) for o in viewed_objs]) if viewed_objs else set())
        elif q["kind"] == "deep_read": prog = len(deep_objs & set(q["objects"]))
        elif q["kind"] == "quiz_correct": prog = quiz_ok
        elif q["kind"] == "ar_objects": prog = len(ar_objs)
        else: prog = 0
        done = prog >= q["n"]
        if done: pts += q["points"]
        quests.append(dict(id=q["id"], en=q["en"], ar=q["ar"], goal_en=q["goal_en"], goal_ar=q["goal_ar"],
                           progress=min(prog, q["n"]), n=q["n"], points=q["points"], done=done))
    # badges
    tour_objs = {it["model_id"] for it in catalog.items}
    nab = (kg.objects_with("nabataeans") | {s for s, p, o in kg.T if o == "nabataeans"}) & tour_objs
    full_obj = any(len(units_by_obj.get(o, set())) >= 4 for o in units_by_obj)
    badges = [b for b, cond in [("first_ar", len(ar_objs) >= 1), ("curious", full_obj),
                                ("quizmaster", quiz_ok >= 5), ("nabataean", nab and nab <= viewed_objs),
                                ("explorer", len(viewed_objs) >= 8)] if cond]
    lvl = max(i for i, (t, _, _) in enumerate(LEVELS) if pts >= t)
    nxt = LEVELS[lvl + 1][0] if lvl + 1 < len(LEVELS) else None
    return dict(points=pts, level=lvl, level_en=LEVELS[lvl][1], level_ar=LEVELS[lvl][2],
                level_floor=LEVELS[lvl][0], next_level_at=nxt,
                badges=[dict(id=b, en=BADGES[b][0], ar=BADGES[b][1], icon=BADGES[b][2]) for b in badges],
                quests=quests, viewed_objects=sorted(viewed_objs), ar_objects=sorted(ar_objs),
                quiz_correct=quiz_ok, events=len(ev))


# --------------------------------------------------------------- agent ----
def _txt(ar, en, a):
    return a if ar else en


def agent_decide(s, ada, catalog, gstate, current_id, ar, now=None):
    """Return (rule_id, message, action) or None. Rate-limited via session state."""
    from .study import BehaviorEvent, IDX
    now = now or time.time()
    st = json.loads(s.state or "{}")
    ag = st.get("agent", {"last": 0, "counts": {}})
    if now - ag.get("last", 0) < 40:
        return None
    counts = ag["counts"]
    can = lambda r, mx=1: counts.get(r, 0) < mx
    items = catalog.items
    cur = items[IDX[current_id]] if current_id in IDX else None
    ends = (BehaviorEvent.query.filter_by(session_id=s.id, event_type="view_end")
            .order_by(BehaviorEvent.id.desc()).limit(3).all())
    last = [json.loads(e.payload or "{}") for e in ends]
    adaptive = s.condition == "adaptive"
    decision = None

    if gstate["events"] <= 1 and can("welcome"):
        q = gstate["quests"][0]
        decision = ("welcome", _txt(ar, f"Hi, I'm Sana, your AlUla guide! Collect points by exploring, opening hotspots and answering quizzes. First quest: {q['en']} – {q['goal_en']}.",
                                    f"أهلًا، أنا سنا، مرشدتك في العلا! اجمعي النقاط بالاستكشاف وفتح النقاط التفاعلية وحل الاختبارات. أول مهمة: {q['ar']} – {q['goal_ar']}."), None)
    elif len(last) >= 2 and all(l.get("skipped") for l in last[:2]) and can("skips", 2):
        if adaptive and ada.rewards:
            i = next((j for j in ada.recommend(3) if items[j]["duration_sec"] <= 90), ada.recommend(1)[0])
            it = items[i]
            decision = ("skips", _txt(ar, f"Looks like those weren't for you. Based on what you enjoyed, try “{it['title']}” – it's short.",
                                      f"يبدو أن ذلك لم يشدّك. بناءً على ما أعجبك، جرّبي «{it.get('title_ar') or it['title']}»، إنه قصير."),
                        dict(type="open", id=it["id"]))
        else:
            decision = ("skips", _txt(ar, "Not quite your thing? Try a quick quiz or a short audio story – they take about a minute.",
                                      "لم يشدّك ذلك؟ جرّبي اختبارًا سريعًا أو قصة صوتية قصيرة، تستغرق دقيقة تقريبًا."), None)
    elif cur and cur["media"] == "hotspot3d" and cur["model_kind"] == "glb" and can("hotspot_hint", 2) \
            and request.args.get("idle_sec", type=float, default=0) >= 15:
        decision = ("hotspot_hint", _txt(ar, "Tip: tap the numbered points on the model – each one reveals a secret (+5 points).",
                                         "تلميح: اضغطي على النقاط المرقّمة على المجسم، كل نقطة تكشف سرًّا (+5 نقاط)."), None)
    elif cur and cur["model_kind"] == "glb" and not gstate["ar_objects"] and len(gstate["viewed_objects"]) >= 3 and can("ar_nudge", 2):
        decision = ("ar_nudge", _txt(ar, f"Want to see “{cur['model_name']}” in your own room? Press the AR button (+15 points).",
                                     f"هل تريدين رؤية «{cur.get('model_name_ar') or cur['model_name']}» في غرفتك؟ اضغطي زر الواقع المعزز (+15 نقطة)."),
                    dict(type="ar"))
    else:
        near = [q for q in gstate["quests"] if not q["done"] and q["n"] - q["progress"] == 1]
        if near and can("quest_" + near[0]["id"]):
            q = near[0]
            decision = ("quest_" + q["id"], _txt(ar, f"Just one more step to finish “{q['en']}” (+{q['points']} points): {q['goal_en']}.",
                                                 f"خطوة واحدة فقط لإكمال «{q['ar']}» (+{q['points']} نقطة): {q['goal_ar']}."), None)
        elif cur and cur["media"] == "text" and last and last[0].get("completed") and can("consolidate", 2):
            qid = cur["model_id"] + ".quiz"
            if qid in IDX and IDX[qid] not in ada.seen:
                decision = ("consolidate", _txt(ar, "Great reading! Test yourself with the quick quiz on the same topic (+20 points).",
                                                "قراءة رائعة! اختبري نفسك بالاختبار السريع عن الموضوع نفسه (+20 نقطة)."),
                            dict(type="open", id=qid))
        if decision is None and adaptive and len(ada.rewards) >= 3 and can("interest", 2):
            inf = ada.inferred_interests()
            top = max(inf, key=inf.get)
            if inf[top] > 0.25 and top != ag.get("last_top"):
                ag["last_top"] = top
                lab = kg_topic_label(top, ar)
                decision = ("interest", _txt(ar, f"I notice you enjoy {lab}. I'll suggest more content like that.",
                                             f"لاحظتُ أنك تستمتعين بـ{lab}، سأقترح عليكِ محتوى أكثر من هذا النوع."), None)
    if decision:
        counts[decision[0]] = counts.get(decision[0], 0) + 1
        ag["last"] = now; ag["counts"] = counts
        st["agent"] = ag; s.state = json.dumps(st)
    return decision


TOPIC_LABELS = {"architecture": ("architecture", "العمارة"), "history": ("history", "التاريخ"),
                "artifacts": ("artifacts", "القطع الأثرية"), "nature": ("nature", "الطبيعة"),
                "nabataean": ("the Nabataean civilisation", "الحضارة النبطية"), "culture": ("culture and traditions", "الثقافة والتقاليد"),
                "epigraphy": ("inscriptions", "النقوش"), "daily_life": ("daily life in the past", "الحياة اليومية قديمًا"),
                "trade": ("trade routes", "طرق التجارة")}


def kg_topic_label(t, ar):
    return TOPIC_LABELS.get(t, (t, t))[1 if ar else 0]


# ------------------------------------------------------ question answering --
_AR_NORM = [(re.compile("[إأآا]"), "ا"), (re.compile("ى"), "ي"), (re.compile("ة"), "ه"),
            (re.compile("[ً-ْـ]"), "")]


def norm(t):
    t = t.lower()
    for rx, rep in _AR_NORM:
        t = rx.sub(rep, t)
    return t


class QA:
    """TF-IDF (character n-grams, robust for Arabic morphology) retrieval over
    the catalogue texts and verbalised knowledge-graph facts."""
    def __init__(self, catalog):
        from sklearn.feature_extraction.text import TfidfVectorizer
        self.docs = {"en": [], "ar": []}
        names_en = {it["model_id"]: it["model_name"] for it in catalog.items}
        names_ar = {it["model_id"]: it.get("model_name_ar") or it["model_name"] for it in catalog.items}
        for it in catalog.items:
            for lang, key in (("en", "text_en"), ("ar", "text_ar")):
                if it.get(key):
                    self.docs[lang].append((it["model_id"], it["id"], it[key]))
            for h in it.get("hotspots") or []:
                self.docs["en"].append((it["model_id"], it["id"], f"{it['model_name']}: {h['label_en']} – {h['text_en']}"))
                self.docs["ar"].append((it["model_id"], it["id"], f"{it.get('model_name_ar')}: {h['label_ar']} – {h['text_ar']}"))
        for mid, f in kg.facts(names_en):
            self.docs["en"].append((mid, mid + ".intro", f + "."))
        for mid, f in kg.facts(names_ar, ar=True):
            self.docs["ar"].append((mid, mid + ".intro", f + "."))
        # hybrid lexical retrieval: word TF-IDF (content words) + character
        # n-grams (Arabic prefixes/suffixes, spelling variants)
        stop_ar = ["ما","ماذا","لماذا","كيف","هل","من","في","على","عن","الى","هو","هي","التي","الذي","هذا","هذه","متى","اين"]
        self.vec, self.mat = {}, {}
        for lang in ("en", "ar"):
            texts = [d[2] for d in self.docs[lang]]
            w = TfidfVectorizer(analyzer="word", preprocessor=norm, sublinear_tf=True,
                                stop_words="english" if lang == "en" else [norm(x) for x in stop_ar],
                                token_pattern=r"(?u)\b\w\w+\b")
            ch = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), preprocessor=norm, sublinear_tf=True)
            self.vec[lang] = (w, ch)
            self.mat[lang] = (w.fit_transform(texts), ch.fit_transform(texts))

    def ask(self, q, ar=None):
        lang = "ar" if re.search(r"[\u0600-\u06FF]", q) else "en"   # answer in the question's language
        w, ch = self.vec[lang]; mw, mc = self.mat[lang]
        sw = (mw @ w.transform([q]).T).toarray().ravel()
        sc = (mc @ ch.transform([q]).T).toarray().ravel()
        sims = 0.6 * sw + 0.4 * sc
        i = int(sims.argmax())
        return self.docs[lang][i], float(sims[i]), float(sw[i])


# ------------------------------------------------------------------ routes --
def register_game_agent(app):
    from .study import (CATALOG, BehaviorEvent, active_session, start_session,
                        ensure_user, build_engines, IDX)
    qa = QA(CATALOG)

    def _session():
        user = ensure_user()
        return active_session(user.id) or start_session(user)

    @app.route("/api/game/state")
    def api_game_state():
        s = _session()
        return jsonify(game_state(s.id, CATALOG))

    @app.route("/api/agent/next")
    def api_agent_next():
        s = _session()
        ar = fsession.get("language", "en") == "ar"
        ada, _ = build_engines(s)
        g = game_state(s.id, CATALOG)
        cur = request.args.get("current")
        d = agent_decide(s, ada, CATALOG, g, cur, ar)
        if not d:
            db.session.commit()
            return jsonify(message=None)
        rule, msg, action = d
        e = BehaviorEvent(session_id=s.id, user_id=s.user_id, event_type="agent_message",
                          content_id=cur, payload=json.dumps(dict(rule=rule, action=action)))
        db.session.add(e); db.session.commit()
        return jsonify(message=msg, rule=rule, action=action, message_id=e.id)

    @app.route("/api/agent/ask", methods=["POST"])
    def api_agent_ask():
        s = _session()
        ar = fsession.get("language", "en") == "ar"
        q = ((request.get_json(silent=True) or {}).get("q") or "").strip()[:300]
        if not q:
            return jsonify(answer=None)
        (mid, unit, text), score, word_score = qa.ask(q, ar)
        ok = score >= 0.15 and word_score > 0      # at least one shared content word
        ar = bool(re.search(r"[\u0600-\u06FF]", q))
        ans = text if ok else _txt(ar, "I don't know that yet. Try asking about Hegra's tombs, the oasis, the incense route, Bedouin tents or Arabic coffee.",
                                   "لا أعرف ذلك بعد. جرّبي السؤال عن مقابر الحِجر أو الواحة أو طريق البخور أو بيت الشَّعر أو القهوة العربية.")
        e = BehaviorEvent(session_id=s.id, user_id=s.user_id, event_type="agent_question",
                          content_id=unit if ok else None,
                          payload=json.dumps(dict(q=q, score=round(score, 3), answered=ok)))
        db.session.add(e); db.session.commit()
        return jsonify(answer=ans, open=unit if ok and unit in IDX else None, score=round(score, 3))
