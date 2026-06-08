import json
import os
import requests
from pathlib import Path
from dotenv import load_dotenv
from utils.retry import with_retry

# Load Backend/.env reliably regardless of current working directory
load_dotenv(dotenv_path=str(Path(__file__).resolve().parents[1] / ".env"))
PDL_API_KEY = os.getenv("PDL_API_KEY")
BASE = "https://api.peopledatalabs.com/v5"

HEADERS = {
    "Content-Type": "application/json",
}


# ── Enrich ──────────────────────────────────────────────────────────────────

@with_retry()
def _enrich(domain: str):
    headers = {**HEADERS}
    if PDL_API_KEY:
        headers["X-Api-Key"] = PDL_API_KEY
    return requests.get(
        f"{BASE}/company/enrich",
        headers=headers,
        params={"website": domain},
        timeout=30,
    )


def _get_firmographics(domain: str) -> dict:
    """
    Pull industry, employee range, and keyword tags from the seed domain.
    Falls back to safe defaults if enrichment returns nothing useful.
    """
    resp = _enrich(domain)

    if resp.status_code == 401:
        raise Exception("People Data Labs: Invalid API key. Check PDL_API_KEY in .env")
    if resp.status_code != 200:
        raise Exception(f"People Data Labs enrich error {resp.status_code}: {resp.text}")

    org = resp.json() or {}

    employees = (
        org.get("employee_count")
        or org.get("employee_count_v2")
        or org.get("estimated_num_employees")
        or 100
    )

    industry = org.get("industry") or org.get("naics") or org.get("sic")
    industry_tags = [industry] if industry else []

    keywords = []
    for field in ("keywords", "specialties"):
        value = org.get(field) or []
        if isinstance(value, str):
            value = [value]
        keywords.extend(value)
    keywords = [keyword for keyword in keywords if keyword][:5]

    return {
        "industry_tag_ids":    industry_tags,
        "keywords":            keywords,
        "num_employees_min":   max(1, employees // 3),
        "num_employees_max":   employees * 3,
    }


# ── Search ───────────────────────────────────────────────────────────────────

@with_retry()
def _search_companies(query: dict):
    headers = {**HEADERS}
    if PDL_API_KEY:
        headers["X-Api-Key"] = PDL_API_KEY
    return requests.get(
        f"{BASE}/company/search",
        headers=headers,
        params={"query": json.dumps(query), "size": 25, "pretty": True},
        timeout=30,
    )


def get_lookalike_domains(seed_domain: str) -> list[str]:
    print(f"\n[STAGE 1] People Data Labs — finding companies similar to: {seed_domain}")

    # Step 1: enrich seed
    print("  Enriching seed domain...")
    try:
        firmographics = _get_firmographics(seed_domain)
    except Exception as e:
        print(f"  [WARN] Enrichment failed ({e}). Falling back to keyword-only search.")
        firmographics = {
            "industry_tag_ids": [],
            "keywords": [seed_domain.split(".")[0]],
            "num_employees_min": 10,
            "num_employees_max": 5000,
        }

    # Step 2: build search payload
    filters = []

    if firmographics["industry_tag_ids"]:
        filters.append({"term": {"industry": firmographics["industry_tag_ids"][0]}})

    if firmographics["keywords"]:
        filters.append({"terms": {"keywords": firmographics["keywords"]}})

    filters.append(
        {
            "range": {
                "employee_count": {
                    "gte": firmographics["num_employees_min"],
                    "lte": firmographics["num_employees_max"],
                }
            }
        }
    )

    query = {"bool": {"must": filters}} if filters else {"match_all": {}}

    # Step 3: search
    print("  Searching for similar companies...")
    resp = _search_companies(query)

    if resp.status_code == 401:
        raise Exception("People Data Labs: Invalid API key.")
    if resp.status_code != 200:
        raise Exception(f"People Data Labs search error {resp.status_code}: {resp.text}")

    orgs = resp.json().get("data") or []

    # Exclude the seed itself, deduplicate, drop entries with no domain
    seen   = {seed_domain}
    domains = []
    for org in orgs:
        d = (org.get("website") or org.get("primary_domain") or "").strip().lower()
        if d and d not in seen:
            seen.add(d)
            domains.append(d)

    if not domains:
        print("  [WARN] No lookalike companies found. Try a more well-known seed domain.")
        return []

    print(f"  [OK] Found {len(domains)} similar companies.")
    return domains
