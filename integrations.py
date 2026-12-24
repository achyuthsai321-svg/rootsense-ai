"""Opt-in storage, similarity search and event outputs."""
import os
import json
import time
import logging
import httpx

log = logging.getLogger("uvicorn.error")


def archive(report):
    import psycopg
    with psycopg.connect(os.environ["ROOTSENSE_PG"],connect_timeout=5) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS rootsense (id text PRIMARY KEY, body jsonb)")
        conn.execute("INSERT INTO rootsense VALUES (%s,%s::jsonb) ON CONFLICT (id) "
                     "DO UPDATE SET body=excluded.body", (report["id"],json.dumps(report)))


def nearest(report, client):
    from qdrant_client import models
    from sklearn.feature_extraction.text import HashingVectorizer
    if not report["suspects"]:
        return None
    name = "verified_incidents"
    if not client.collection_exists(name):
        client.create_collection(name, vectors_config=models.VectorParams(
            size=512,distance=models.Distance.COSINE))
    top = report["suspects"][0]
    if not top["log"]:
        return None
    vec = HashingVectorizer(n_features=512,analyzer="char_wb",ngram_range=(3,5))
    vector = vec.transform([top["log"]]).toarray()[0].tolist()
    if (report.get("recovery") or {}).get("verified"):
        client.upsert(name, points=[models.PointStruct(id=report["id"],vector=vector,
            payload={"service":top["service"],"report":report["id"]})],wait=True)
        return None
    hits = client.query_points(name, query=vector, limit=1, score_threshold=.6).points
    if hits:
        return dict(id=hits[0].payload["report"],service=hits[0].payload["service"],
                    similarity=round(hits[0].score,3))


def vector_lookup(report):
    from qdrant_client import QdrantClient
    client = QdrantClient(url=os.environ["ROOTSENSE_QDRANT"],timeout=4,trust_env=False)
    try:
        return nearest(report,client)
    finally:
        client.close()


def event(report):
    return dict(id=report["id"],source=report["source"],signals=report["signals"],
                suspect=report["suspects"][0]["service"] if report["suspects"] else None,
                verified=(report.get("recovery") or {}).get("verified"))


def publish(report):
    from kafka import KafkaProducer
    producer = KafkaProducer(bootstrap_servers=os.environ["ROOTSENSE_KAFKA"],
                             max_block_ms=5000,request_timeout_ms=5000)
    try:
        producer.send("rootsense.incidents",key=report["id"].encode(),
                      value=json.dumps(event(report)).encode()).get(timeout=10)
    finally:
        producer.close(timeout=3)


def loki(report):
    payload = {"streams":[{"stream":{"app":"rootsense"},
                "values":[[str(time.time_ns()),json.dumps(event(report))]]}]}
    httpx.post(os.environ["ROOTSENSE_LOKI"]+"/loki/api/v1/push",
               json=payload,timeout=4,trust_env=False).raise_for_status()


def emit(report):
    for key, fn in [("PG",archive),("KAFKA",publish),("LOKI",loki),("QDRANT",vector_lookup)]:
        if os.getenv("ROOTSENSE_"+key) and (key!="QDRANT" or report["recovery"]):
            try:
                fn(report)
            except Exception as exc:
                log.warning("Optional %s output failed (%s)",key,type(exc).__name__)
