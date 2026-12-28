"""Public employer boards, or Adzuna when credentials are configured."""

import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from functools import lru_cache
from html import unescape

import httpx

from .models import Job

BOARDS = ["openai", "notion", "ramp", "replit", "linear", "posthog"]
INDIA_BOARDS = {
    "purestorage": "Pure Storage",
    "gleanwork": "Glean",
    "sigmoid": "Sigmoid",
    "globalhealthcareexchangeinc": "Global Healthcare Exchange",
    "turing": "Turing",
    "coinbase": "Coinbase",
    "elastic": "Elastic",
    "gitlab": "GitLab",
    "zoominfo": "ZoomInfo",
    "toast": "Toast",
    "xometry": "Xometry",
    "samsara": "Samsara",
    "airbnb": "Airbnb",
    "groww": "Groww",
    "yipitdata": "YipitData",
    "stripe": "Stripe",
    "databricks": "Databricks",
    "okta": "Okta",
    "rubrik": "Rubrik",
    "mongodb": "MongoDB",
    "twilio": "Twilio",
    "deliveroo": "Deliveroo",
    "newrelic": "New Relic",
    "zscaler": "Zscaler",
    "waymo": "Waymo",
}
SMART = "https://api.smartrecruiters.com/v1/companies"
SMART_BOARDS = (
    "Experian",
    "Sutherland",
    "Freshworks",
    "BoschGroup",
    "WesternDigital",
    "HitachiSolutions",
    "Eurofins",
    "SyngentaGroup",
    "Endava",
    "Version1",
    "Intuitive",
)
LEVER = {
    "paytm": "Paytm",
    "meesho": "Meesho",
    "saviynt": "Saviynt",
    "dnb": "Dun & Bradstreet",
    "beghouconsulting": "Beghou Consulting",
    "cyara": "Cyara",
}
GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards"
INDIAN_CITIES = {
    "bangalore",
    "hyderabad",
    "chennai",
    "delhi",
    "mumbai",
    "pune",
    "gurugram",
    "noida",
    "kolkata",
    "ahmedabad",
    "kochi",
}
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
        s.lower().replace("bengaluru", "bangalore").replace("gurgaon", "gurugram"),
    )


def matches(query, value):
    return bool(words(query)) and (" " + " ".join(words(query)) + " ") in (
        " " + " ".join(words(value)) + " "
    )


def normalize_city(value):
    value = value.strip()
    if re.fullmatch(
        r"(blr|banglore|bangalore|bengaluru|bengalore|bangaluru)(?:[, ]+(?:karnataka|ka|india|in))*",
        value,
        re.I,
    ):
        return "Bangalore"
    if re.fullmatch(r"(hyd|hyderabad)(?:[, ]+(?:telangana|ts|india|in))*", value, re.I):
        return "Hyderabad"
    return value


def level_match(level, title, experience=""):
    if not level:
        return True
    if level == "Junior":
        if any(
            title_match(t, title)
            for t in (
                "Senior",
                "Staff",
                "Lead",
                "Principal",
                "Manager",
                "Director",
                "Architect",
            )
        ):
            return False
        if experience.lower() in ("entry_level", "entry level", "graduate"):
            return True
        if re.search(
            r"\b(?:ai|ml|machine learning|artificial intelligence) engineer (?:i|1)\b",
            title,
            re.I,
        ):
            return True
        return any(
            title_match(t, title)
            for t in (
                "Junior",
                "Entry Level",
                "New Grad",
                "Graduate Engineer",
                "Fresher",
            )
        )
    return title_match(level, title)


def location_match(r, plan, job):
    if (
        r.country == "in"
        and plan.location.lower() == "india"
        and job.source in ("Greenhouse", "Lever")
    ):
        return True  # greenhouse() already restricted these listings to India.
    return matches(plan.location, job.location)


def other_openings(r, plan, today):
    """Show same-title leads from already downloaded boards outside the strict brief."""
    if (
        not (r.level or r.mode)
        or r.country != "in"
        or os.getenv("ADZUNA_APP_KEY")
        and os.getenv("ADZUNA_APP_ID")
    ):
        return []
    relaxed = r.model_copy(update={"level": "", "mode": ""})
    seen = {}
    for name in [*BOARDS, "sarvam", *INDIA_BOARDS, *LEVER]:
        when, rows = _cache.get(name, (0, []))
        if time.monotonic() - when > 1800:
            continue
        for row in rows:
            try:
                if not title_match(plan.titles[0], row["title"]):
                    continue
                job = board_adapter(name)(name, row, relaxed)
                if (
                    not job
                    or not location_match(r, plan, job)
                    or not 0 <= (today - job.posted).days <= plan.days
                ):
                    continue
                key = (
                    job.company,
                    job.title.casefold(),
                    tuple(words(job.location.removesuffix(", India"))),
                )
                if key not in seen or job.posted > seen[key].posted:
                    seen[key] = job
            except (ValueError, TypeError, KeyError, AttributeError):
                continue
    return [
        j.model_dump(
            include={
                "title",
                "company",
                "location",
                "link",
                "posted",
                "source",
                "pay_note",
            }
        )
        for j in sorted(seen.values(), key=lambda j: j.posted, reverse=True)[:5]
    ]


