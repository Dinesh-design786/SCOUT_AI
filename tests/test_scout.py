from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from langgraph.types import Command

import app
from scout.analysis import extract, markdown
from scout.graph import build, select_title
from scout.jobs import salary, search
from scout.models import Extraction, Job, Plan, Request

CONFIG = {"configurable": {"thread_id": "test"}}
CLEAR = Request(role="Data Analyst", location="Bangalore", country="in")


def test_selection_retries_invalid_title():
    replies = iter(["Sales Manager", "  DATA analyst "])

    def respond(prompt):
        return SimpleNamespace(
            tool_calls=[{"name": "find_jobs", "args": {"title": next(replies)}}]
        )

    model = SimpleNamespace(
        bind_tools=lambda tools, tool_choice: SimpleNamespace(invoke=respond)
    )
    title, notes = select_title(
        model,
        SimpleNamespace(name="find_jobs"),
        ["Data Analyst"],
        CLEAR,
        "Bangalore",
        0,
    )
    assert title == "Data Analyst" and "unapproved" in notes[0]


def test_selection_quota_error_is_sanitized():
    def fail(*args, **kwargs):
        error = RuntimeError("private information")
        error.status_code = 429
        raise error

    title, notes = select_title(
        SimpleNamespace(bind_tools=fail), None, ["Data Analyst"], CLEAR, "Bangalore", 0
    )
    assert (
        title is None
        and len(notes) == 1
        and "429" in notes[0]
        and "private" not in notes[0]
    )


def rows(n):
    return [
        Job(
            id=str(i),
            title=f"Data Analyst {i}",
            company=f"Co {i % 8}",
            location="Bangalore",
            posted=date.today(),
            link=f"https://example.org/{i}",
            source="test",
            text="Postgres PostgreSQL SQL SQL Python",
            annual=100 + i,
        )
        for i in range(n)
    ]


class Model:
    def bind_tools(self, tools, *, tool_choice):
        assert tool_choice == "required"
        assert tools[0].name == "find_jobs"
        return SimpleNamespace(
            invoke=lambda _: SimpleNamespace(
                tool_calls=[{"name": "find_jobs", "args": {"title": "Data Analyst"}}]
            )
        )

    def with_structured_output(self, schema):
        def read(prompt):
            return Extraction(skills=["Postgres", "Fake Skill"])

        return SimpleNamespace(invoke=read)


def test_large():
    items = rows(211)
    graph = build(Model(), lambda *args: (items + items, []))
    state = graph.invoke({"request": CLEAR}, CONFIG)
    b = state["brief"]
    assert len(b.evidence) == 211 and state["attempt"] == 0
    assert any("Model tool" in x for x in b.run_notes)
    assert b.evidence[0].skills == ["PostgreSQL", "Python", "SQL"]
    assert "Median INR 205" in markdown(b)
    assert all(len(i.evidence) == i.count for i in b.insights)
    assert b.outlook.rating == "Hard to fill"


def test_interrupts():
    calls = []

    def provider(r, p, title, today):
        calls.append((title, p.days))
        return [], []

    graph = build(None, provider)
    s = graph.invoke(
        {"request": Request(role="Engineer", location="Texas", review=True)}, CONFIG
    )
    assert len(s["__interrupt__"][0].value["questions"]) == 2
    s = graph.invoke(Command(resume={"role": "not sure", "location": "Austin"}), CONFIG)
    assert list(s["questions"]) == ["role"]
    s = graph.invoke(Command(resume={"role": "Civil Engineer"}), CONFIG)
    assert s["__interrupt__"][0].value["kind"] == "review" and not calls
    b = graph.invoke(
        Command(resume={"titles": ["Civil Engineer", "Structural Engineer"]}), CONFIG
    )["brief"]
    assert calls == [
        ("Civil Engineer", 30),
        ("Structural Engineer", 60),
        ("Structural Engineer", 120),
    ]
    assert "Below target" in markdown(b) and "Austin" in markdown(b)
    assert not b.evidence and "No defensible" in markdown(b)


@pytest.mark.parametrize(
    "lo,hi,period,code,value",
    [
        (10, 20, "1 HOUR", "USD", 31200),
        (500, 700, "1 MONTH", "USD", 7200),
        (400, 300, "1 YEAR", "USD", None),
        (1, 2, "1 YEAR", "CAD", None),
        (None, 100, "1 YEAR", "USD", None),
        (1, 2, "unknown", "USD", None),
    ],
)
def test_pay(lo, hi, period, code, value):
    assert salary(lo, hi, period, code, "USD")[0] == value


def test_model_failure():
    result, notes = extract(rows(1), object())
    assert notes and result[0].skills == ["PostgreSQL", "Python", "SQL"]


@pytest.mark.parametrize("code", [429, 500, 403, 0])
def test_errors(monkeypatch, code):
    monkeypatch.setenv("ADZUNA_APP_ID", "mock")
    monkeypatch.setenv("ADZUNA_APP_KEY", "sensitive")
    monkeypatch.setattr("scout.jobs.time.sleep", lambda _: None)

    def broken(*args, **kwargs):
        if not code:
            raise httpx.TimeoutException("sensitive")
        return httpx.Response(
            code, request=httpx.Request("GET", "https://example.org/sensitive")
        )

    monkeypatch.setattr(httpx, "get", broken)
    result, notes = search(
        CLEAR,
        Plan(location="Bangalore", titles=["Data Analyst"], days=30, target=10),
        "Data Analyst",
        date.today(),
    )
    assert not result and "unavailable" in str(notes) and "sensitive" not in str(notes)


def test_http(monkeypatch):
    monkeypatch.setattr(app, "graph", build(None, lambda *args: (rows(1), [])))
    client = TestClient(app.app)
    start = client.post("/runs", json={"role": "Engineer", "location": "London"}).json()
    url = "/runs/" + start["thread"]
    result = client.post(url, json={"role": "Software Engineer"})
    assert result.status_code == 200 and "directional" in result.json()["markdown"]
    assert client.post(url, json={}).status_code == 409
