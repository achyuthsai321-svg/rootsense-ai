"""Project-specific regression tolerances for this fixed simulator."""
import json
from pathlib import Path

data = json.loads(Path("docs/benchmark.json").read_text())
holdout = data["unseen"]
assert holdout["top1_top3_counts"]["boosted"][0] >= 140
assert holdout["detected_false_counts"]["slo"][1] <= 8
assert data["stress_80"]["boosted"][1] >= 65
assert len(data["http_trials"]) == 4 and all(t["verified"] for t in data["http_trials"])
