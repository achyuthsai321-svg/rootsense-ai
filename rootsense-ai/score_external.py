"""Score normalized, labeled windows. Labels never enter the model."""
import json
import sys
from pathlib import Path

from engine import investigate
from signals import Window


def score(manifest):
    results = []
    for item in json.loads(manifest.read_text(encoding="utf8")):
        window = Window.model_validate_json((manifest.parent/item["file"]).read_bytes())
        prediction = investigate(window)
        ordered = [s["service"] for s in prediction["suspects"]]
        target = item["target"]
        if target is not None and target not in window.graph:
            raise ValueError("Label outside graph")
        results.append(dict(file=item["file"], target=target, top3=ordered[:3]))
    faults = [r for r in results if r["target"] is not None]
    controls = [r for r in results if r["target"] is None]
    return dict(faults=len(faults), controls=len(controls),
                top1=sum(r["target"] in r["top3"][:1] for r in faults),
                top3=sum(r["target"] in r["top3"] for r in faults),
                false_alerts=sum(bool(r["top3"]) for r in controls), cases=results)


if __name__ == "__main__":
    print(json.dumps(score(Path(sys.argv[1])), indent=2))
