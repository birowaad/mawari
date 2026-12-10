"""
AlUla heritage knowledge graph (knowledge-engineering layer).

Entities: heritage objects (catalogue model_ids) and concepts
(civilisation, place, route, material, function, process, craft, period).
Triples (subject, predicate, object) are used for
  1. KG relatedness between objects  -> recommender bonus + explanations
  2. Quests (gamification)          -> same for every condition
  3. Question answering by the guide agent (facts verbalised from triples)
"""
from itertools import combinations

C = {  # concept id: (English, Arabic, type)
    "nabataeans": ("the Nabataeans", "الأنباط", "civilisation"),
    "lihyanites": ("the Dadanite/Lihyanite kingdom", "مملكة دادان ولحيان", "civilisation"),
    "bedouin": ("Bedouin culture", "الثقافة البدوية", "culture"),
    "hegra": ("Hegra", "الحِجر", "place"),
    "alula_oasis": ("the AlUla oasis", "واحة العلا", "place"),
    "incense_route": ("the incense trade route", "طريق البخور", "route"),
    "sandstone": ("sandstone", "الحجر الرملي", "material"),
    "clay": ("fired clay", "الطين المحروق (الفخار)", "material"),
    "mudbrick": ("mudbrick", "الطين (اللبِن)", "material"),
    "palm": ("palm wood and fronds", "جذوع النخل وجريده", "material"),
    "goat_hair": ("goat hair", "شعر الماعز", "material"),
    "metal": ("metal (brass/copper)", "المعدن (النحاس)", "material"),
    "burial": ("burial", "الدفن", "function"),
    "trade": ("trade and transport", "التجارة والنقل", "function"),
    "daily_life": ("daily life", "الحياة اليومية", "function"),
    "hospitality": ("hospitality", "الضيافة", "function"),
    "dwelling": ("housing", "السكن", "function"),
    "defence": ("defence", "الدفاع", "function"),
    "agriculture": ("agriculture", "الزراعة", "function"),
    "carving": ("rock carving", "النحت في الصخر", "process"),
    "erosion": ("natural erosion", "التعرية الطبيعية", "process"),
    "inscriptions": ("inscriptions", "النقوش", "feature"),
    "pottery_craft": ("pottery making", "صناعة الفخار", "craft"),
    "weaving": ("weaving", "النسيج", "craft"),
    "first_century": ("the 1st century BCE–1st century CE", "القرن الأول ق.م – الأول م", "period"),
}

T = [  # (subject, predicate, object)
    ("qasr_al_farid", "located_in", "hegra"), ("qasr_al_farid", "built_by", "nabataeans"),
    ("qasr_al_farid", "made_of", "sandstone"), ("qasr_al_farid", "used_for", "burial"),
    ("qasr_al_farid", "made_by_process", "carving"), ("qasr_al_farid", "dates_to", "first_century"),
    ("hegra_tomb", "located_in", "hegra"), ("hegra_tomb", "built_by", "nabataeans"),
    ("hegra_tomb", "made_of", "sandstone"), ("hegra_tomb", "used_for", "burial"),
    ("hegra_tomb", "made_by_process", "carving"), ("hegra_tomb", "has_feature", "inscriptions"),
    ("ancient_pottery", "built_by", "nabataeans"), ("ancient_pottery", "made_of", "clay"),
    ("ancient_pottery", "used_for", "daily_life"), ("ancient_pottery", "craft", "pottery_craft"),
    ("ancient_pottery", "dates_to", "first_century"),
    ("roman_oil_lamp", "made_of", "clay"), ("roman_oil_lamp", "used_for", "daily_life"),
    ("roman_oil_lamp", "craft", "pottery_craft"), ("roman_oil_lamp", "related_to", "nabataeans"),
    ("camel", "part_of", "incense_route"), ("camel", "used_for", "trade"),
    ("camel", "related_to", "bedouin"), ("camel", "related_to", "lihyanites"),
    ("oasis", "located_in", "alula_oasis"), ("oasis", "used_for", "agriculture"),
    ("oasis", "part_of", "incense_route"), ("oasis", "related_to", "lihyanites"),
    ("tent", "made_of", "goat_hair"), ("tent", "related_to", "bedouin"),
    ("tent", "used_for", "dwelling"), ("tent", "craft", "weaving"),
    ("dallah_coffee", "used_for", "hospitality"), ("dallah_coffee", "made_of", "metal"),
    ("dallah_coffee", "related_to", "bedouin"),
    ("alula_old_town", "located_in", "alula_oasis"), ("alula_old_town", "made_of", "mudbrick"),
    ("alula_old_town", "used_for", "dwelling"), ("alula_old_town", "used_for", "defence"),
    ("alula_old_town", "part_of", "incense_route"),
    ("alula_old_house", "located_in", "alula_oasis"), ("alula_old_house", "made_of", "mudbrick"),
    ("alula_old_house", "made_of", "palm"), ("alula_old_house", "used_for", "dwelling"),
    ("elephant_rock", "made_of", "sandstone"), ("elephant_rock", "made_by_process", "erosion"),
]

