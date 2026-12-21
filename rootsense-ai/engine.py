"""Train on generated incidents. Inference accepts only a validated telemetry window."""
import json
from random import Random

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier, IsolationForest
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from signals import BASE, GRAPH, scenario, upstream

CASES = json.loads((BASE / "cases.json").read_text())
vectorizer = TfidfVectorizer(ngram_range=(1, 2))
index = vectorizer.fit_transform([c[1] for c in CASES])
FEATURES = ["latency", "errors", "pressure", "affected callers", "failed children",
            "incoming failures", "outgoing failures", "local log", "recent change",
            "persistence", "onset lead"]


def retrieve(log):
    scores = (index @ vectorizer.transform([log]).T).toarray().ravel()
    i = int(scores.argmax())
    if scores[i] < .28:
        return None
    key, _, check = CASES[i]
    return dict(id=key, similarity=round(float(scores[i]), 3), check=check)


def alerts(window, detector="slo"):
    """Require two consecutive breaches. Fit adaptive baselines on the first half."""
    frames = window.frames
    cut = len(frames) // 2
    result = {}
    for service in window.graph:
        rows = [frame[service] for frame in frames]
        breaches = [r.errors >= 2 or r.ms >= 200 for r in rows]
        if detector == "mad":
            median = np.median([r.ms for r in rows[:cut]])
            mad = np.median([abs(r.ms-median) for r in rows[:cut]])
            breaches = [r.errors >= 2 or r.ms > max(120, median + 6*mad) for r in rows]
        elif detector == "forest":
            breaches = [a and b for a, b in zip(breaches, forest.predict(
                [[r.ms, r.errors] for r in rows]) == -1)]
        hits = [i for i in range(1, len(rows)) if breaches[i-1] and breaches[i]]
        if hits:
            result[service] = hits
    return result


def features(window, hits):
    if not hits:
        return {}
    graph = window.graph
    first = min(v[0] for v in hits.values())
    result = {}
    for name, times in hits.items():
        rows = [f[name] for f in window.frames]
        peak = max(rows, key=lambda r: r.errors)
        recent = rows[times[0]-1:]
        log = next((r.log for r in reversed(recent) if r.log), "")
        age = rows[times[0]-1].change_age_s
        coverage = len(upstream(graph, name).keys() & hits.keys())-1
        children = len(set(graph[name]) & hits.keys())
        incoming = sum(name in r.failed_calls for f in window.frames for r in f.values())
        outgoing = sum(len(r.failed_calls) for r in rows)
        load = max((r.pressure or 0 for r in recent))
        vector = [max(r.ms for r in rows), peak.errors, load, coverage, children,
                  incoming, outgoing, int(bool(log) and "upstream" not in log.lower()),
                  int(age is not None and age <= 600), len(times), first-times[0]]
        result[name] = (vector, log, age)
    return result


def train():
    x, y = [], []
    rng = Random(104)
    for seed in range(450):
        target = rng.choice(list(GRAPH))
        window = scenario(seed, target, kind=seed % 3)
        for name, (values, _, _) in features(window, alerts(window)).items():
            x.append(values)
            y.append(int(name == target))
    return {
        "linear": make_pipeline(StandardScaler(), LogisticRegression(max_iter=500)).fit(x, y),
        "boosted": GradientBoostingClassifier(n_estimators=55, max_depth=2,
                                              random_state=19).fit(x, y)
    }


rng = Random(16)
forest = IsolationForest(n_estimators=32, random_state=8, contamination=.02).fit(
    [[rng.randint(24, 91), rng.random()*.7] for _ in range(600)])
MODELS = train()


def rank(data, method="boosted"):
    if not data:
        return []
    matrix = [v[0] for v in data.values()]
    if method == "latency":
        scores = [row[0] for row in matrix]
    elif method == "graph":
        scores = [row[3]-row[4] for row in matrix]
    else:
        scores = MODELS[method].predict_proba(matrix)[:, 1]
    return sorted(zip(data, map(float, scores)), key=lambda x: (-x[1], data[x[0]][0][4]-data[x[0]][0][3], x[0]))


def investigate(window):
    hits = alerts(window)
    data = features(window, hits)
    suspects = []
    for name, score in rank(data):
        v, log, age = data[name]
        suspects.append(dict(service=name, score=round(score, 4), log=log, age=age,
                             evidence=dict(zip(FEATURES, v)), first=hits[name][0],
                             pressure_known=any(f[name].pressure is not None for f in window.frames)))
    best = suspects[0] if suspects else None
    case = retrieve(best["log"]) if best else None
    uncertain = bool(best and (best["score"] < .55 or
                     (len(suspects)>1 and best["score"]-suspects[1]["score"] < .15)))
    if len(suspects) > 1 and not any(s["log"] or s["evidence"]["incoming failures"]
                                     or s["pressure_known"] for s in suspects):
        uncertain = True
    action = "Continue monitoring."
    if best:
        action = "Inspect traces and collect more evidence."
        if case and not uncertain:
            action = case["check"]
    return dict(suspects=suspects, uncertain=uncertain, case=case, action=action,
                signals=sum(map(len, hits.values())), graph=window.graph,
                interval=window.interval_s,
                series={k: [f[k].ms for f in window.frames] for k in window.graph},
                edges=sorted({(k, d) for f in window.frames for k, r in f.items()
                              for d in r.failed_calls}))