def title_match(title, value):
    """Match phrases while keeping related but distinct occupations separate."""

    def normalize(text):
        text = re.sub(r"\bartificial intelligence\b", "ai", text, flags=re.I)
        text = re.sub(r"\bml engineer\b", "machine learning engineer", text, flags=re.I)
        text = re.sub(r"\b(front|back)[ -]end\b", r"\1end", text.lower())
        text = re.sub(r"\bfull[ -]stack\b", "fullstack", text)
        text = re.sub(r"\bsr\b", "senior", text)
        return re.sub(r"\bjr\b", "junior", text)

    return matches(normalize(title), normalize(value))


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
        if name in LEVER:
            data = [
                dict(row, title=row["text"])
                for row in get(
                    f"https://api.lever.co/v0/postings/{name}", {"mode": "json"}
                )
                if isinstance(row, dict) and row.get("text")
            ]
        else:
            data = (
                get(f"{GREENHOUSE}/{name}/jobs", {})["jobs"]
                if name in INDIA_BOARDS
                else get(
                    f"https://api.ashbyhq.com/posting-api/job-board/{name}",
                    {"includeCompensation": "true"},
                )["jobs"]
            )
        _cache[name] = (time.monotonic(), data)
    return data


def board_adapter(name):
    if name in LEVER:
        return lever
    return greenhouse if name in INDIA_BOARDS else ashby


def lever(name, row, r):
    if str(row.get("country")).lower() != r.country:
        return None
    if r.mode and r.mode.lower() != str(row.get("workplaceType")).lower():
        return None
    body = [row.get("descriptionPlain") or ""]
    for section in row.get("lists") or []:
        body.append(unescape(re.sub("<[^>]*>", " ", section.get("content") or "")))
    return Job(
        id=f"lever-{row['id']}",
        title=row["title"],
        company=LEVER[name],
        location=row["categories"]["location"],
        posted=datetime.fromtimestamp(float(row["createdAt"]) / 1000, UTC).date(),
        link=row["hostedUrl"],
        source="Lever",
        pay_note="No normalized salary range",
        text=" ".join(body)[:24000],
    )


@lru_cache(maxsize=256)
def greenhouse_text(name, job_id, cache_window):
    row = get(f"{GREENHOUSE}/{name}/jobs/{int(job_id)}", {})
    return " ".join(unescape(re.sub("<[^>]*>", " ", unescape(row["content"]))).split())[
        :24000
    ]


def greenhouse(name, row, r):
    location = row["location"]["name"]
    if r.country != "in" or not set(words(location)) & (INDIAN_CITIES | {"india"}):
        return None
    if (
        r.mode
        and r.mode != "Hybrid"
        and not matches(r.mode, location.replace("On-site", "OnSite"))
    ):
        return None
    return Job(
        id=f"gh-{name}-{int(row['id'])}",
        company=INDIA_BOARDS[name],
        title=row["title"].strip(),
        location=location,
        posted=date.fromisoformat(row["first_published"][:10]),
        link=row["absolute_url"],
        source="Greenhouse",
        pay_note="No structured salary range",
    )


def hybrid_evidence(job):
    if matches("hybrid", job.location):
        return True
    return bool(
        re.search(
            r"\b(?:work(?:place|ing)? (?:type|model|arrangement|mode)|location)\s*[:\-]\s*hybrid\b|\b(?:this role is|this position is|we offer|we follow) (?:a )?hybrid (?:work|role|position|schedule|model)",
            job.text,
            re.I,
        )
    )


@lru_cache(maxsize=32)
def smart_list(name, city, window):
    params = {"country": "in", "limit": 100}
    if city.lower() != "india":
        params["city"] = "Bengaluru" if city == "Bangalore" else city
    return get(f"{SMART}/{name}/postings", params)["content"]


