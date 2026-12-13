"""Public employer boards, or Adzuna when credentials are configured."""

import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import httpx

from .models import Job

BOARDS = ["openai", "notion", "ramp", "replit", "linear", "posthog"]
COUNTRIES = {
    "us": "United States",
    "in": "India",
    "gb": "United Kingdom",
    "ca": "Canada",
    "au": "Australia",
    "de": "Germany",
}
CURRENCY = dict(zip(COUNTRIES, ["USD", "INR", "GBP", "CAD", "AUD", "EUR"], strict=True))
PERIOD = {"1 YEAR": 1, "1 MONTH": 12, "1 HOUR": 2080, "1 WEEK": 52}


def salary(lo, hi, period, currency, wanted):
    if not lo or not hi or period not in PERIOD or not currency:
        return None, "Missing or incomplete range"
    lo, hi = float(lo), float(hi)
    if not 0 < lo <= hi < 1e10:
        return None, "Invalid range"
    label = f"{currency} {lo:g}-{hi:g} / {period}"
    if currency != wanted:
        return None, label + " (excluded)"
    return (lo + hi) / 2 * PERIOD[period], label


def words(s):
    return re.findall(
        r"[a-z0-9#+]+",
        s.lower().replace("bengaluru", "bangalore").replace("engineering", "engineer"),
    )


def matches(query, value):
    return bool(words(query)) and (" " + " ".join(words(query)) + " ") in (
        " " + " ".join(words(value)) + " "
    )


def get(url, params):
    for attempt in range(2):
        try:
            response = httpx.get(url, params=params, timeout=20)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            if e.response.status_code < 500 and e.response.status_code != 429:
                raise
            if attempt or int(e.response.headers.get("Retry-After", "1")) > 2:
                raise
        except httpx.TransportError:
            if attempt:
                raise
        time.sleep(2)


_cache = {}


def board(name):
    when, data = _cache.get(name, (0, None))
    if data is None or time.monotonic() - when > 1800:
        data = get(
            f"https://api.ashbyhq.com/posting-api/job-board/{name}",
            {"includeCompensation": "true"},
        )["jobs"]
        _cache[name] = (time.monotonic(), data)
    return data


def ashby(name, row, r):
    if not row.get("isListed", True):
        return
    addr = (row.get("address") or {}).get("postalAddress") or {}
    country = addr.get("addressCountry")
    if country and country != COUNTRIES[r.country]:
        return
    if r.mode and r.mode.lower() != str(row.get("workplaceType")).lower():
        return
    loc = ", ".join(
        dict.fromkeys(
            filter(None, [row["location"], addr.get("addressRegion"), country])
        )
    )
    parts = (row.get("compensation") or {}).get("summaryComponents") or []
    part = next((p for p in parts if p.get("compensationType") == "Salary"), {})
    annual, note = salary(
        part.get("minValue"),
        part.get("maxValue"),
        part.get("interval"),
        part.get("currencyCode"),
        r.currency,
    )
    return Job(
        id=row["id"],
        title=row["title"].strip(),
        company={"openai": "OpenAI", "posthog": "PostHog"}.get(name, name.title()),
        location=loc,
        posted=date.fromisoformat(row["publishedAt"][:10]),
        link=row["jobUrl"],
        source="Ashby",
        text=row["descriptionPlain"],
        annual=annual,
        pay_note=note,
    )


def adzuna(row, r):
    text = row.get("description", "")
    if r.mode and not matches(r.mode, row["title"] + " " + text):
        return
    annual, note = salary(
        row.get("salary_min"),
        row.get("salary_max"),
        "1 YEAR",
        CURRENCY[r.country],
        r.currency,
    )
    if str(row.get("salary_is_predicted", "0")) != "0":
        annual, note = None, "Predicted pay excluded"
    return Job(
        id=str(row["id"]),
        title=row["title"],
        company=row["company"]["display_name"],
        location=row["location"]["display_name"],
        posted=date.fromisoformat(row["created"][:10]),
        link=row["redirect_url"],
        source="Adzuna",
        text=text,
        annual=annual,
        pay_note=note,
    )


def search(r, plan, title, today):
    key = os.getenv("ADZUNA_APP_KEY")
    app = os.getenv("ADZUNA_APP_ID")
    sources = ["Adzuna"] if key and app else BOARDS

    def collect(name):
        results = []
        skipped = 0
        try:
            rows = (
                get(
                    f"https://api.adzuna.com/v1/api/jobs/{r.country}/search/1",
                    dict(
                        app_id=app,
                        app_key=key,
                        what=title,
                        where=plan.location,
                        max_days_old=plan.days,
                        results_per_page=50,
                    ),
                )["results"]
                if name == "Adzuna"
                else board(name)
            )
            for row in rows:
                try:
                    if not matches(title, row["title"]) or (
                        r.level and not matches(r.level, row["title"])
                    ):
                        continue
                    job = adzuna(row, r) if name == "Adzuna" else ashby(name, row, r)
                    if (
                        job
                        and matches(plan.location, job.location)
                        and 0 <= (today - job.posted).days <= plan.days
                    ):
                        results.append(job)
                except (ValueError, TypeError, KeyError, AttributeError):
                    skipped += 1
            return results, (
                [f"{name}: skipped {skipped} malformed rows"] if skipped else []
            )
        except Exception as e:
            # Never put an exception URL bearing credentials in the report.
            status = getattr(getattr(e, "response", None), "status_code", "")
            return [], [f"{name} unavailable ({type(e).__name__} {status})"]

    jobs = []
    notes = ["Sources: " + ", ".join(sources)]
    with ThreadPoolExecutor(4) as pool:
        for found, errors in pool.map(collect, sources):
            jobs.extend(found)
            notes.extend(errors)
    return jobs, notes
