"""Convert ResiliX probe snapshots or OTLP/HTTP JSON span batches to RootSense windows."""
import json
import sys
from collections import defaultdict

from signals import Sample, Window

RESILIX = {"checkout":["orders"], "orders":["inventory","payment"],
           "inventory":["stock"], "stock":[], "payment":[]}


def resilix(snapshot):
    frame = {r["service"]: Sample(ms=r["ms"], errors=100 if r["code"] >= 500 else 0)
             for r in snapshot["rows"]}
    # Single-snapshot compatibility only. This cannot measure detection delay.
    return Window(graph=RESILIX, frames=[frame, frame])


def otlp(payload, interval=10):
    """Complete server-span traces with direct parent or one intermediary client span."""
    spans = {}
    for resource in payload["resourceSpans"]:
        name = next(a["value"]["stringValue"] for a in resource["resource"]["attributes"]
                    if a["key"] == "service.name")
        for scope in resource["scopeSpans"]:
            for s in scope["spans"]:
                spans[s["traceId"], s["spanId"]] = name, s
    graph = {}
    buckets = defaultdict(lambda: defaultdict(list))
    for (trace, _), (name, span) in spans.items():
        if span.get("kind") not in (2, "SPAN_KIND_SERVER"):
            continue
        graph.setdefault(name, set())
        t = int(span["startTimeUnixNano"])
        bucket = t // (interval * 10**9)
        err = span.get("status", {}).get("code") in (2, "STATUS_CODE_ERROR")
        buckets[bucket][name].append(((int(span["endTimeUnixNano"])-t)/1e6, err))
    failures = defaultdict(lambda: defaultdict(set))
    for (trace, _), (name, span) in spans.items():
        if span.get("kind") not in (2, "SPAN_KIND_SERVER"):
            continue
        caller, parent = spans.get((trace, span.get("parentSpanId")), (None, {}))
        if parent.get("kind") in (3, "SPAN_KIND_CLIENT"):
            caller, parent = spans.get((trace, parent.get("parentSpanId")), (None, {}))
        if caller in graph and caller != name:
            graph[caller].add(name)
            if span.get("status", {}).get("code") in (2, "STATUS_CODE_ERROR"):
                failures[int(span["startTimeUnixNano"])//(interval*10**9)][caller].add(name)
    frames = []
    for b in sorted(buckets):
        if frames and b != previous+1:
            raise ValueError("Gap in trace buckets")
        previous = b
        frames.append({n: Sample(ms=max(x[0] for x in rows),
                                 errors=100*sum(x[1] for x in rows)/len(rows),
                                 failed_calls=sorted(failures[b][n]))
                       for n, rows in buckets[b].items()})
    return Window(graph={k: sorted(v) for k,v in graph.items()}, frames=frames, interval_s=interval)


if __name__ == "__main__":
    print(otlp(json.load(open(sys.argv[1]))).model_dump_json(indent=2))