@lru_cache(maxsize=256)
def smart_detail(name, identifier, window):
    row = get(f"{SMART}/{name}/postings/{int(identifier)}", {})
    if not row.get("active") or not row.get("postingUrl"):
        return None
    sections = row["jobAd"]["sections"]
    html = " ".join(
        sections.get(key, {}).get("text", "")
        for key in ("jobDescription", "qualifications")
    )
    return row["postingUrl"], " ".join(unescape(re.sub("<[^>]*>", " ", html)).split())[
        :24000
    ]


def smart_jobs(name, r, plan, queries, today):
    results, notes = [], []
    window = int(time.monotonic() // 1800)
    for row in smart_list(name, normalize_city(plan.location), window):
        try:
            location = row["location"]
            if location.get("country", "").lower() != "in" or (
                plan.location.lower() != "india"
                and not matches(plan.location, location["city"])
            ):
                continue
            if not any(title_match(q, row["name"]) for q in queries):
                continue
            if not level_match(
                r.level, row["name"], (row.get("experienceLevel") or {}).get("id", "")
            ):
                continue
            if r.mode and not (
                location.get(r.mode.lower())
                or (
                    r.mode == "OnSite"
                    and location.get("remote") is False
                    and location.get("hybrid") is False
                )
            ):
                continue
            posted = date.fromisoformat(row["releasedDate"][:10])
            if not 0 <= (today - posted).days <= plan.days:
                continue
            detail = smart_detail(name, row["id"], window)
            if detail:
                link, description = detail
                results.append(
                    Job(
                        id=f"sr-{name}-{row['id']}",
                        title=row["name"],
                        company=name,
                        posted=posted,
                        location=location["city"] + ", India",
                        link=link,
                        source="SmartRecruiters",
                        text=description,
                        pay_note="No structured salary range",
                    )
                )
        except (KeyError, TypeError, ValueError, AttributeError, httpx.HTTPError):
            notes.append(f"{name}: skipped an incomplete or unavailable listing.")
    return results, notes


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
    sources = ["Adzuna"] if key and app else list(BOARDS)
    if r.country == "in" and "Adzuna" not in sources:
        sources.extend(["sarvam", *INDIA_BOARDS, *LEVER, *SMART_BOARDS])
    # Always widen the primary title too, even if the model picks a variant.
    queries = list(dict.fromkeys([plan.titles[0], title]))

    def collect(name):
        results = []
        skipped = 0
        try:
            if name in SMART_BOARDS:
                return smart_jobs(name, r, plan, queries, today)
            rows = (
                [
                    row
                    for query in queries
                    for row in get(
                        f"https://api.adzuna.com/v1/api/jobs/{r.country}/search/1",
                        dict(
                            app_id=app,
                            app_key=key,
                            what=query,
                            where=plan.location,
                            max_days_old=plan.days,
                            results_per_page=50,
                        ),
                    )["results"]
                ]
                if name == "Adzuna"
                else board(name)
            )
            for row in rows:
                try:
                    if not any(title_match(q, row["title"]) for q in queries) or (
                        not level_match(r.level, row["title"])
                    ):
                        continue
                    job = (
                        adzuna(row, r)
                        if name == "Adzuna"
                        else board_adapter(name)(name, row, r)
                    )
                    if (
                        job
                        and location_match(r, plan, job)
                        and 0 <= (today - job.posted).days <= plan.days
                    ):
                        results.append(job)
                except (ValueError, TypeError, KeyError, AttributeError):
                    skipped += 1
            errors = []
            if name in INDIA_BOARDS:
                results.sort(key=lambda j: j.posted, reverse=True)
                if len(results) > 10:
                    errors.append(f"{name}: retained the 10 newest matches.")
                    results = results[:10]
                for job in results:
                    try:
                        job.text = greenhouse_text(
                            name, job.id.split("-")[-1], int(time.monotonic() // 1800)
                        )
                    except (httpx.HTTPError, ValueError, TypeError, KeyError):
                        errors.append(
                            f"{name}: some descriptions unavailable. Skill coverage is partial."
                        )
                if r.mode == "Hybrid":
                    results = [job for job in results if hybrid_evidence(job)]
            return results, errors + (
                [f"{name}: skipped {skipped} malformed rows"] if skipped else []
            )
        except Exception as e:
            # Never put an exception URL bearing credentials in the report.
            status = getattr(getattr(e, "response", None), "status_code", "")
            return [], [f"{name} unavailable ({type(e).__name__} {status})"]

    jobs = []
    notes = ["Sources: " + ", ".join(sources)]
    if len(queries) > 1:
        notes.append(f"Checked both {queries[0]} and {title} over {plan.days} days.")
    with ThreadPoolExecutor(8) as pool:
        for found, errors in pool.map(collect, sources):
            jobs.extend(found)
            notes.extend(errors)
    return jobs, notes
