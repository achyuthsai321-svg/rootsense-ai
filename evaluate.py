"""Report misses in the denominator. Keep generator labels outside inference."""
import json
import statistics
from time import perf_counter

from engine import MODELS, alerts, features, investigate, rank, FEATURES
from lab import Lab, GRAPH as LAB
from signals import BASE, GRAPH, scenario

HOLDOUT = {"edge": ["web", "search"], "web": ["auth", "cart", "store"],
           "cart": ["store", "queue"], "search": ["store"], "auth": ["cache"],
           "queue": [], "store": ["cache"], "cache": []}


def evaluate():
    result = {}
    for topology, graph in [("same", GRAPH), ("unseen", HOLDOUT)]:
        methods = ["latency", "graph", *MODELS]
        scores = {m: [0, 0] for m in methods}
        detectors = {m: [0, 0] for m in ["slo", "mad", "forest"]}
        delays, runtime, errors = [], [], []
        issued = wrong = 0
        first_correct = []
        for i in range(240):
            # Cycle nodes independently of the fast-error and burst schedules.
            target = list(graph)[(i*3+i//8) % len(graph)] if i < 160 else None
            w = scenario(10001+i, target, graph, i % 3)
            for method in detectors:
                found = alerts(w, method)
                detectors[method][int(target is None)] += int(bool(found))
            if not target:
                continue
            hits = alerts(w)
            if hits:
                delays.append((min(h[0] for h in hits.values())-6)*w.interval_s)
            data = features(w, hits)
            for method in methods:
                ordered = [name for name, _ in rank(data, method)]
                scores[method][0] += target in ordered[:1]
                scores[method][1] += target in ordered[:3]
            for tick in range(7, len(w.frames)):
                prefix = w.model_copy(update={"frames": w.frames[:tick+1]})
                order = rank(features(prefix, alerts(prefix)))
                if order and order[0][0] == target:
                    first_correct.append((tick-6)*w.interval_s)
                    break
            start = perf_counter()
            report = investigate(w)
            runtime.append(1000*(perf_counter()-start))
            guess = report["suspects"][0]["service"] if report["suspects"] else None
            if guess != target:
                errors.append(dict(seed=i+10001, target=target, guess=guess))
            if report["case"] and not report["uncertain"]:
                issued += 1
                wrong += guess != target or report["case"]["id"] != f"KB-0{i%3+1}"
        result[topology] = dict(
            faults=160, controls=80, top1_top3_counts=scores, detected_false_counts=detectors,
            mean_detect_seconds=round(statistics.mean(delays), 2),
            first_correct_count=len(first_correct),
            mean_first_correct_seconds=round(statistics.mean(first_correct), 2),
            mean_analysis_ms=round(statistics.mean(runtime), 3),
            recommendations=issued, mismatched=wrong, failures=errors)
    hard = {m: [0, 0] for m in methods}
    for i in range(80):
        target = list(HOLDOUT)[i%8]
        w = scenario(20000+i, target, HOLDOUT, i%3)
        other = list(HOLDOUT)[(i+3)%8]
        for tick, frame in enumerate(w.frames):
            for name, row in frame.items():
                row.failed_calls, row.log, row.pressure = [], "", None
                if name == other and tick >= 5:
                    row.errors, row.ms, row.change_age_s = 10, 550, 120
        data = features(w, alerts(w))
        for method in methods:
            ordered = [name for name, _ in rank(data, method)]
            hard[method][0] += target in ordered[:1]
            hard[method][1] += target in ordered[:3]
    result["stress_80"] = hard
    result["feature_importance"] = dict(zip(FEATURES, MODELS["boosted"].feature_importances_))
    result["http_trials"] = []
    for target in LAB:
        with Lab() as lab:
            report = investigate(lab.inject(target))
            candidate = report["suspects"][0]["service"]
            result["http_trials"].append(dict(target=target, **lab.restore(candidate)))
    return result


if __name__ == "__main__":
    result = evaluate()
    (BASE/"docs/benchmark.json").write_text(json.dumps(result, indent=2))
    print(json.dumps({k:{x:y for x,y in result[k].items() if x != "failures"}
                      for k in ("same","unseen")}, indent=2), result["http_trials"])
