from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

import app
from scout import jobs
from scout.graph import plan
from scout.models import Plan, Request


def test_junior_hybrid_signals():
    from types import SimpleNamespace

    assert jobs.level_match("Junior", "AI Engineer", "entry_level")
    assert jobs.level_match("Junior", "ML Engineer I")
    assert not jobs.level_match("Junior", "ML Engineer II")
    assert not jobs.level_match("Junior", "Senior AI Engineer", "entry_level")
    assert jobs.title_match("AI Engineer", "Artificial Intelligence Engineer")
    assert jobs.title_match("Machine Learning Engineer", "ML Engineer")
    assert jobs.hybrid_evidence(
        SimpleNamespace(location="Bangalore", text="Work model: Hybrid")
    )
    assert not jobs.hybrid_evidence(
        SimpleNamespace(location="Hyderabad", text="Building hybrid cloud systems")
    )


def test_lever_location_mode_and_payload(monkeypatch):
    row = {
        "id": "abc",
        "country": "IN",
        "categories": {"location": "Bengaluru, India"},
        "text": "AI Engineer",
        "workplaceType": "hybrid",
        "createdAt": 1796369692627,
        "hostedUrl": "https://jobs.lever.co/meesho/abc",
        "descriptionPlain": "Python",
        "lists": [{"content": "<li>SQL</li>"}],
    }
    monkeypatch.setattr(jobs, "_cache", {})
    monkeypatch.setattr(jobs, "get", lambda url, params: [row])
    item = jobs.board("meesho")[0]
    req = Request(country="in", mode="Hybrid")
    job = jobs.lever("meesho", item, req)
    assert job.title == "AI Engineer" and job.source == "Lever"
    assert "SQL" in job.text and "<li>" not in job.text
    assert job.posted == date(2026, 12, 4)
    assert jobs.lever("meesho", item, Request(country="us")) is None
    assert jobs.lever("meesho", item, Request(country="in", mode="Remote")) is None


@pytest.mark.parametrize(
    "city", ["banglore", "BLR", "Bengaluru, Karnataka, India", "Bangalore India"]
)
def test_bangalore_alias(city):
    state = plan({"request": Request(role="AI Engineer", location=city)})
    assert state["plan"].location == "Bangalore"
    assert state["request"].currency == "INR"
    assert state["request"].country == "in"


def test_separate_related_listings(monkeypatch):
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    r = Request(role="AI Engineer", location="banglore", level="Junior", mode="Hybrid")
    state = plan({"request": r})
    row = {
        "title": "Senior AI Engineer",
        "location": {"name": "Bengaluru"},
        "first_published": "2026-12-18",
        "id": 1,
        "absolute_url": "https://example.org/job",
    }
    rows = [
        row,
        dict(row, id=2, location={"name": "Bangalore, India"}),
        dict(row, id=3, location={"name": "Hyderabad"}),
        dict(row, id=4, title="Data Engineer"),
    ]
    monkeypatch.setattr(jobs, "_cache", {"stripe": (jobs.time.monotonic(), rows)})
    found = jobs.other_openings(state["request"], state["plan"], date(2026, 12, 28))
    assert len(found) == 1 and found[0]["title"] == "Senior AI Engineer"
    assert not jobs.level_match("Junior", row["title"])
    assert jobs.level_match("Junior", "Entry-level AI Engineer")
    assert jobs.level_match("Junior", "Jr. AI Engineer")


@pytest.mark.parametrize(
    "city", ["Hyderabad", "HYD", "hyderabad, Telangana, India", " Hyderabad India "]
)
def test_hyderabad(city):
    state = plan({"request": Request(role="Data Analyst", location=city)})
    assert state["plan"].location == "Hyderabad"
    assert state["request"].country == "in"
    assert state["request"].currency == "INR"


def test_preferences():
    a, b = TestClient(app.app), TestClient(app.app)
    prefs = {"level": "Junior", "mode": "Hybrid", "currency": "INR"}
    assert a.put("/preferences", json={**prefs, "role": "Private"}).status_code == 200
    assert a.get("/preferences").json() == prefs
    assert b.get("/preferences").json() is None
    assert a.put("/preferences", json={"currency": "XYZ"}).status_code == 422
    a.delete("/preferences")
    assert a.get("/preferences").json() is None


def test_smart_filters(monkeypatch):
    row = {
        "location": {"city": "Hyderabad", "country": "in"},
        "name": "L3-Data Analyst",
        "id": "1",
        "releasedDate": "2026-12-18",
    }
    monkeypatch.setattr(
        jobs,
        "smart_list",
        lambda *_: [
            row,
            dict(row, id="2", name="Data Engineer"),
            dict(row, location={"city": "Mumbai", "country": "in"}),
            dict(row, releasedDate="2025-12-01"),
            dict(row, id="3"),
        ],
    )
    monkeypatch.setattr(
        jobs,
        "smart_detail",
        lambda name, id, w: ("https://example.org/1", "Python") if id == "1" else None,
    )
    found, _ = jobs.smart_jobs(
        "Sutherland",
        Request(country="in"),
        Plan(titles=["Data Analyst"], location="Hyderabad", days=30, target=10),
        ["Data Analyst"],
        date(2026, 12, 28),
    )
    assert len(found) == 1 and found[0].text == "Python"


@pytest.mark.parametrize(
    "role,actual,expected",
    [
        ("Frontend Developer", "Sr. Front-end Developer", True),
        ("Full Stack Engineer", "Fullstack Engineer", True),
        ("Software Engineer", "Software Engineering Manager", False),
        ("Data Analyst", "Senior Data Analyst", True),
        ("Product Manager", "Product Marketing Manager", False),
        ("Java", "JavaScript", False),
    ],
)
def test_role_match(role, actual, expected):
    assert jobs.title_match(role, actual) is expected


def test_india_original_title_survives_retry(monkeypatch):
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    monkeypatch.setattr(jobs, "BOARDS", [])
    monkeypatch.setattr(jobs, "SMART_BOARDS", ())
    monkeypatch.setattr(jobs, "INDIA_BOARDS", {"stripe": "Stripe"})
    row = {
        "id": 1,
        "title": "Data Analyst",
        "absolute_url": "https://example.org/jobs/1",
        "first_published": "2026-10-10T00:00:00Z",
        "location": {"name": "Bengaluru"},
    }

    def board(name):
        if name != "stripe":
            return []
        return [
            row,
            dict(row, id=2, location={"name": "Pune"}),
            dict(row, id=3, title="Data Engineer"),
            dict(row, id=4, first_published="2022-01-01"),
            dict(row, id=5, first_published=None),
        ]

    monkeypatch.setattr(jobs, "board", board)
    monkeypatch.setattr(jobs, "greenhouse_text", lambda *_: "Python and SQL")
    request = Request(role="Data Analyst", location="Bangalore", country="in")
    plan = Plan(
        titles=["Data Analyst", "BI Analyst"],
        location=request.location,
        days=120,
        target=10,
    )
    results, notes = jobs.search(request, plan, "BI Analyst", date(2026, 12, 28))
    assert [j.id for j in results] == ["gh-stripe-1"]
    assert results[0].annual is None and results[0].text == "Python and SQL"
    assert any("malformed" in item for item in notes)

    def fail(*args):
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setattr(jobs, "greenhouse_text", fail)
    results, notes = jobs.search(request, plan, "BI Analyst", date(2026, 12, 28))
    assert len(results) == 1 and "partial" in str(notes)
