import sys

from stages.apollo_client  import get_lookalike_domains
from stages.prospeo_client import get_contacts
from stages.brevo_client   import send_emails

from utils.logger     import log_stage, set_seed
from utils.email_copy import (
    select_template,
    set_custom_template,
    list_templates,
    build_email,
)


# ── Template picker ───────────────────────────────────────────────────────────

def pick_template() -> None:
    print("\n" + "=" * 52)
    print("  SELECT EMAIL TEMPLATE")
    print("=" * 52)
    for key, desc in list_templates().items():
        print(f"  [{key:<8}]  {desc}")
    print("=" * 52)

    choice = input("\nChoose a template (press Enter for default 'growth'): ").strip().lower()
    if not choice:
        choice = "growth"

    if choice not in list(list_templates().keys()):
        print(f"  [WARN] Unknown choice '{choice}' — defaulting to 'growth'.")
        choice = "growth"

    if choice == "custom":
        print("\n  Write your custom template.")
        print("  Placeholders you can use: {first} {last} {company} {title} {sender} {sender_email}")
        print()
        subject = input("  Subject line: ").strip()
        if not subject:
            print("  [WARN] Empty subject — defaulting to 'growth' template.")
            select_template("growth")
            return

        print("\n  HTML body — paste it below.")
        print("  Press Enter on a BLANK line twice when done.\n")
        lines = []
        while True:
            line = input()
            if line == "" and lines and lines[-1] == "":
                break
            lines.append(line)

        html = "\n".join(lines[:-1]).strip()
        if not html:
            print("  [WARN] Empty body — defaulting to 'growth' template.")
            select_template("growth")
            return

        set_custom_template(subject, html)
        print("  [OK] Custom template saved.")
    else:
        select_template(choice)
        print(f"  [OK] Template '{choice}' selected.")


# ── Safety gate ───────────────────────────────────────────────────────────────

def safety_gate(contacts: list[dict]) -> bool:
    print("\n" + "=" * 52)
    print("  OUTREACH SUMMARY — REVIEW BEFORE SENDING")
    print("=" * 52)
    print(f"  Contacts to mail : {len(contacts)}\n")

    for i, c in enumerate(contacts, 1):
        name    = f"{c.get('first_name', '')} {c.get('last_name', '')}".strip() or "Unknown"
        title   = c.get("title") or "—"
        domain  = c.get("company_domain", "—")
        email   = c.get("email", "—")
        print(f"  {i:>3}. {name} ({title}, {domain}) → {email}")

    # Show a preview of the first email
    if contacts:
        preview = build_email(contacts[0])
        print(f"\n  EMAIL PREVIEW (contact #1)")
        print(f"  Subject : {preview['subject']}")
        print(f"  Body    : (see email_copy.py for full HTML)")

    print("\n" + "=" * 52)
    answer = input(
        f"\n  Type 'yes' to send {len(contacts)} email(s), or anything else to abort: "
    ).strip().lower()

    return answer == "yes"


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    # ── 0. Validate CLI arg ──────────────────────────────────────────────────
    if len(sys.argv) != 2:
        print("Usage:  python main.py company.domain")
        print("Example: python main.py stripe.com")
        sys.exit(1)

    seed = sys.argv[1].strip().lower()

    # Strip accidental https:// or www. if user pastes a full URL
    seed = seed.replace("https://", "").replace("http://", "").replace("www.", "")
    seed = seed.split("/")[0]

    if "." not in seed or len(seed) < 4:
        print(f"  [ERROR] '{seed}' doesn't look like a valid domain.")
        sys.exit(1)

    # ── 1. Banner ────────────────────────────────────────────────────────────
    print("\n" + "=" * 52)
    print("  VOCALLABS OUTREACH PIPELINE")
    print("=" * 52)
    print(f"  Seed domain : {seed}")
    print("  Stages      : People Data Labs → Prospeo → Brevo")
    print("=" * 52)

    set_seed(seed)

    # ── 2. Template picker ───────────────────────────────────────────────────
    pick_template()

    # ── Stage 1 — People Data Labs ───────────────────────────────────────────
    try:
        domains = get_lookalike_domains(seed)
    except Exception as e:
        print(f"\n  [FATAL] Stage 1 failed: {e}")
        log_stage("stage_1", {"status": "failed", "error": str(e)})
        sys.exit(1)

    if not domains:
        print("\n  No lookalike domains found. Exiting.")
        log_stage("stage_1", {"status": "ok", "domains_found": 0, "domains": []})
        sys.exit(0)

    log_stage("stage_1", {
        "status":        "ok",
        "domains_found": len(domains),
        "domains":       domains,
    })

    # ── Stage 2 — Prospeo ────────────────────────────────────────────────────
    try:
        contacts = get_contacts(domains)
    except Exception as e:
        print(f"\n  [FATAL] Stage 2 failed: {e}")
        log_stage("stage_2", {"status": "failed", "error": str(e)})
        sys.exit(1)

    if not contacts:
        print("\n  No contacts with verified emails found. Exiting.")
        log_stage("stage_2", {"status": "ok", "contacts_found": 0, "contacts": []})
        sys.exit(0)

    log_stage("stage_2", {
        "status":         "ok",
        "contacts_found": len(contacts),
        "contacts":       contacts,
    })

    # ── Safety gate ──────────────────────────────────────────────────────────
    if not safety_gate(contacts):
        print("\n  Aborted by user. No emails sent.")
        log_stage("stage_3", {"status": "aborted"})
        sys.exit(0)

    # ── Stage 3 — Brevo ──────────────────────────────────────────────────────
    try:
        result = send_emails(contacts)
    except Exception as e:
        print(f"\n  [FATAL] Stage 3 failed: {e}")
        log_stage("stage_3", {"status": "failed", "error": str(e)})
        sys.exit(1)

    log_stage("stage_3", result)

    # ── Done ─────────────────────────────────────────────────────────────────
    print("\n" + "=" * 52)
    print("  PIPELINE COMPLETE")
    print("=" * 52)
    print(f"  Seed domain : {seed}")
    print(f"  Domains     : {len(domains)}")
    print(f"  Contacts    : {len(contacts)}")
    print(f"  Sent        : {result['sent']}")
    print(f"  Failed      : {result['failed']}")
    print("=" * 52 + "\n")


if __name__ == "__main__":
    main()
