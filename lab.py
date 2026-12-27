"""Disposable HTTP services on loopback. The only mutable setting is request capacity."""
from contextlib import ExitStack
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from threading import Thread
from time import perf_counter, sleep
import os
from uuid import uuid4
from urllib.request import build_opener, ProxyHandler
from urllib.error import HTTPError

from signals import Sample, Window

GRAPH = {"checkout": ["orders", "payment"], "orders": ["inventory"],
         "payment": [], "inventory": []}


class Lab:
    def __init__(self):
        self.threshold = float(os.getenv("ROOTSENSE_LATENCY_MS", "200"))
        self.budget = int(os.getenv("ROOTSENSE_RECOVERY_ATTEMPTS", "8"))
        if not 0 < self.threshold <= 3000 or not 3 <= self.budget <= 20:
            raise ValueError("Invalid sandbox latency or attempt limit")
        self.stack = ExitStack()
        self.urls = {}
        self.capacity = dict.fromkeys(GRAPH, 1)
        self.frames = []
        self.pending = {}

    def call(self, service, token):
        try:
            with build_opener(ProxyHandler({})).open(self.urls[service]+token, timeout=3) as r:
                return r.status
        except HTTPError as e:
            e.close()
            return e.code
        except OSError:
            return 0

    def handler(self, name):
        lab = self

        class Service(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                start = perf_counter()
                token = self.path[1:]
                frame = lab.pending.get(token)
                if frame is None:
                    self.send_error(404)
                    return
                failed = [d for d in GRAPH[name] if lab.call(d, token) != 200]
                local = lab.capacity[name] == 0
                status = 503 if local else 502 if failed else 200
                frame[name] = Sample(
                    ms=round((perf_counter()-start)*1000, 2),
                    errors=100 if status != 200 else 0, pressure=100 if local else 25,
                    failed_calls=failed, change_age_s=0 if local else None,
                    log="capacity unavailable" if local else "upstream timeout" if failed else "")
                self.send_response(status)
                self.end_headers()

        return Service

    def __enter__(self):
        try:
            for name in GRAPH:
                server = self.stack.enter_context(ThreadingHTTPServer(
                    ("127.0.0.1", 0), self.handler(name)))
                self.urls[name] = f"http://127.0.0.1:{server.server_port}/"
                Thread(target=server.serve_forever, args=(.02,), daemon=True).start()
                self.stack.callback(server.shutdown)
            return self
        except Exception:
            self.stack.close()
            raise

    def probe(self, count):
        codes = []
        for _ in range(count):
            token = uuid4().hex
            self.pending[token] = {}
            codes.append(self.call("checkout", token))
            self.frames.append(self.pending.pop(token).copy())
        return codes

    def inject(self, target):
        self.probe(3)
        self.capacity[target] = 0
        self.probe(4)
        return Window(graph=GRAPH, frames=self.frames, interval_s=1)

    def restore(self, candidate):
        self.capacity[candidate] = 1
        attempts = []
        streak = 0
        for number in range(self.budget):
            code = self.probe(1)[0]
            frame = self.frames[-1]
            peak = max((row.ms for row in frame.values()), default=0)
            reason = "ok"
            if not code:
                reason = "transport"
            elif frame.keys() != GRAPH.keys():
                reason = "incomplete"
            elif code != 200 or any(r.errors or r.failed_calls for r in frame.values()):
                reason = "failure"
            elif peak >= self.threshold:
                reason = "slow"
            attempts.append(dict(code=code, peak_ms=peak, reason=reason))
            streak = streak + 1 if reason == "ok" else 0
            if streak == 3:
                break
            if not streak and number + 1 < self.budget:
                sleep(min(.025 * 2**min(number, 3), .2))
        return dict(verified=streak == 3, codes=[a["code"] for a in attempts],
                    candidate=candidate, threshold_ms=self.threshold, attempts=attempts,
                    peak_ms=max(a["peak_ms"] for a in attempts))

    def __exit__(self, *args):
        self.stack.close()
