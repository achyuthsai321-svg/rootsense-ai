"""Single-user local console. Run with one worker."""
import json
import os
import sqlite3
from contextlib import closing
from threading import BoundedSemaphore
from time import monotonic
from starlette.concurrency import run_in_threadpool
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
labs = {}
slots = BoundedSemaphore(4)
delivery = None


def db():
    conn = sqlite3.connect(os.getenv("ROOTSENSE_DB", str(BASE/"incidents.db")))
    conn.execute("CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, body TEXT)")
    return conn


def enrich(report, hit):
    global active
    with lock, closing(db()) as conn, conn:
        updated = dict(report, related=hit)
        changed = conn.execute("UPDATE reports SET body=? WHERE id=? AND body=?",
                               (json.dumps(updated), report["id"], json.dumps(report)))
        if changed.rowcount and active is report:
            active = updated


def save(report):
    with lock:
        return commit(report)


def commit(report):
    global active
    with closing(db()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO reports VALUES (?,?)",
                     (report["id"], json.dumps(report)))
        conn.execute("DELETE FROM reports WHERE rowid NOT IN "
                     "(SELECT rowid FROM reports ORDER BY rowid DESC LIMIT 100)")
    delivery.emit(report)
    active = report
    return report


def discard(expired_only=False):
    with lock:
        removed = [labs.pop(key) for key, (_, _, until) in list(labs.items())
                   if not expired_only or until <= monotonic()]
    for lab, _, _ in removed:
        lab.stack.close()
        slots.release()


@asynccontextmanager
async def lifespan(app):
    global active, delivery
    active = None
    receiver.batches.clear()
    delivery = integrations.Delivery(enrich)
    try:
        yield
    finally:
        discard()
        delivery.close()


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


@app.get("/health/ready")
def ready():
    with closing(db()) as conn:
        conn.execute("SELECT id FROM reports LIMIT 1")
    return {"ready": True}


@app.get("/api/integrations")
def outputs():
    return delivery.status()


@app.get("/api/incidents/{incident_id}")
def lookup(incident_id: str):
    with closing(db()) as conn:
        row = conn.execute("SELECT body FROM reports WHERE id=?", (incident_id,)).fetchone()
    if not row:
        raise HTTPException(404)
    return json.loads(row[0])


@app.post("/api/demo/{key}")
def demo(key: str):
    if key not in DEMOS:
        raise HTTPException(404)
    discard()
    return save(replay(key))


@app.post("/api/analyze")
def analyze(window: Window):
    return save(create(window, "external"))


@app.post("/api/lab/{name}")
def start(name: str):
    if name not in LAB:
        raise HTTPException(404)
    discard(expired_only=True)
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Four sandboxes already running")
    try:
        lab = Lab().__enter__()
        try:
            report = create(lab.inject(name), "sandbox")
            with lock:
                save(report)
                labs[report["id"]] = (lab, report, monotonic()+600)
            return report
        except Exception:
            lab.stack.close()
            raise
    except Exception:
        slots.release()
        raise


@app.post("/api/approve/{incident_id}")
def approve(incident_id: str):
    with lock:
        entry = labs.pop(incident_id, None)
    if not entry:
        raise HTTPException(409, "Stale or unavailable sandbox")
    lab, report, until = entry
    try:
        if until <= monotonic() or not report["suspects"]:
            raise HTTPException(409, "Expired or unavailable sandbox")
        approved = datetime.now(timezone.utc).isoformat()
        outcome = lab.restore(report["suspects"][0]["service"])
        outcome["approved_at"] = approved
        return save({**report, "recovery": outcome})
    finally:
        lab.stack.close()
        slots.release()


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
    with closing(db()) as conn, conn:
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
    await run_in_threadpool(ingest, body, media)
    return Response(content=b"{}" if media=="application/json" else b"",media_type=media)


def ingest(body, media):
    with lock:
        try:
            window = receiver.append(receiver.decode(body,media))
        except Exception:
            raise HTTPException(400,"Invalid or unsupported OTLP batch")
    if window:
        save(create(window,"otlp"))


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
