"""Disposable HTTP services on loopback. The only mutable setting is request capacity."""
from contextlib import ExitStack
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from threading import Thread
from time import perf_counter
from urllib.request import build_opener, ProxyHandler
from urllib.error import HTTPError

from signals import Sample, Window

GRAPH = {"checkout": ["orders", "payment"], "orders": ["inventory"],
         "payment": [], "inventory": []}


class Lab:
    def __init__(self):
        self.stack = ExitStack()
        self.urls = {}
        self.capacity = dict.fromkeys(GRAPH, 1)
        self.frames = []

    def call(self, service):
        try:
            with build_opener(ProxyHandler({})).open(self.urls[service], timeout=3) as r:
                return r.status
        except HTTPError as e:
            e.close()
            return e.code

    def handler(self, name):
        lab = self

        class Service(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                start = perf_counter()
                failed = [d for d in GRAPH[name] if lab.call(d) != 200]
                local = lab.capacity[name] == 0
                status = 503 if local else 502 if failed else 200
                lab.current[name] = Sample(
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
            self.current = {}
            codes.append(self.call("checkout"))
            self.frames.append(self.current)
        return codes

    def inject(self, target):
        self.probe(3)
        self.capacity[target] = 0
        self.probe(4)
        return Window(graph=GRAPH, frames=self.frames, interval_s=1)

    def restore(self, candidate):
        self.capacity[candidate] = 1
        codes = self.probe(3)
        ok = all(code == 200 for code in codes) and all(
            r.errors == 0 and r.ms < 200 for f in self.frames[-3:] for r in f.values())
        return dict(verified=ok, codes=codes, candidate=candidate,
                    peak_ms=max(r.ms for f in self.frames[-3:] for r in f.values()))

    def __exit__(self, *args):
        self.stack.close()
