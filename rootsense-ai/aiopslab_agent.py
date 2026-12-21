"""Optional AIOpsLab localization bridge for externally supplied OTLP telemetry."""
import asyncio
import json
import httpx


class LocalizationAgent:
    def __init__(self, timeout=90):
        self.timeout = timeout
        self.previous = None

    async def arm(self):
        async with httpx.AsyncClient(trust_env=False) as client:
            r = await client.get("http://127.0.0.1:8011/api/incident")
            r.raise_for_status()
            self.previous = r.json()["id"]

    @staticmethod
    def answer(report, previous):
        if report["id"] == previous or report["source"] != "otlp" or not report["suspects"]:
            return None
        service = report["suspects"][0]["service"]
        return "`"*3+"\nsubmit("+json.dumps(service)+")\n"+"`"*3

    async def get_action(self, state: str) -> str:
        if self.previous is None:
            raise RuntimeError("Call arm before starting the localization trial")
        async with asyncio.timeout(self.timeout), httpx.AsyncClient(trust_env=False) as client:
            while True:
                r = await client.get("http://127.0.0.1:8011/api/incident")
                r.raise_for_status()
                answer = self.answer(r.json(),self.previous)
                if answer:
                    return answer
                await asyncio.sleep(1)
