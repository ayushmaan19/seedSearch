import os

# ---------------------------------------------------------------------------
# TEMPLATE REGISTRY
# Add new templates here. Each entry: "key": (subject_fn, html_fn)
# Both functions receive the contact dict and return a string.
# ---------------------------------------------------------------------------

def _subj_growth(c):
    company = _co(c)
    title = c.get("title", "")
    return f"Quick question for {company}'s {title}" if title else f"Quick question about {company}"

def _html_growth(c):
    return f"""
<p>Hi {c.get("first_name", "there")},</p>
<p>I came across {_co(c)} while researching high-growth companies in your space —
the trajectory you're on caught my attention.</p>
<p>We help teams like yours automate outbound sales research entirely —
from finding the right accounts to landing in decision-makers' inboxes —
without any manual work in between.</p>
<p>Worth a 15-minute call this week to show you what this looks like?</p>
<p>Best,<br><strong>{_sender()}</strong><br>{_sender_email()}</p>""".strip()


def _subj_problem(c):
    return f"Saw something that might help {_co(c)}"

def _html_problem(c):
    return f"""
<p>Hi {c.get("first_name", "there")},</p>
<p>Most {c.get("title", "sales")} teams I talk to say the same thing —
finding the right accounts and getting to the right person inside them
eats up more time than the actual selling does.</p>
<p>We've built something that cuts that research loop down to seconds.
Happy to show you a quick demo if it sounds relevant.</p>
<p>No hard sell — just a 10-minute look. Worth it?</p>
<p>Best,<br><strong>{_sender()}</strong><br>{_sender_email()}</p>""".strip()


def _subj_social(c):
    company = _co(c)
    return f"How {company} could add 10 hrs/week back to the team"

def _html_social(c):
    return f"""
<p>Hi {c.get("first_name", "there")},</p>
<p>Quick one — we work with a handful of companies similar to {_co(c)} and
helped them fully automate the prospecting side of outbound.</p>
<p>The average team gets back 8–12 hours a week. Thought it might be
worth a quick conversation to see if there's a fit.</p>
<p>Open to a 15-minute call?</p>
<p>Best,<br><strong>{_sender()}</strong><br>{_sender_email()}</p>""".strip()


def _subj_direct(c):
    return f"{c.get('first_name', 'Hi')} — quick question"

def _html_direct(c):
    return f"""
<p>Hi {c.get("first_name", "there")},</p>
<p>Do you currently have a way to automate prospect research and outreach end-to-end?</p>
<p>Asking because we do exactly that — one domain in, verified decision-maker
emails out, personalised outreach sent. Happy to show you in 10 minutes.</p>
<p>Worth a look?</p>
<p>Best,<br><strong>{_sender()}</strong><br>{_sender_email()}</p>""".strip()


TEMPLATES = {
    "growth":   (_subj_growth,   _html_growth,   "Growth-angle  — trajectory + automation pitch"),
    "problem":  (_subj_problem,  _html_problem,  "Problem-first — lead with the pain point"),
    "social":   (_subj_social,   _html_social,   "Social proof  — similar companies angle"),
    "direct":   (_subj_direct,   _html_direct,   "Direct ask    — one question, short and punchy"),
}

# ---------------------------------------------------------------------------
# Helpers — read sender identity from .env / env vars
# ---------------------------------------------------------------------------

def _co(c: dict) -> str:
    return c.get("company_domain", "your company").split(".")[0].title()

def _sender() -> str:
    return os.getenv("SENDER_NAME", "Your Name")

def _sender_email() -> str:
    return os.getenv("SENDER_EMAIL", "you@yourdomain.com")

# ---------------------------------------------------------------------------
# Custom template storage (set once per run via select_template)
# ---------------------------------------------------------------------------

_active_template: str = "growth"          # default
_custom_subject_tpl: str | None = None    # e.g. "Hey {first}, quick thing about {company}"
_custom_html_tpl:    str | None = None


def select_template(key: str) -> None:
    """
    Call this before the pipeline runs.
    key = one of: 'growth' | 'problem' | 'social' | 'direct' | 'custom'
    """
    global _active_template
    if key not in list(TEMPLATES.keys()) + ["custom"]:
        raise ValueError(f"Unknown template '{key}'. Choose from: {list_templates()}")
    _active_template = key


def set_custom_template(subject: str, html: str) -> None:
    """
    Supply your own subject and html strings.
    Available placeholders: {first} {last} {company} {title} {sender} {sender_email}
    Example subject: "Hey {first}, quick question about {company}"
    Example html:    "<p>Hi {first}, saw {company} is hiring — ..."
    """
    global _custom_subject_tpl, _custom_html_tpl
    _custom_subject_tpl = subject
    _custom_html_tpl    = html
    select_template("custom")


def list_templates() -> dict:
    """Returns {key: description} — useful for CLI prompts."""
    result = {k: v[2] for k, v in TEMPLATES.items()}
    result["custom"] = "Custom        — you write the subject + body"
    return result


# ---------------------------------------------------------------------------
# Main builder — called once per contact by brevo_client.py
# ---------------------------------------------------------------------------

def build_email(contact: dict) -> dict:
    first        = contact.get("first_name", "there")
    last         = contact.get("last_name", "")
    company      = _co(contact)
    title        = contact.get("title", "")
    sender       = _sender()
    sender_email = _sender_email()

    if _active_template == "custom":
        if not _custom_subject_tpl or not _custom_html_tpl:
            raise ValueError("Custom template selected but set_custom_template() was never called.")
        subject = _custom_subject_tpl.format(
            first=first, last=last, company=company,
            title=title, sender=sender, sender_email=sender_email
        )
        html = _custom_html_tpl.format(
            first=first, last=last, company=company,
            title=title, sender=sender, sender_email=sender_email
        )
    else:
        subj_fn, html_fn, _ = TEMPLATES[_active_template]
        subject = subj_fn(contact)
        html    = html_fn(contact)

    return {"subject": subject, "html": html}