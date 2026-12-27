import os
import tempfile
import unittest
from threading import Event
from unittest.mock import patch

from fastapi.testclient import TestClient
import app
import integrations
from lab import GRAPH, Lab
from signals import Sample


class Verification(unittest.TestCase):
    def run_probes(self, values, limit=200):
        with patch.dict(os.environ, ROOTSENSE_LATENCY_MS=str(limit),
                        ROOTSENSE_RECOVERY_ATTEMPTS=str(len(values))):
            lab = Lab()

        def probe(count):
            value = values[len(lab.frames)]
            frame = {node: Sample(ms=abs(value), errors=0) for node in GRAPH}
            if value == -1:
                del frame["orders"]
            elif value == -2:
                frame["payment"].errors = 1
            lab.frames.append(frame)
            return [0 if value == -3 else 200]

        with patch.object(lab, "probe", probe), patch("lab.sleep"):
            return lab.restore("orders")

    def test_transient_spike_resets_streak(self):
        result = self.run_probes([10, 10, 280, 15, 15, 15, 20])
        self.assertTrue(result["verified"])
        self.assertEqual(len(result["codes"]), 6)
        self.assertEqual(result["attempts"][2]["reason"], "slow")

    def test_sustained_slow_and_exact_limit(self):
        self.assertFalse(self.run_probes([200]*8)["verified"])
        self.assertFalse(self.run_probes([250]*8)["verified"])
        self.assertTrue(self.run_probes([250]*3, 300)["verified"])

    def test_faults_reset_streak(self):
        for value in (-1, -2, -3):
            self.assertFalse(self.run_probes([1, 1, value, 1, 1])["verified"])

    def test_invalid_configuration(self):
        for limit in ("nan", "inf", "-1", "0", "3001"):
            with patch.dict(os.environ, ROOTSENSE_LATENCY_MS=limit), self.assertRaises(ValueError):
                Lab()
        for count in ("2", "21", "x"):
            with patch.dict(os.environ, ROOTSENSE_RECOVERY_ATTEMPTS=count), self.assertRaises(ValueError):
                Lab()


class Workers(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, ROOTSENSE_LOKI="test", ROOTSENSE_PG="",
                                     ROOTSENSE_KAFKA="", ROOTSENSE_QDRANT=""))

    def test_retry_and_exhaustion(self):
        with patch("integrations.loki", side_effect=[TimeoutError(), OSError(), None]+[OSError()]*3):
            outputs = integrations.Delivery(None, delay=0)
            self.addCleanup(outputs.close)
            outputs.emit({})
            outputs.emit({})
            outputs.queues["LOKI"].join()
            self.assertEqual(outputs.status()["LOKI"], dict(delivered=1, retries=4,
                             failed=1, dropped=0, queued=0))

    def test_bounded_queue(self):
        entered, release = Event(), Event()

        def stalled(report):
            entered.set()
            release.wait(5)

        with patch("integrations.loki", stalled):
            outputs = integrations.Delivery(None, size=1)
            self.addCleanup(outputs.close)
            self.addCleanup(release.set)
            outputs.emit({})
            self.assertTrue(entered.wait(2))
            outputs.emit({})
            outputs.emit({})
            self.assertEqual(outputs.status()["LOKI"]["dropped"], 1)

    def test_outage_does_not_block_requests_or_other_workers(self):
        entered, release, delivered = Event(), Event(), Event()

        def stalled(report):
            entered.set()
            release.wait(5)
            release.set()

        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, ROOTSENSE_DB=tmp+"/db", ROOTSENSE_PG="test"
        ), patch("integrations.loki", stalled), patch(
            "integrations.archive", lambda report: delivered.set()
        ), TestClient(app.app) as client:
            try:
                client.get("/api/incident").raise_for_status()
                self.assertTrue(entered.wait(2) and delivered.wait(2))
                client.post("/api/demo/disk", headers={"X-RootSense":"local"}).raise_for_status()
                self.assertEqual(client.get("/api/integrations").json()["LOKI"]["queued"], 1)
                self.assertFalse(release.is_set())
            finally:
                release.set()

    def test_late_vector_response_cannot_undo_repair(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, ROOTSENSE_DB=tmp+"/db", ROOTSENSE_LOKI=""
        ), TestClient(app.app) as client:
            headers = {"X-RootSense":"local"}
            report = client.post("/api/lab/orders", headers=headers).json()
            key = report["id"]
            client.post("/api/approve/"+key, headers=headers).raise_for_status()
            app.enrich(report, {"id":"stale"})
            self.assertTrue(client.get("/api/incidents/"+key).json()["recovery"]["verified"])
