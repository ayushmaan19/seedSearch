# server.py
# Run with:  uvicorn server:app --host 0.0.0.0 --port 8000 --reload
#
# Wraps the existing pipeline stages in HTTP endpoints so the
# React frontend can drive the pipeline without a CLI.

import uuid
import threading
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from stages.apollo_client  import get_lookalike_domains
from stages.prospeo_client import get_contacts
from stages.brevo_client   import send_emails
from utils.email_copy      import select_template, build_email

# ── App ───────────────────────────────────────────────────────────────────────

app = FastAPI(title="Vocallabs OutreachOS API", version="1.0.0")

FRONTEND_DIST = Path(__file__).resolve().parents[1] / "Frontend" / "dist"

# Allow the React dev server (localhost:3000) and any deployed frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],        # tighten this to your frontend URL in production
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Startup validation (warn if critical env vars missing) -----------------
import os
missing = []
for key in ("PDL_API_KEY", "PROSPEO_API_KEY", "BREVO_API_KEY", "SENDER_EMAIL"):
    if not os.getenv(key):
        missing.append(key)
if missing:
    print(f"[WARN] Missing environment variables: {', '.join(missing)}")
    print("  Add them to Backend/.env or your environment to enable real API calls.")

# ── In-memory run store ───────────────────────────────────────────────────────
# Holds the state of every run keyed by run_id.
# Good enough for a demo — for production use a DB.

RUNS: dict[str, dict] = {}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _new_run(seed_domain: str, template: str) -> dict:
    return {
        "run_id":      str(uuid.uuid4())[:8],
        "seed_domain": seed_domain,
        "template":    template,
        "status":      "pending",
        "started_at":  datetime.utcnow().isoformat(),
        "logs":        [],
        "stats": {
            "domains":  None,
            "contacts": None,
            "emails":   None,
            "sent":     None,
        },
        "contacts":      [],
        "error_message": None,
        # Internal event that stage-3 thread waits on
        "_confirm_event": threading.Event(),
        "_confirmed":     None,   # True = confirmed, False = aborted
    }


def _log(run: dict, level: str, message: str):
    run["logs"].append({
        "id":      len(run["logs"]),
        "level":   level,
        "message": message,
        "time":    datetime.utcnow().isoformat(),
    })


def _safe_run(run: dict) -> dict:
    """Strip non-serialisable internal fields before returning to client."""
    return {k: v for k, v in run.items() if not k.startswith("_")}


# ── Pipeline thread ───────────────────────────────────────────────────────────

def _run_pipeline(run: dict):
    """
    Runs in a background thread.
    Stages 1 + 2 execute immediately.
    Stage 3 waits for the frontend to hit /confirm or /abort.
    """
    run_id   = run["run_id"]
    seed     = run["seed_domain"]
    template = run["template"]

    try:
        # Apply chosen template
        select_template(template)

        # ── Stage 1 — People Data Labs ──────────────────────────────────────
        run["status"] = "stage1_running"
        _log(run, "stage", "▶ Stage 1 — People Data Labs · finding lookalike companies")
        _log(run, "info",  f"Enriching seed domain: {seed}")

        domains = get_lookalike_domains(seed)

        if not domains:
            run["status"] = "failed"
            run["error_message"] = "No lookalike companies found for this domain."
            _log(run, "error", "No lookalike companies found. Try a more well-known domain.")
            return

        run["stats"]["domains"] = len(domains)
        _log(run, "ok",   f"Found {len(domains)} lookalike companies")
        _log(run, "info", f"Sample: {', '.join(domains[:4])}{'...' if len(domains) > 4 else ''}")

        # ── Stage 2 — Prospeo ────────────────────────────────────────────────
        run["status"] = "stage2_running"
        _log(run, "stage", "▶ Stage 2 — Prospeo · surfacing decision-makers + emails")
        _log(run, "info",  f"Querying {len(domains)} domains · filter: C-suite, VP, Director")

        contacts = get_contacts(domains)

        if not contacts:
            run["status"] = "failed"
            run["error_message"] = "No contacts with verified emails found."
            _log(run, "error", "No contacts found. Try a different seed domain.")
            return

        run["stats"]["contacts"] = len(contacts)
        run["stats"]["emails"]   = len(contacts)
        run["contacts"]          = contacts
        _log(run, "ok",   f"Found {len(contacts)} decision-makers with verified emails")

        # ── Awaiting approval ─────────────────────────────────────────────────
        run["status"] = "awaiting_approval"
        _log(run, "warn", f"Awaiting confirmation before Stage 3 fires ({len(contacts)} emails queued)")

        # Block until frontend calls /confirm or /abort
        run["_confirm_event"].wait()

        if not run["_confirmed"]:
            run["status"] = "aborted"
            _log(run, "warn", "Run aborted by user — no emails sent.")
            return

        # ── Stage 3 — Brevo ──────────────────────────────────────────────────
        run["status"] = "stage3_running"
        _log(run, "stage", f"▶ Stage 3 — Brevo · sending {len(contacts)} personalised emails")

        result = send_emails(contacts)

        run["stats"]["sent"] = result["sent"]
        run["status"]        = "completed"

        _log(run, "ok",    f"{result['sent']}/{len(contacts)} emails sent")
        if result["failed"]:
            _log(run, "warn", f"{result['failed']} email(s) failed delivery")
        _log(run, "system", "Pipeline complete.")

    except Exception as e:
        run["status"]        = "failed"
        run["error_message"] = str(e)
        _log(run, "error", f"Pipeline error: {e}")


