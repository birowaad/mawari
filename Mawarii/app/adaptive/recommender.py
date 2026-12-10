"""
HeritageGuide.AI - Adaptive Recommendation Engine (reference implementation)

Method: context-aware linear bandit (LinUCB) with a questionnaire-informed prior.
  - Each content unit i has a feature vector x_i (topic tags, depth, media type).
  - The user's latent preference vector theta_u is estimated online by ridge
    regression on implicit engagement rewards:  theta_hat = A^-1 b
  - Ranking score = estimated utility + exploration bonus + context terms
        s_i = theta_hat.x_i + alpha*sqrt(x_i' A^-1 x_i)
              - beta*time_penalty_i + delta*depth_match_i - gamma*redundancy_i
  - After each viewed item:  A <- A + x x',  b <- b + r x
Baselines included for comparison: Random, Popularity, Rule (old system),
StaticProfile (questionnaire-only content-based filtering).
"""
from __future__ import annotations
import json, math
import numpy as np

# First six match the questionnaire; epigraphy, daily_life and trade can only
# be discovered from behaviour, which lets us test interest discovery.
TOPICS = ["architecture", "history", "artifacts", "nature", "nabataean",
          "culture", "epigraphy", "daily_life", "trade"]
MEDIA = ["text", "audio", "hotspot3d", "ar_overlay", "quiz"]


def _kg():
    try:
        from . import kg
    except ImportError:          # imported as a top-level module (simulation)
        import kg
    return kg


# ---------------------------------------------------------------- catalog --
class Catalog:
    def __init__(self, items: list[dict]):
        self.items = items
        self.ids = [it["id"] for it in items]
        self.X = np.array([self.featurize(it) for it in items])
        self.dim = self.X.shape[1]

    @staticmethod
    def featurize(it: dict) -> np.ndarray:
        t = np.array([it["topics"].get(k, 0.0) for k in TOPICS], float)
        if t.sum() > 0:
            t = t / np.linalg.norm(t)
        m = np.array([1.0 if it["media"] == k else 0.0 for k in MEDIA])
        depth = np.array([(it["depth"] - 1) / 2.0])        # 1..3 -> 0..1
        return np.concatenate([t, 0.5 * m, depth, [1.0]])  # bias term last

    @classmethod
    def load(cls, path: str) -> "Catalog":
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))


# ------------------------------------------------------- implicit reward --
DEFAULT_WEIGHTS = dict(dwell=0.35, interaction=0.25, completion=0.20,
                       quiz=0.15, skip=-0.30, replay=0.05)

def engagement_reward(ev: dict, expected_sec: float,
                      w: dict = DEFAULT_WEIGHTS) -> float:
    """Map implicit signals of one content view to a reward in [0,1].
    ev: dwell_sec, interactions (rotate/zoom/hotspot taps), completed (bool),
        quiz_correct (0..1 or None), skipped (bool), replayed (bool).
    Weights are initial priors; recalibrate them by logistic regression
    against in-app explicit ratings collected in the pilot (see paper Sec. 3.4).
    """
    dwell = min(1.0, ev.get("dwell_sec", 0) / max(expected_sec, 1))
    inter = 1 - math.exp(-ev.get("interactions", 0) / 4.0)  # saturating
    comp = 1.0 if ev.get("completed") else 0.0
    q = ev.get("quiz_correct")
    quiz = q if q is not None else comp          # neutral if no quiz
    raw = (w["dwell"] * dwell + w["interaction"] * inter +
           w["completion"] * comp + w["quiz"] * quiz +
           w["skip"] * (1.0 if ev.get("skipped") else 0.0) +
           w["replay"] * (1.0 if ev.get("replayed") else 0.0))
    pos = sum(v for v in w.values() if v > 0)
    return float(np.clip(raw / pos, 0.0, 1.0))


