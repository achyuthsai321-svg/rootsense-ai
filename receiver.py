"""Single-service-graph OTLP/HTTP buffer. One stream per process."""
import json
from collections import deque
from adapters import otlp

batches = deque(maxlen=12)


def decode(body, content_type):
    if content_type=="application/json":
        return json.loads(body)
    if content_type=="application/x-protobuf":
        from google.protobuf.json_format import MessageToDict
        from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
        return MessageToDict(ExportTraceServiceRequest.FromString(body))
    raise ValueError("Expected OTLP JSON or protobuf")


def append(payload):
    resources = payload["resourceSpans"]
    if not isinstance(resources,list) or not resources:
        raise ValueError("Missing resources")
    for r in resources:
        if not any(a.get("key")=="service.name" for a in r["resource"]["attributes"]):
            raise ValueError("Missing service name")
        for scope in r["scopeSpans"]:
            for span in scope["spans"]:
                for k in ("traceId","spanId","startTimeUnixNano","endTimeUnixNano"):
                    if not span.get(k):
                        raise ValueError("Incomplete span")
    batches.append(resources)
    for count in range(len(batches),0,-1):
        try:
            return otlp({"resourceSpans":[r for batch in list(batches)[-count:] for r in batch]})
        except ValueError:
            continue
    return None
