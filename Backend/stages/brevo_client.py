import os
import time
import requests
from pathlib import Path
from dotenv import load_dotenv
from utils.email_copy import build_email
# Load Backend/.env reliably
load_dotenv(dotenv_path=str(Path(__file__).resolve().parents[1] / ".env"))
BREVO_API_KEY  = os.getenv("BREVO_API_KEY")
SENDER_EMAIL   = os.getenv("SENDER_EMAIL")
SENDER_NAME    = os.getenv("SENDER_NAME", "")

BREVO_URL = "https://api.brevo.com/v3/smtp/email"

# Pause between sends (seconds) — keeps you well inside Brevo's rate limit
SEND_DELAY = 0.5


# ── Validation ────────────────────────────────────────────────────────────────

def _validate_config():
    missing = []
    if not BREVO_API_KEY:  missing.append("BREVO_API_KEY")
    if not SENDER_EMAIL:   missing.append("SENDER_EMAIL")
    if missing:
        raise Exception(
            f"Brevo: missing env vars: {', '.join(missing)}. "
            "Add them to .env and restart."
        )


# ── Single send ───────────────────────────────────────────────────────────────

def _send_one(contact: dict) -> dict:
    """
    Builds and sends a single email.
    Returns {"email": str, "status": "sent"|"failed", "error": str|None}
    """
    copy = build_email(contact)

    full_name = f"{contact.get('first_name', '')} {contact.get('last_name', '')}".strip()
    payload   = {
        "sender":      {"name": SENDER_NAME, "email": SENDER_EMAIL},
        "to":          [{"email": contact["email"], "name": full_name or contact["email"]}],
        "subject":     copy["subject"],
        "htmlContent": copy["html"],
    }

    try:
        resp = requests.post(
            BREVO_URL,
            headers={
                "api-key":      BREVO_API_KEY,
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=15,
        )

        if resp.status_code in (200, 201):
            return {"email": contact["email"], "status": "sent", "error": None}

        # Brevo 400 usually means the email address is malformed
        if resp.status_code == 400:
            detail = resp.json().get("message", resp.text)
            return {"email": contact["email"], "status": "failed", "error": f"Bad request: {detail}"}

        # 401 / 403 → key problem, fail the whole run immediately
        if resp.status_code in (401, 403):
            raise Exception(f"Brevo: authentication failed ({resp.status_code}). Check BREVO_API_KEY.")

        # 429 → slow down, retry once after waiting
        if resp.status_code == 429:
            wait = int(resp.headers.get("Retry-After", 10))
            print(f"  [RATE LIMIT] Brevo — waiting {wait}s...")
            time.sleep(wait)
            resp2 = requests.post(BREVO_URL,
                headers={"api-key": BREVO_API_KEY, "Content-Type": "application/json"},
                json=payload, timeout=15)
            if resp2.status_code in (200, 201):
                return {"email": contact["email"], "status": "sent", "error": None}
            return {"email": contact["email"], "status": "failed",
                    "error": f"Still rate-limited after retry: {resp2.status_code}"}

        return {
            "email":  contact["email"],
            "status": "failed",
            "error":  f"HTTP {resp.status_code}: {resp.text[:120]}",
        }

    except requests.Timeout:
        return {"email": contact["email"], "status": "failed", "error": "Request timed out"}
    except requests.ConnectionError as e:
        return {"email": contact["email"], "status": "failed", "error": f"Connection error: {e}"}


# ── Main ─────────────────────────────────────────────────────────────────────

def send_emails(contacts: list[dict]) -> dict:
    """
    Sends emails to all contacts.
    Returns a summary dict that gets logged to the run JSON.
    """
    _validate_config()

    print(f"\n[STAGE 3] Brevo — sending {len(contacts)} emails...")

    sent    = 0
    failed  = 0
    results = []

    for i, contact in enumerate(contacts, 1):
        email = contact.get("email", "").strip()
        if not email:
            print(f"  [SKIP] Contact #{i} has no email — skipping")
            failed += 1
            continue

        result = _send_one(contact)
        results.append(result)

        if result["status"] == "sent":
            sent += 1
            print(f"  [SENT] {email}")
        else:
            failed += 1
            print(f"  [FAIL] {email} → {result['error']}")

        # Pace the sends — avoids hammering Brevo
        if i < len(contacts):
            time.sleep(SEND_DELAY)

    print(f"\n  [DONE] Sent: {sent} | Failed: {failed} | Total: {len(contacts)}")
    return {
        "status":  "ok",
        "sent":    sent,
        "failed":  failed,
        "results": results,
    }
