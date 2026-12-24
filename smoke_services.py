"""Exercise configured services using a synthetic incident. Requires services.txt."""
import os
import json
import time
from uuid import uuid4
import httpx
from engine import investigate
from signals import scenario
from integrations import archive, nearest, publish, loki


def check():
    report = dict(investigate(scenario(999,"ledger",demo=True)),id=uuid4().hex,
                  source="smoke",recovery={"verified":True})
    if os.getenv("ROOTSENSE_PG"):
        import psycopg
        archive(report)
        with psycopg.connect(os.environ["ROOTSENSE_PG"]) as db:
            assert db.execute("SELECT body FROM rootsense WHERE id=%s",(report["id"],)).fetchone()[0]["id"]==report["id"]
            db.execute("DELETE FROM rootsense WHERE id=%s",(report["id"],))
        print("PostgreSQL round trip passed")
    from qdrant_client import QdrantClient
    url=os.getenv("ROOTSENSE_QDRANT")
    client=QdrantClient(url=url,trust_env=False) if url else QdrantClient(":memory:")
    nearest(report,client)
    try:
        assert nearest({**report,"recovery":None},client)["service"]=="ledger"
        print("Qdrant retrieval passed")
    finally:
        client.delete("verified_incidents",points_selector=[report["id"]])
        client.close()
    if os.getenv("ROOTSENSE_KAFKA"):
        from kafka import KafkaConsumer
        publish(report)
        consumer = KafkaConsumer("rootsense.incidents",bootstrap_servers=os.environ["ROOTSENSE_KAFKA"],
            auto_offset_reset="earliest",consumer_timeout_ms=12000,group_id=None,enable_auto_commit=False)
        try:
            assert any(json.loads(r.value)["id"]==report["id"] for r in consumer)
        finally:
            consumer.close()
        print("Kafka round trip passed")
    if os.getenv("ROOTSENSE_LOKI"):
        loki(report)
        time.sleep(2)
        r=httpx.get(os.environ["ROOTSENSE_LOKI"]+"/loki/api/v1/query_range",
                    params={"query":'{app="rootsense"} |= "'+report["id"]+'"'},trust_env=False)
        assert r.json()["data"]["result"]
        print("Loki ingestion and query passed")


if __name__=="__main__":
    check()
