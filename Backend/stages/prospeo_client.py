import os
import uuid
import requests
from pathlib import Path
from urllib.parse import urlparse
from dotenv import load_dotenv
from utils.retry import with_retry

# Load Backend/.env reliably
load_dotenv(dotenv_path=str(Path(__file__).resolve().parents[1] / ".env"))
PROSPEO_API_KEY = os.getenv("PROSPEO_API_KEY")
BASE = "https://api.prospeo.io"

HEADERS = {
    "Content-Type": "application/json",
    "X-KEY": PROSPEO_API_KEY,  # Prospeo auth header
}

# Seniority levels to target — adjust if needed
TARGET_TITLE_KEYWORDS = [
    "ceo",
    "chief executive",
    "founder",
    "vp",
    "vice president",
    "director",
    "head of",
    "president",
    "co-founder",
]

# Max contacts to pull per domain — keeps credit spend predictable
MAX_PER_DOMAIN = 5


# ── API call ─────────────────────────────────────────────────────────────────

@with_retry()
def _search_people(domains: list[str], page: int = 1):
    return requests.post(
        f"{BASE}/search-person",
        headers=HEADERS,
        json={
            "page": page,
            "filters": {
                "person_job_title": {
                    "boolean_search": '(CEO OR CTO OR "Chief Executive Officer" OR "Vice President" OR Director OR Head OR Founder) AND !Intern',
                },
                "person_seniority": {
                    "include": ["C-Suite", "Vice President", "Director", "Founder/Owner", "Head"],
                },
                "person_contact_details": {
                    "email": ["VERIFIED"],
                    "hide_people_with_details_already_revealed": False,
                },
                "company": {
                    "websites": {
                        "include": domains,
                    }
                },
            },
        },
        timeout=30,
    )


@with_retry()
def _bulk_enrich_people(records: list[dict]):
    return requests.post(
        f"{BASE}/bulk-enrich-person",
        headers=HEADERS,
        json={
            "only_verified_email": True,
            "data": records,
        },
        timeout=30,
    )


# ── Email extractor ───────────────────────────────────────────────────────────

def _extract_email(raw_email) -> str:
    """
    Prospeo returns email as either:
      - a string:  "jane@acme.com"
      - an object: {"value": "jane@acme.com", "confidence": 95}
    Handle both shapes.
    """
    if isinstance(raw_email, dict):
        return raw_email.get("value", "").strip()
    if isinstance(raw_email, str):
        return raw_email.strip()
    return ""


def _looks_like_decision_maker(title: str) -> bool:
    title = (title or "").strip().lower()
    if not title:
        return False
    return any(keyword in title for keyword in TARGET_TITLE_KEYWORDS)


def _normalize_domain(value: str) -> str:
    value = (value or "").strip().lower()
    if not value:
        return ""
    if "://" in value:
        value = urlparse(value).netloc or value
    return value.removeprefix("www.").split("/")[0]


def _person_to_record(person: dict, company: dict, domain: str, index: int) -> dict | None:
    person_id = (person.get("person_id") or "").strip()
    if not person_id:
        return None

    return {
        "identifier": f"{domain}-{index}-{uuid.uuid4().hex[:8]}",
        "person_id": person_id,
        "first_name": (person.get("first_name") or "").strip(),
        "last_name": (person.get("last_name") or "").strip(),
        "full_name": (person.get("full_name") or "").strip(),
        "linkedin_url": (person.get("linkedin_url") or "").strip(),
        "company_name": (company.get("name") or "").strip(),
        "company_website": _normalize_domain(company.get("website") or domain),
        "company_linkedin_url": (company.get("linkedin_url") or "").strip(),
    }


# ── Main ─────────────────────────────────────────────────────────────────────

