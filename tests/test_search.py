from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

import app
from scout import jobs
from scout.graph import plan
from scout.models import Plan, Request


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
