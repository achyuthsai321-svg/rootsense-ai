"""Freeze real outputs of the replay engine for an offline, read-only viewer."""
import json
import os
import tempfile
from pathlib import Path
from app import DEMOS, replay, BASE


def build():
    with tempfile.TemporaryDirectory() as folder:
        os.environ["ROOTSENSE_DB"] = str(Path(folder)/"empty.db")
        data = {key: replay(key) for key in DEMOS}
    html = (BASE/"web/index.html").read_text(encoding="utf8")
    payload = json.dumps(data).replace("<", r"\u003c")
    (BASE/"docs/demo.html").write_text(html.replace("const records = null;",
        "const records = "+payload+";"), encoding="utf8")
    (BASE/"examples/report.json").write_text(json.dumps(data["pool"], indent=2))


if __name__ == "__main__":
    build()