def get_contacts(domains: list[str]) -> list[dict]:
    print(f"\n[STAGE 2] Prospeo — finding decision-makers across {len(domains)} companies...")

    if not PROSPEO_API_KEY:
        raise Exception("PROSPEO_API_KEY not set in .env")

    normalized_domains = [_normalize_domain(domain) for domain in domains if _normalize_domain(domain)]
    all_contacts: list[dict] = []
    seen_linkedin = set()  # deduplicate across domains
    seen_emails = set()  # never add the same email twice

    try:
        search_candidates: list[dict] = []
        seen_person_ids = set()

        max_pages = 10
        for page in range(1, max_pages + 1):
            resp = _search_people(normalized_domains, page=page)

            if resp.status_code == 401:
                raise Exception("Prospeo: Invalid API key. Check PROSPEO_API_KEY in .env")
            if resp.status_code == 403:
                raise Exception("Prospeo: Forbidden — check your plan / credit balance.")
            if resp.status_code == 429:
                print("  [WARN] Rate limited while searching — will retry (handled by decorator)")
                continue
            if resp.status_code != 200:
                raise Exception(f"Prospeo search error {resp.status_code}: {resp.text}")

            data = resp.json()
            people = data.get("results") or []
            pagination = data.get("pagination") or {}

            if not people:
                break

            for item in people:
                person = item.get("person") or {}
                company = item.get("company") or {}
                website = _normalize_domain(company.get("website") or company.get("domain") or "")

                if website and website not in normalized_domains:
                    continue

                title = (
                    person.get("current_job_title")
                    or person.get("headline")
                    or ""
                )

                if not _looks_like_decision_maker(title):
                    continue

                person_id = (person.get("person_id") or "").strip()
                if not person_id or person_id in seen_person_ids:
                    continue

                record = _person_to_record(person, company, website or (normalized_domains[0] if normalized_domains else ""), len(search_candidates) + 1)
                if record:
                    seen_person_ids.add(person_id)
                    search_candidates.append(record)

            total_pages = pagination.get("total_page") or page
            if page >= total_pages:
                break

        if not search_candidates:
            print("  [WARN] No matching senior contacts found across selected companies.")
            return []

        batch_size = 50
        for start in range(0, len(search_candidates), batch_size):
            batch = search_candidates[start:start + batch_size]
            enrich_resp = _bulk_enrich_people(batch)

            if enrich_resp.status_code == 401:
                raise Exception("Prospeo: Invalid API key. Check PROSPEO_API_KEY in .env")
            if enrich_resp.status_code == 403:
                raise Exception("Prospeo: Forbidden — check your plan / credit balance.")
            if enrich_resp.status_code == 429:
                print("  [WARN] Rate limited while enriching — will retry (handled by decorator)")
                continue
            if enrich_resp.status_code != 200:
                raise Exception(f"Prospeo enrich error {enrich_resp.status_code}: {enrich_resp.text}")

            enrich_data = enrich_resp.json()
            matched = enrich_data.get("matched") or []

            for item in matched:
                person = item.get("person") or {}
                company = item.get("company") or {}

                linkedin = (person.get("linkedin_url") or "").strip()
                email = _extract_email(person.get("email"))

                if not email:
                    continue
                if email in seen_emails:
                    continue
                if linkedin and linkedin in seen_linkedin:
                    continue

                if linkedin:
                    seen_linkedin.add(linkedin)
                seen_emails.add(email)

                all_contacts.append({
                    "first_name": (person.get("first_name") or "").strip(),
                    "last_name": (person.get("last_name") or "").strip(),
                    "title": (person.get("current_job_title") or person.get("headline") or "").strip(),
                    "linkedin_url": linkedin,
                    "company_domain": _normalize_domain(company.get("domain") or company.get("website") or website),
                    "email": email,
                })

        if all_contacts:
            print(f"  [OK] {len(all_contacts)} unique contacts with verified emails.")
            return all_contacts

        print("  [WARN] No contacts with verified emails found across all domains.")
        return []

    except Exception as e:
        print(f"  [ERROR] Prospeo search/enrich failed: {e}")
        return []

