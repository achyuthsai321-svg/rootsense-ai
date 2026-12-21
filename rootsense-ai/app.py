"""Single-user local console. Run with one worker."""
import json
import os
import sqlite3
import integrations
import receiver
from fastapi import Response
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from assistant import investigate_with_agents, precedent
from engine import investigate
from lab import Lab, GRAPH as LAB
from signals import BASE, Window, scenario

DEMOS = {"pool": ("ledger", 0), "worker": ("payment", 1), "disk": ("stock", 2),
         "healthy": (None, 0)}
lock = RLock()
active = None
sandbox = None


def db():
    conn = sqlite3.connect(os.getenv("ROOTSENSE_DB", str(BASE/"incidents.db")))
    conn.execute("CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, body TEXT)")
    return conn


def save(report):
    global active
    with db() as conn:
        conn.execute("INSERT OR REPLACE INTO reports VALUES (?,?)",
                     (report["id"], json.dumps(report)))
        conn.execute("DELETE FROM reports WHERE rowid NOT IN "
                     "(SELECT rowid FROM reports ORDER BY rowid DESC LIMIT 100)")
    integrations.emit(report)
    active = report
    return report


def close_lab():
    global sandbox
    if sandbox:
        sandbox.stack.close()
        sandbox = None


@asynccontextmanager
async def lifespan(app):
    global active
    active = None
    receiver.batches.clear()
    yield
    close_lab()


app = FastAPI(title="RootSense AI", version="0.3.0", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost","127.0.0.1","testserver","rootsense"])


@app.middleware("http")
async def local_write(request: Request, call_next):
    if request.method == "POST" and request.headers.get("X-RootSense") != "local":
        return PlainTextResponse("Send X-RootSense header", status_code=403)
    return await call_next(request)


def create(window, source):
    report = investigate(window)
    report.update(id=uuid4().hex, time=datetime.now(timezone.utc).isoformat(),
                  source=source, recovery=None)
    report["related"] = precedent(report, history())
    if os.getenv("ROOTSENSE_QDRANT"):
        try:
            report["related"] = integrations.vector_lookup(report) or report["related"]
        except Exception:
            report["vector_lookup"] = "unavailable"
    return report


def replay(key):
    name, kind = DEMOS[key]
    return create(scenario(999, name, kind=kind, demo=True), key)


@app.get("/")
def home():
    return FileResponse(BASE/"web/index.html")


@app.get("/api/incident")
def current():
    with lock:
        return active or save(replay("pool"))


@app.post("/api/demo/{key}")
def demo(key: str):
    with lock:
        if key not in DEMOS:
            raise HTTPException(404)
        close_lab()
        return save(replay(key))


@app.post("/api/analyze")
def analyze(window: Window):
    with lock:
        if sandbox:
            raise HTTPException(409, "Finish or close the sandbox first")
        return save(create(window, "external"))


@app.post("/api/lab/{name}")
def start(name: str):
    global sandbox
    if name not in LAB:
        raise HTTPException(404)
    with lock:
        close_lab()
        sandbox = Lab().__enter__()
        try:
            return save(create(sandbox.inject(name), "sandbox"))
        except Exception:
            close_lab()
            raise


@app.post("/api/approve/{incident_id}")
def approve(incident_id: str):
    with lock:
        if not sandbox or active["id"] != incident_id or not active["suspects"]:
            raise HTTPException(409, "Stale or unavailable sandbox")
        try:
            outcome = sandbox.restore(active["suspects"][0]["service"])
            outcome["approved_at"] = datetime.now(timezone.utc).isoformat()
            return save({**active, "recovery": outcome})
        finally:
            close_lab()


@app.post("/api/review/{incident_id}")
def summarize(incident_id: str):
    snapshot = current()
    if snapshot["id"] != incident_id:
        raise HTTPException(409)
    try:
        if os.getenv("ROOTSENSE_HF"):
            from agent_graph import run
            note = run(snapshot)
        else:
            note = investigate_with_agents(snapshot)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, ImportError, OSError):
        raise HTTPException(502, "Local model unavailable or returned invalid output")
    if not note:
        raise HTTPException(409, "Configure ROOTSENSE_MODEL and select an incident")
    return note


@app.get("/api/history")
def history():
    with db() as conn:
        return [json.loads(r[0]) for r in conn.execute(
            "SELECT body FROM reports ORDER BY rowid DESC LIMIT 20")]


@app.get("/metrics", response_class=PlainTextResponse)
def metrics():
    report = current()
    return (f"rootsense_alert_windows {report['signals']}\n"
            f"rootsense_suspects {len(report['suspects'])}\n")


@app.post("/v1/traces")
async def traces(request: Request):
    body = await request.body()
    if len(body)>2_000_000:
        raise HTTPException(413)
    media = request.headers.get("content-type","").split(";")[0]
    with lock:
        if sandbox:
            raise HTTPException(409,"Sandbox active")
        try:
            window = receiver.append(receiver.decode(body,media))
        except Exception:
            raise HTTPException(400,"Invalid or unsupported OTLP batch")
        if window:
            save(create(window,"otlp"))
    return Response(content=b"{}" if media=="application/json" else b"",media_type=media)


@app.get("/history")
def history_ui():
    return FileResponse(BASE/"web/history.html")


@app.get("/history.js")
def history_script():
    if not (BASE/"web/history.js").exists():
        raise HTTPException(404,"Build the console with npm first")
    return FileResponse(BASE/"web/history.js",media_type="text/javascript")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8011)
