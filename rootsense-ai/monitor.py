"""Poll user-configured local HTTP endpoints and publish changes in alert state."""
import json
import sys
import time
from collections import deque
from urllib.parse import urlsplit

import httpx

from signals import Sample, Window
from engine import alerts


def probe(client, url):
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1":
        raise ValueError("Only loopback HTTP probes are supported")
    start = time.perf_counter()
    try:
        with client.stream("GET", url) as response:
            failed = response.status_code >= 400
    except httpx.HTTPError:
        failed = True
    return Sample(ms=round((time.perf_counter()-start)*1000, 2), errors=100 if failed else 0)


def monitor(config):
    frames = deque(maxlen=12)
    previous = None
    with httpx.Client(timeout=2, trust_env=False) as client:
        while True:
            start = time.monotonic()
            frames.append({s: probe(client, url) for s, url in config["urls"].items()})
            if len(frames) >= 2:
                w = Window(graph=config["graph"], frames=list(frames))
                fingerprint = sorted(alerts(w))
                if previous != fingerprint:
                    try:
                        r = client.post("http://127.0.0.1:8011/api/analyze",
                                        headers={"X-RootSense":"local"}, json=w.model_dump())
                        r.raise_for_status()
                        print(r.json()["id"], fingerprint, flush=True)
                        previous = fingerprint
                    except httpx.HTTPError as e:
                        print(e, flush=True)
            time.sleep(max(0, 10-(time.monotonic()-start)))


if __name__ == "__main__":
    monitor(json.load(open(sys.argv[1])))