PRED = {"located_in": ("is in", "يقع في"), "built_by": ("was made by", "صنعه"),
        "made_of": ("is made of", "مصنوع من"), "used_for": ("was used for", "استُخدم في"),
        "made_by_process": ("was shaped by", "تشكّل بفعل"), "dates_to": ("dates to", "يعود إلى"),
        "has_feature": ("has", "يحمل"), "craft": ("involves", "يرتبط بـ"),
        "related_to": ("is connected with", "يرتبط بـ"), "part_of": ("was part of", "يُعدّ جزءًا من")}

NEIGH = {}
for s, p, o in T:
    NEIGH.setdefault(s, set()).add(o)


def relatedness(a, b):
    """Jaccard similarity of the concept neighbourhoods of two objects."""
    na, nb = NEIGH.get(a, set()), NEIGH.get(b, set())
    return len(na & nb) / len(na | nb) if na and nb else 0.0


def shared(a, b):
    return sorted(NEIGH.get(a, set()) & NEIGH.get(b, set()))


def label(cid, ar=False):
    return C[cid][1] if ar else C[cid][0]


def explain_link(a, b, names, ar=False):
    """'Like X, Y is connected with the Nabataeans' – None if unrelated."""
    sh = shared(a, b)
    if not sh:
        return None
    c = label(sh[0], ar)
    return (f"مثل «{names[a]}»، يرتبط هذا بـ{c}" if ar else f"Like “{names[a]}”, this is linked to {c}")


def facts(names, ar=False):
    """Verbalise triples as short sentences for the Q&A agent."""
    out = []
    for s, p, o in T:
        if s in names:
            if label(o).replace("the ", "").lower() in names[s].lower():
                continue                      # skip trivial facts ("AlUla Oasis is in the AlUla oasis")
            pe, pa = PRED[p]
            out.append((s, f"{names[s]} {pa} {label(o, True)}" if ar else f"{names[s]} {pe} {label(o)}"))
    return out


# ---------------------------------------------------------------- quests --
def objects_with(concept):
    return {s for s, p, o in T if o == concept}


QUESTS = [
    dict(id="incense", en="On the Incense Route", ar="على طريق البخور",
         goal_en="Explore 3 places or things linked to the incense trade route",
         goal_ar="استكشف 3 أماكن أو أشياء مرتبطة بطريق البخور",
         kind="objects_viewed", objects=sorted(objects_with("incense_route") | objects_with("trade")), n=3, points=50),
    dict(id="hegra", en="Secrets of Hegra", ar="أسرار الحِجر",
         goal_en="Open all hotspots of 2 tombs in Hegra", goal_ar="افتح كل النقاط التفاعلية لمقبرتين في الحِجر",
         kind="hotspots_completed", objects=sorted(objects_with("hegra")), n=2, points=60),
    dict(id="builders", en="Builders of the Desert", ar="بُناة الصحراء",
         goal_en="Discover objects made of 3 different materials", goal_ar="اكتشف أشياء مصنوعة من 3 مواد مختلفة",
         kind="materials", n=3, points=50),
    dict(id="oasis_life", en="Life in the Oasis", ar="الحياة في الواحة",
         goal_en="Read the in-depth stories of 2 objects about daily life or housing",
         goal_ar="اقرأ القصص المفصّلة لشيئين عن الحياة اليومية أو السكن",
         kind="deep_read", objects=sorted(objects_with("daily_life") | objects_with("dwelling")), n=2, points=50),
    dict(id="quiz", en="Heritage Quiz Champion", ar="بطل اختبارات التراث",
         goal_en="Answer 4 quick quizzes correctly", goal_ar="أجب عن 4 اختبارات سريعة إجابة صحيحة",
         kind="quiz_correct", n=4, points=60),
    dict(id="ar", en="AR Explorer", ar="مستكشف الواقع المعزز",
         goal_en="Place 2 different objects in your space with AR", goal_ar="ضع شيئين مختلفين في مكانك بالواقع المعزز",
         kind="ar_objects", n=2, points=60),
]


def materials_of(obj):
    return {o for s, p, o in T if s == obj and p == "made_of"}
