import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app
import receiver
import os
import tempfile


def batch(i):
    return {"resourceSpans":[{"resource":{"attributes":[
        {"key":"service.name","value":{"stringValue":"a"}}]},
        "scopeSpans":[{"spans":[dict(kind=2,traceId="a",spanId=str(i),
        startTimeUnixNano=str(i*10**10),endTimeUnixNano=str(i*10**10+300000000))]}]}]}


class Release(unittest.TestCase):
    def setUp(self):
        temp=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ,ROOTSENSE_DB=temp+"/test.db"))
        self.client=self.enterContext(TestClient(app))

    def send(self,body):
        return self.client.post("/v1/traces",json=body,headers={"X-RootSense":"local"})

    def test_stream(self):
        self.assertEqual(self.send(batch(1)).status_code,200)
        self.assertEqual(self.send(batch(2)).status_code,200)
        r=self.client.get("/api/incident").json()
        self.assertEqual(r["source"],"otlp")
        self.assertEqual(r["suspects"][0]["service"],"a")

    def test_invalid(self):
        self.assertEqual(self.send({}).status_code,400)
        self.assertFalse(receiver.batches)

    def test_isolation(self):
        headers = {"X-RootSense":"local"}
        key = self.client.post("/api/lab/orders", headers=headers).json()["id"]
        self.assertEqual(self.send(batch(1)).status_code, 200)
        self.assertEqual(self.send(batch(2)).status_code, 200)
        self.assertEqual(self.client.get("/api/incident").json()["source"], "otlp")
        self.assertTrue(self.client.post("/api/approve/"+key, headers=headers).json()["recovery"]["verified"])

    def test_history(self):
        self.assertEqual(self.client.get("/history").status_code,200)

    def test_localization_submission(self):
        from aiopslab_agent import LocalizationAgent
        r = dict(id="new", source="otlp", suspects=[dict(service="ledger")])
        self.assertIsNone(LocalizationAgent.answer(r,"new"))
        self.assertIn('submit("ledger")', LocalizationAgent.answer(r,"old"))
        self.assertIsNone(LocalizationAgent.answer({**r,"source":"pool"},"old"))
