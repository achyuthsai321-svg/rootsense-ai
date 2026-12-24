"""Metric-only RCAEval baseline. Never pass case identifiers or targets to ranking."""
import argparse
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import re
import httpx
import numpy as np
import pyarrow.parquet as pq

BASE = "https://huggingface.co/datasets/phamquiluan/RCAEval/resolve/main/"


def fetch(root, name):
    if not re.fullmatch(r"[a-z0-9_-]+", name):
        raise ValueError("Unexpected case identifier")
    path = root/(name+".parquet")
    if not path.exists():
        url = BASE + ("cases.parquet" if name == "cases" else name+"/metrics.parquet")
        r = httpx.get(url, follow_redirects=True, timeout=90)
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def rank_metrics(table, start):
    time = np.asarray(table["time"])
    pre = (time >= start-300) & (time < start)
    post = (time >= start) & (time < start+300)
    scores = {}
    for column in table.column_names:
        if "_" not in column:
            continue
        name, metric = column.split("_", 1)
        x = np.asarray(table[column], dtype=float)
        before, after = x[pre & np.isfinite(x)], x[post & np.isfinite(x)]
        if min(before.size, after.size) < 10:
            continue
        center = np.median(before)
        scale = max(1.4826*np.median(abs(before-center)), .01*abs(center), 1e-6)
        score = float(np.quantile(abs(after-center), .9)/scale)
        if name not in scores or scores[name][0] < score:
            scores[name] = (score,metric)
    return sorted(scores, key=lambda name:(-scores[name][0],name))


def evaluate(root):
    root.mkdir(parents=True, exist_ok=True)
    cases = [c for c in pq.read_table(fetch(root,"cases")).to_pylist()
             if c["dataset"] == "RE1-OB" and c["repetition"] == 1]
    if len(cases)!=25:
        raise ValueError("Expected 25 cases")
    def predict(c):
        table = pq.read_table(fetch(root,c["case"]))
        return rank_metrics(table,c["inject_time"])
    with ThreadPoolExecutor(4) as workers:
        predictions = list(workers.map(predict,cases))
    rows = [dict(case=c["case"], target=c["root_cause_service"], top3=p[:3])
            for c,p in zip(cases,predictions)]
    return dict(dataset="RCAEval RE1-OB repetition 1", cases=len(rows),
                top1=sum(r["target"] in r["top3"][:1] for r in rows),
                top3=sum(r["target"] in r["top3"] for r in rows), results=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path, nargs="?", default=Path("data/rcaeval"))
    result = evaluate(parser.parse_args().cache)
    Path("docs/external.json").write_text(json.dumps(result,indent=2))
    print({k:v for k,v in result.items() if k!="results"})
