"""
Simulation study (synthetic users, real app catalogue) - checks adaptation behaviour and preference
inference before the real user study. Report as SIMULATION results only.
Usage: python simulate.py --users 500 --seed 7
"""
import argparse, json, os, random, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "Mawarii", "app", "adaptive"))
from scipy.stats import spearmanr
from recommender import (Catalog, TOPICS, MEDIA, AdaptiveLinUCB, RandomRec,
                         PopularityRec, RuleRec, StaticProfileRec)

SITES = {"Qasr al-Farid": ["nabataean", "architecture"],
         "AlUla Old Town": ["daily_life", "architecture"],
         "Hegra Tombs": ["nabataean", "antiquities", "epigraphy"],
         "Dadan Lion Tombs": ["lihyanite", "antiquities"],
         "Jabal Ikmah": ["epigraphy", "lihyanite", "history_narrative"],
         "Desert Oasis": ["nature", "daily_life"]}
POINTS = {"Qasr al-Farid": 50, "AlUla Old Town": 40, "Hegra Tombs": 60,
          "Dadan Lion Tombs": 45, "Jabal Ikmah": 35, "Desert Oasis": 30}


def build_catalog(rng):
    """Example catalog: 6 sites x 8 content units = 48 items."""
    items, n = [], 0
    for site, tags in SITES.items():
        for j in range(8):
            topics = {t: rng.uniform(0.6, 1.0) for t in tags}
            extra = rng.choice([t for t in TOPICS if t not in tags])
            topics[extra] = rng.uniform(0.2, 0.7)
            items.append(dict(id=f"C{n:03d}", site=site, topics=topics,
                              media=MEDIA[j % len(MEDIA)], depth=1 + j % 3,
                              duration_sec=int(rng.integers(60, 240)),
                              points=POINTS[site]))
            n += 1
    return items


def make_user(rng, drift):
    true = np.full(len(TOPICS), 0.1)
    fav = rng.choice(len(TOPICS), size=2, replace=False)
    true[fav] = rng.uniform(0.7, 1.0, size=2)
    # questionnaire: user ticks 2 interests, one of which may be wrong
    picked = [fav[0], fav[1] if rng.random() > 0.4 else rng.integers(len(TOPICS))]
    prior = {TOPICS[i]: 0.8 for i in picked}
    shift = None
    if drift:
        new = rng.integers(len(TOPICS)); shift = (fav[1], new)
    return true, prior, shift


def respond(true, item_x, rng):
    u = float(item_x[:len(TOPICS)] @ true)
    return float(np.clip(u + rng.normal(0, 0.08), 0, 1))


def run(n_users, seed, steps=12, k=3, drift_frac=0.3):
    rng = np.random.default_rng(seed); random.seed(seed)
    cat = Catalog.load(os.path.join(os.path.dirname(__file__), "..", "Mawarii",
                                    "app", "adaptive", "catalog.json"))  # real app catalog
    pop = rng.uniform(0, 1, len(cat.items))
    algos = ["adaptive", "adaptive_noctx", "static", "rule", "popularity", "random"]
    res = {a: dict(reward=[], hit=[], ndcg=[], rho=[]) for a in algos}
    curve = {a: np.zeros(steps) for a in algos}

    for u in range(n_users):
        true0, prior, shift = make_user(rng, rng.random() < drift_frac)
        for a in algos:
            r2 = np.random.default_rng(seed * 1000 + u)
            true = true0.copy()
            if a == "adaptive":
                m = AdaptiveLinUCB(cat, prior, experience=2, time_budget_min=40)
            elif a == "adaptive_noctx":
                m = AdaptiveLinUCB(cat, prior, experience=2, time_budget_min=40,
                                   use_context=False)
            elif a == "static": m = StaticProfileRec(cat, prior_topics=prior)
            elif a == "rule": m = RuleRec(cat)
            elif a == "popularity": m = PopularityRec(cat, popularity=pop)
            else: m = RandomRec(cat, rng=r2)
            for t in range(steps):
                if shift and t == steps // 2:          # interest drift mid-visit
                    true[shift[0]] = 0.1; true[shift[1]] = 0.9
                recs = m.recommend(k)
                util = cat.X[:, :len(TOPICS)] @ true
                unseen = [i for i in range(len(util)) if i not in m.seen]
                top_q = np.quantile(util[unseen], 0.75)
                rel = [util[i] for i in recs]
                ideal = sorted(util[unseen], reverse=True)[:k]
                dcg = sum(r / np.log2(j + 2) for j, r in enumerate(rel))
                idcg = sum(r / np.log2(j + 2) for j, r in enumerate(ideal))
                res[a]["ndcg"].append(dcg / idcg)
                res[a]["hit"].append(float(util[recs[0]] >= top_q))
                choice = recs[0]
                r = respond(true, cat.X[choice], r2)
                res[a]["reward"].append(r); curve[a][t] += r
                m.update(choice, r, cat.items[choice]["duration_sec"])
            if a.startswith("adaptive"):
                inferred = m.theta[:len(TOPICS)]
                res[a]["rho"].append(spearmanr(inferred, true).correlation)

    out = {}
    for a in algos:
        out[a] = {"mean_reward": np.mean(res[a]["reward"]),
                  "hit@1(top25%)": np.mean(res[a]["hit"]),
                  "nDCG@3": np.mean(res[a]["ndcg"])}
        if res[a]["rho"]:
            out[a]["pref_inference_spearman"] = np.nanmean(res[a]["rho"])
        out[a]["reward_curve"] = (curve[a] / n_users).round(3).tolist()
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, default=500)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    o = run(a.users, a.seed)
    for k, v in o.items():
        print(f"{k:16s}", {m: round(x, 3) for m, x in v.items() if m != "reward_curve"})
    json.dump(o, open("sim_results.json", "w"), indent=1, default=float)
