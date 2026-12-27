import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import ValidationError

from adapters import otlp, resilix
from app import app
from assistant import review
from engine import alerts, investigate, retrieve
from lab import Lab
from signals import scenario, Window, upstream

HEADER = {"X-RootSense":"local"}


class Investigation(unittest.TestCase):
    def test_healthy(self):
        self.assertFalse(investigate(scenario(999, demo=True))["suspects"])

    def test_checkout(self):
        report = investigate(scenario(999, "ledger", demo=True))
        self.assertEqual(report["suspects"][0]["service"], "ledger")
        self.assertEqual(report["case"]["id"], "KB-01")
        self.assertGreater(report["signals"], len(report["suspects"]))

    def test_cycles(self):
        self.assertEqual(upstream({"a":["b"], "b":["a"]}, "a"), {"a":0, "b":1})

    def test_invalid(self):
        data = scenario(1).model_dump()
        data["frames"][0]["gateway"]["errors"] = -1
        with self.assertRaises(ValidationError):
            Window(**data)

    def test_persistence(self):
        w = scenario(999, demo=True)
        w.frames[-1]["checkout"].ms = 800
        self.assertFalse(alerts(w))

    def test_unknown(self):
        self.assertIsNone(retrieve("unknown xyz"))

    def test_rollback_wrong_service(self):
        with Lab() as lab:
            lab.inject("payment")
            self.assertFalse(lab.restore("orders")["verified"])

    def test_otlp(self):
        resources = []
        for n in ("api","db"):
            spans = [dict(spanId=n, traceId=str(k), parentSpanId="api" if n=="db" else "",
                          startTimeUnixNano=str(k*10**10), endTimeUnixNano=str(k*10**10+10**6),
                          kind=2, status={"code":2}) for k in (1,2)]
            resources.append(dict(resource={"attributes":[{"key":"service.name","value":{"stringValue":n}}]},
                                  scopeSpans=[{"spans":spans}]))
        window = otlp({"resourceSpans":resources})
        self.assertEqual(window.frames[0]["api"].failed_calls, ["db"])
        self.assertEqual(window.frames[1]["db"].ms, 1)

    def test_resilix(self):
        from adapters import RESILIX
        rows = [dict(service=n, code=200 if n=="payment" else 502, ms=3) for n in RESILIX]
        result = investigate(resilix({"rows":rows}))
        self.assertEqual(result["suspects"][0]["service"],"stock")
        self.assertTrue(result["uncertain"])

    @patch.dict(os.environ, ROOTSENSE_MODEL="test")
    @patch("assistant.httpx.Client")
    def test_model_contract(self, client):
        response = client.return_value.__enter__.return_value.post.return_value
        response.json.return_value = {"response":'{"classification":"unclear","tool":"trace"}'}
        report = investigate(scenario(999, "ledger", demo=True))
        self.assertEqual(review(report)["evidence"], [e for e in report["edges"] if "ledger" in e])
        response.json.return_value = {"response":'{"classification":"unclear","tool":"execute"}'}
        with self.assertRaises(KeyError):
            review(report)


    @patch.dict(os.environ, ROOTSENSE_MODEL="test")
    @patch("assistant.httpx.Client")
    def test_audit(self, client):
        from assistant import investigate_with_agents
        response = client.return_value.__enter__.return_value.post.return_value
        response.json.side_effect = [
            {"response":'{"classification":"local symptom","tool":"metrics"}'},
            {"response":'{"decision":"inconclusive","citation":"E1"}'}]
        report = investigate(scenario(999, "ledger", demo=True))
        result = investigate_with_agents(report)
        self.assertEqual(result["auditor"]["fact"], report["suspects"][0]["evidence"])


class API(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, ROOTSENSE_DB=str(Path(temp)/"test.db")))
        self.client = self.enterContext(TestClient(app))

    def post(self, path, **kwargs):
        return self.client.post("/api/"+path, headers=HEADER, **kwargs)

    def test_approval(self):
        r = self.post("lab/inventory").json()
        self.assertEqual(self.post("approve/old").status_code, 409)
        self.assertEqual(self.post("analyze", json=scenario(1).model_dump()).status_code, 200)
        url = "approve/"+r["id"]
        self.assertTrue(self.post(url).json()["recovery"]["verified"])
        self.assertEqual(self.post(url).status_code, 409)
        self.assertEqual(self.post("lab/orders").json()["related"]["id"],r["id"])

    def test_read_only(self):
        r = self.post("analyze", json=scenario(999, "stock").model_dump()).json()
        self.assertEqual(self.post("approve/"+r["id"]).status_code, 409)
        self.assertEqual(self.client.post("/api/lab/orders").status_code, 403)
        self.assertIn("rootsense_suspects", self.client.get("/metrics").text)

    def test_home(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.post("demo/invalid").status_code,404)
        self.assertEqual(self.post("demo/healthy").json()["suspects"],[])
