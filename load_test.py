"""Run only against a disposable instance. Writes reports and approves lab repairs."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from statistics import median
from threading import Barrier

import httpx

from signals import scenario


def run(url):
    with httpx.Client(base_url=url, headers={"X-RootSense": "local"},
                      trust_env=False, timeout=30) as client:
        assert client.get("/health/ready").raise_for_status().json()["ready"]
        assert "RootSense" in client.get("/").raise_for_status().text

        def start(name):
            report = client.post("/api/lab/"+name).raise_for_status().json()
            assert report["suspects"][0]["service"] == name
            return report["id"]

        def check(key):
            return client.get("/api/incidents/"+key).raise_for_status().json()

        barrier = Barrier(12, timeout=30)

        def approve(key):
            barrier.wait()
            response = client.post("/api/approve/"+key)
            if response.status_code == 409:
                return 409
            report = response.raise_for_status().json()
            assert report["id"] == key and report["recovery"]["verified"], report["recovery"]
            return 200

        def batch(worker):
            results = []
            barrier.wait()
            for offset in range(6):
                index = worker*6+offset
                target = ["ledger", "payment", "stock"][index%3]
                window = scenario(999, target, kind=index%3, demo=True)
                body = window.model_dump()
                start_time = perf_counter()
                report = client.post("/api/analyze", json=body).raise_for_status().json()
                elapsed = (perf_counter()-start_time)*1000
                assert report["suspects"][0]["service"] == target
                results.append((report["id"], elapsed, target))
            return results

        with ThreadPoolExecutor(12) as pool:
            keys = list(pool.map(start, ["orders", "inventory"]))
            t0 = perf_counter()
            approvals = [pool.submit(approve, key) for key in keys*2]
            rows = [row for chunk in pool.map(batch, range(8)) for row in chunk]
            codes = [f.result() for f in approvals]
            seconds = perf_counter()-t0
            assert sorted(codes) == [200, 200, 409, 409]
            assert len(set(keys+[r[0] for r in rows])) == 50
            for saved, (key, _, target) in zip(pool.map(check, [r[0] for r in rows]), rows):
                assert saved["id"] == key and saved["suspects"][0]["service"] == target
                assert saved["recovery"] is None
            repairs = [check(key)["recovery"] for key in keys]
            assert all(r["verified"] for r in repairs)
            times = sorted(r[1] for r in rows)
            return dict(workers=8, reports=len(rows), verified=len(repairs),
                        duplicate_conflicts=codes.count(409), elapsed_s=round(seconds, 3),
                        analyze_p50_ms=round(median(times), 2), analyze_p95_ms=round(times[45], 2),
                        probe_peaks_ms=[r["peak_ms"] for r in repairs])


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1] if len(sys.argv)>1 else "http://127.0.0.1:8011")))