# ── Request / Response models ─────────────────────────────────────────────────

class StartRunRequest(BaseModel):
    seed_domain: str
    template:    str = "growth"   # growth | problem | social | direct | custom

class CustomTemplateRequest(BaseModel):
    subject: str
    html:    str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/")
def root():
    if FRONTEND_DIST.exists():
        return FileResponse(FRONTEND_DIST / "index.html")
    return {"status": "ok", "service": "Vocallabs OutreachOS API v1.0.0"}


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "Vocallabs OutreachOS API v1.0.0"}


@app.post("/api/run")
def start_run(body: StartRunRequest):
    """
    Start a pipeline run.
    Returns { run_id } immediately — pipeline runs in background.
    """
    domain = (
        body.seed_domain.strip().lower()
        .replace("https://", "").replace("http://", "").replace("www.", "")
        .split("/")[0]
    )

    if "." not in domain or len(domain) < 4:
        raise HTTPException(status_code=400, detail=f"'{domain}' is not a valid domain.")

    valid_templates = ["growth", "problem", "social", "direct", "custom"]
    if body.template not in valid_templates:
        raise HTTPException(status_code=400, detail=f"Invalid template. Choose from: {valid_templates}")

    run = _new_run(seed_domain=domain, template=body.template)
    RUNS[run["run_id"]] = run

    # Fire pipeline in background thread
    t = threading.Thread(target=_run_pipeline, args=(run,), daemon=True)
    t.start()

    return {"run_id": run["run_id"]}


@app.get("/api/run/{run_id}")
def get_run(run_id: str):
    """
    Poll this endpoint to get current run status + all logs so far.
    Frontend polls every ~1.2s while pipeline is active.
    """
    run = RUNS.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")
    return _safe_run(run)


@app.post("/api/run/{run_id}/confirm")
def confirm_run(run_id: str):
    """
    User approved — release the stage-3 thread to send emails.
    """
    run = RUNS.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")
    if run["status"] != "awaiting_approval":
        raise HTTPException(status_code=400, detail=f"Run is '{run['status']}', not awaiting approval.")

    run["_confirmed"] = True
    run["_confirm_event"].set()
    return {"ok": True}


@app.post("/api/run/{run_id}/abort")
def abort_run(run_id: str):
    """
    User aborted — release the stage-3 thread and mark as aborted.
    """
    run = RUNS.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")
    if run["status"] != "awaiting_approval":
        raise HTTPException(status_code=400, detail=f"Run is '{run['status']}', not awaiting approval.")

    run["_confirmed"] = False
    run["_confirm_event"].set()
    return {"ok": True}


@app.get("/api/templates")
def get_templates():
    """Returns available templates so the frontend can render a picker."""
    return {
        "growth":  "Growth-angle — trajectory + automation pitch",
        "problem": "Problem-first — lead with the pain point",
        "social":  "Social proof — similar companies angle",
        "direct":  "Direct ask — one question, short and punchy",
        "custom":  "Custom — you write the subject + body",
    }


@app.get("/api/runs")
def list_runs():
    """List all runs — useful for debugging during the demo."""
    return [
        {
            "run_id":      r["run_id"],
            "seed_domain": r["seed_domain"],
            "status":      r["status"],
            "started_at":  r["started_at"],
            "sent":        r["stats"].get("sent"),
        }
        for r in RUNS.values()
    ]


if FRONTEND_DIST.exists():
    app.mount(
        "/assets",
        StaticFiles(directory=FRONTEND_DIST / "assets"),
        name="frontend-assets",
    )


@app.get("/{full_path:path}")
def frontend_app(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API route not found.")
    if FRONTEND_DIST.exists():
        return FileResponse(FRONTEND_DIST / "index.html")
    raise HTTPException(status_code=404, detail="Frontend build not found. Run `npm run build` in Frontend.")