# ------------------------------------------------------------ adaptive ----
class AdaptiveLinUCB:
    name = "Adaptive (ours)"

    def __init__(self, catalog: Catalog, prior_topics: dict | None = None,
                 experience: int = 1, time_budget_min: float = 30,
                 alpha=0.4, lam=2.0, beta=0.6, delta=0.15, gamma=0.25,
                 eta=0.2, use_context=True, use_kg=True):
        self.c, self.alpha, self.beta = catalog, alpha, beta
        self.delta, self.gamma, self.use_context = delta, gamma, use_context
        d = catalog.dim
        theta0 = np.zeros(d)
        if prior_topics:                                  # questionnaire prior
            for k, v in prior_topics.items():
                if k in TOPICS:
                    theta0[TOPICS.index(k)] = v
            theta0[-1] = 0.3
        self.A = lam * np.eye(d)
        self.b = lam * theta0                             # prior mean = theta0
        self.experience = experience                      # 1..3
        self.remaining = time_budget_min * 60
        self.seen: list[int] = []
        self.rewards: dict[int, float] = {}               # idx -> observed reward
        self.eta, self.use_kg = eta, use_kg

    @property
    def theta(self) -> np.ndarray:
        return np.linalg.solve(self.A, self.b)

    def inferred_interests(self) -> dict:
        th = self.theta[:len(TOPICS)]
        return dict(zip(TOPICS, np.round(th, 3).tolist()))

    def scores(self) -> np.ndarray:
        X, Ainv = self.c.X, np.linalg.inv(self.A)
        util = X @ self.theta
        bonus = self.alpha * np.sqrt(np.einsum("ij,jk,ik->i", X, Ainv, X))
        s = util + bonus
        if self.use_context:
            dur = np.array([it["duration_sec"] for it in self.c.items])
            s -= self.beta * np.clip((dur - self.remaining) / 120, 0, None)
            depth = np.array([it["depth"] for it in self.c.items])
            s += self.delta * (1 - abs(depth - self.experience) / 2)
            if self.seen:
                T = self.c.X[:, :len(TOPICS)]
                red = (T @ T[self.seen].T).max(axis=1)    # similarity to seen
                s -= self.gamma * red
        if self.use_kg and self.rewards:
            s += self.eta * self.kg_bonus()
        s[self.seen] = -np.inf
        return s

    def kg_bonus(self) -> np.ndarray:
        """Knowledge-graph term: items related (shared concepts: civilisation,
        material, route, function...) to content the visitor engaged with."""
        relatedness = _kg().relatedness
        liked = [(j, r) for j, r in self.rewards.items() if r >= 0.5]
        out = np.zeros(len(self.c.items))
        if not liked:
            return out
        mids = [it["model_id"] for it in self.c.items]
        for i, mi in enumerate(mids):
            out[i] = max(r * relatedness(mi, mids[j]) for j, r in liked)
        return out

    def best_link(self, i):
        """Seen item with the strongest KG link to i (for explanations)."""
        relatedness = _kg().relatedness
        mids = [it["model_id"] for it in self.c.items]
        cands = [(r * relatedness(mids[i], mids[j]), j) for j, r in self.rewards.items()
                 if r >= 0.5 and mids[j] != mids[i]]
        return max(cands)[1] if cands and max(cands)[0] > 0 else None

    def recommend(self, k=3) -> list[int]:
        """Greedy diversified top-k (MMR): each pick penalises similar items."""
        s = self.scores().copy()
        T = self.c.X[:, :len(TOPICS)]
        picks = []
        for _ in range(min(k, int(np.isfinite(s).sum()))):
            i = int(np.argmax(s)); picks.append(i)
            s = s - self.gamma * (T @ T[i]); s[i] = -np.inf
        return picks

    def update(self, idx: int, reward: float, used_sec: float):
        x = self.c.X[idx]
        self.A += np.outer(x, x)
        self.b += reward * x
        self.seen.append(idx)
        self.rewards[int(idx)] = float(reward)
        self.remaining -= used_sec


# ------------------------------------------------------------ baselines ---
class RandomRec:
    name = "Random"
    def __init__(self, catalog, rng, **_): self.c, self.rng, self.seen = catalog, rng, []
    def recommend(self, k=3):
        pool = [i for i in range(len(self.c.items)) if i not in self.seen]
        return list(self.rng.choice(pool, size=min(k, len(pool)), replace=False))
    def update(self, idx, reward, used_sec): self.seen.append(idx)

class PopularityRec(RandomRec):
    name = "Popularity"
    def __init__(self, catalog, popularity, **_):
        self.c, self.pop, self.seen = catalog, np.array(popularity, float), []
    def recommend(self, k=3):
        s = self.pop.copy(); s[self.seen] = -np.inf
        return list(np.argsort(-s)[:k])

class RuleRec(RandomRec):
    """Original system: next unvisited item in fixed catalogue order."""
    name = "Rule (original)"
    def __init__(self, catalog, **_): self.c, self.seen = catalog, []
    def recommend(self, k=3):
        s = -np.arange(len(self.c.items), dtype=float)
        s[self.seen] = -np.inf
        return list(np.argsort(-s)[:k])

class StaticProfileRec(RandomRec):
    """Content-based filtering on questionnaire profile only (no learning)."""
    name = "Static profile"
    def __init__(self, catalog, prior_topics, **_):
        self.c, self.seen = catalog, []
        p = np.zeros(len(TOPICS))
        for k, v in (prior_topics or {}).items():
            if k in TOPICS: p[TOPICS.index(k)] = v
        self.p = p
    def recommend(self, k=3):
        s = self.c.X[:, :len(TOPICS)] @ self.p; s[self.seen] = -np.inf
        return list(np.argsort(-s)[:k])
