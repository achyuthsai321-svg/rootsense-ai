"""Send real OTLP protobuf exports with controlled event times to a running app."""
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
import time
import httpx
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.trace import SpanKind,StatusCode

url="http://127.0.0.1:8011"


def demo():
    providers=[]
    for name in ("checkout","ledger"):
        provider=TracerProvider(sampler=ALWAYS_ON,resource=Resource.create({"service.name":name}))
        exporter=OTLPSpanExporter(endpoint=url+"/v1/traces",headers={"X-RootSense":"local"})
        provider.add_span_processor(SimpleSpanProcessor(exporter))
        providers.append(provider)
    a,b=[p.get_tracer("rootsense") for p in providers]
    start=(int(time.time())//10-5)*10**10
    for i in range(4):
        when=start+i*10**10
        with a.start_as_current_span("checkout",kind=SpanKind.SERVER,start_time=when,
                                     end_on_exit=False) as parent:
            child=b.start_span("ledger",kind=SpanKind.SERVER,start_time=when+1000)
            if i>=2:
                parent.set_status(StatusCode.ERROR)
                child.set_status(StatusCode.ERROR)
            child.end(end_time=when+50_000_000)
            parent.end(end_time=when+80_000_000)
    for p in providers:
        p.shutdown()
    report=httpx.get(url+"/api/incident",trust_env=False).json()
    assert report["source"]=="otlp" and ["checkout","ledger"] in report["edges"]
    print(report["source"],report["edges"],report["suspects"][0]["service"])


if __name__=="__main__":
    demo()
