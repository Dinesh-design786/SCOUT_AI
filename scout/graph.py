import operator
import os
import time
from datetime import date
from typing import Annotated, TypedDict

from dotenv import load_dotenv
from langchain.tools import tool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt

from .analysis import extract, report
from .jobs import CURRENCY, normalize_city, search, words
from .models import Brief, Job, Plan, Request

load_dotenv()


class State(TypedDict, total=False):
    request: Request
    today: date
    questions: dict[str, str]
    plan: Plan
    attempt: int
    jobs: list[Job]
    analyzed: Annotated[list[Job], operator.add]
    notes: Annotated[list[str], operator.add]
    brief: Brief


def model_client():
    gemini = os.getenv("GEMINI_API_KEY", "").strip()
    if not gemini and not os.getenv("OPENAI_API_KEY", "").strip():
        return None
    from langchain_openai import ChatOpenAI

    if gemini:
        return ChatOpenAI(
            api_key=gemini,
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            model=os.getenv("GEMINI_MODEL") or "gemini-3.1-flash-lite",
            timeout=30,
            max_tokens=2048,
            max_retries=0,
            use_responses_api=False,
        )
    return ChatOpenAI(
        model=os.getenv("OPENAI_MODEL") or "gpt-4.1-mini",
        temperature=0,
        timeout=30,
        max_tokens=512,
        max_retries=0,
    )


def intake(s):
    r = s["request"]
    q = {}
    vague = {
        "",
        "unknown",
        "anything",
        "any",
        "not sure",
        "idk",
        "whatever",
        "unsure",
        "n a",
        "no idea",
        "same",
        "anywhere",
    }
    if " ".join(words(r.role)) in vague | {
        "engineer",
        "developer",
        "manager",
        "analyst",
        "designer",
        "sales",
        "consultant",
        "specialist",
    }:
        q["role"] = (
            "Which specific role? For example, Software Engineer or Civil Engineer."
        )
    if " ".join(words(r.location)) in vague | {
        "texas",
        "california",
        "india",
        "usa",
        "us",
        "uk",
        "remote",
        "canada",
        "germany",
        "australia",
    }:
        q["location"] = (
            "Which city or region? For statewide coverage, enter e.g. All Texas."
        )
    return {"questions": q, "today": date.today()}


def clarify(s):
    answers = interrupt({"kind": "clarify", "questions": s["questions"]})
    edits = {k: str(answers.get(k, "")).strip()[:90] for k in s["questions"]}
    return {
        "request": s["request"].model_copy(update=edits),
        "notes": [f"{q} → {edits[k]}" for k, q in s["questions"].items()],
    }


VARIANTS = {
    "software engineer": ["Software Developer", "Backend Engineer"],
    "data analyst": ["BI Analyst", "Business Intelligence Analyst"],
    "machine learning engineer": ["ML Engineer", "AI Engineer"],
    "ai engineer": ["Applied AI Engineer", "Machine Learning Engineer"],
    "ai enablement engineer": ["AI Solutions Engineer", "AI Engineer"],
    "backend developer": ["Backend Engineer", "Software Engineer, Backend"],
    "frontend developer": ["Frontend Engineer", "Software Engineer, Frontend"],
    "full stack developer": ["Full Stack Engineer", "Fullstack Developer"],
    "product manager": ["Product Lead", "Product Owner"],
    "account executive": ["Sales Executive", "Sales Representative"],
    "security engineer": ["Security Specialist", "Cybersecurity Engineer"],
}


def plan(s):
    r = s["request"]
    city = normalize_city(r.location)
    if city in ("Hyderabad", "Bangalore"):
        r = r.model_copy(update={"location": city, "country": "in"})
    titles = [r.role, *VARIANTS.get(r.role.lower(), [])]
    location = r.location[4:] if r.location.lower().startswith("all ") else r.location
    location = {"sf": "San Francisco", "nyc": "New York", "blr": "Bangalore"}.get(
        location.strip().lower(), location.strip()
    )
    return {
        "request": r.model_copy(update={"currency": r.currency or CURRENCY[r.country]}),
        "plan": Plan(titles=titles, location=location, days=30, target=10),
        "attempt": 0,
        "jobs": [],
        "notes": [f"Location resolved to {city}, India."]
        if city in ("Hyderabad", "Bangalore")
        else [],
    }


def review(s):
    p = s["plan"]
    changes = interrupt({"kind": "review", "plan": p.model_dump()})
    titles = [t.strip()[:90] for t in changes.get("titles", []) if words(t)][:5]
    return {
        "plan": p.model_copy(update={"titles": titles or p.titles}),
        "notes": ["User approved search titles: " + ", ".join(titles or p.titles)],
    }


def select_title(model, tool, choices, request, location, step):
    """Retry selection only. Never repeat an employer fetch on a model error."""
    if model is None:
        return None, []
    allowed = {" ".join(t.casefold().split()): t for t in choices}
    prompt = (
        f"Call find_jobs exactly once. Role: {request.role!r}. City: {location!r}. "
        f"Copy one title exactly from {choices!r}. Search round {step + 1}. "
        "The first title is automatically included. Prefer the last relevant variant."
    )
    notes = []
    for attempt in range(2):
        try:
            bound = model.bind_tools([tool], tool_choice="required")
            reply = bound.invoke(prompt)
            for call in reply.tool_calls:
                value = call.get("args", {}).get("title")
                if call.get("name") == tool.name and isinstance(value, str):
                    match = allowed.get(" ".join(value.casefold().split()))
                    if match:
                        return match, notes
            reason = "missing or unapproved tool call"
            prompt += " Return the requested tool call only, using an approved title."
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            reason = f"HTTP {status}" if isinstance(status, int) else type(exc).__name__
            if status in (400, 401, 403, 404, 422, 429):
                notes.append(f"Round {step + 1}: tool selection stopped ({reason}).")
                break
            if not attempt:
                time.sleep(0.5)
        notes.append(f"Round {step + 1}, selection {attempt + 1}: {reason}.")
    return None, notes


def build(model, provider=search, *, store=None):
    def fetch(s):
        p = s["plan"]
        step = s["attempt"]
        choices = p.titles[: step + 1]

        @tool
        def find_jobs(title: str):
            """Fetch matching job postings for one exact approved title."""
            if title not in choices:
                raise ValueError("Unapproved query")
            return provider(s["request"], p, title, s["today"])

        selected, diagnostics = select_title(
            model, find_jobs, choices, s["request"], p.location, step
        )
        query = selected or choices[-1]
        rows, notes = find_jobs.invoke({"title": query})
        notes = [*notes, *diagnostics]
        unique = {}
        seen = set()
        for job in sorted(s["jobs"] + rows, key=lambda item: item.posted, reverse=True):
            location = job.location
            if s["request"].country == "in":
                location = location.removesuffix(", India")
            fingerprint = tuple(
                " ".join(words(t)) for t in [job.company, job.title, location]
            )
            if job.id not in unique and fingerprint not in seen:
                unique[job.id] = job
                seen.add(fingerprint)
        source = "Model" if selected else "Fallback"
        if model is None:
            notes = [
                *notes,
                "No hosted model configured. Rule-based search and vocabulary matching only.",
            ]
        elif not selected:
            notes = [
                *notes,
                "Model tool selection failed. Used an approved title automatically.",
            ]
        return {
            "jobs": list(unique.values()),
            "notes": [
                *notes,
                f"{source} tool call {step + 1}: {query}, {p.location}, {p.days} days → {len(rows)} found, {len(unique)} unique total.",
            ],
        }

    def route(s):
        if len(s["jobs"]) < s["plan"].target and s["attempt"] < 2:
            return "broaden"
        jobs = s["jobs"]
        return [
            Send("analyze", {"batch": jobs[i : i + 8]})
            for i in range(0, max(1, len(jobs)), 8)
        ]

    def broaden(s):
        return {
            "attempt": s["attempt"] + 1,
            "plan": s["plan"].model_copy(update={"days": s["plan"].days * 2}),
        }

    def analyze(s):
        rows, notes = extract(s["batch"], model)
        return {"analyzed": rows, "notes": notes}

    g = StateGraph(State)
    for node in [intake, clarify, plan, review, fetch, broaden, analyze]:
        g.add_node(node)
    g.add_node("write", lambda s: {"brief": report(s)})
    g.add_edge(START, "intake")
    g.add_conditional_edges(
        "intake", lambda s: "clarify" if s["questions"] else "plan", ["clarify", "plan"]
    )
    g.add_edge("clarify", "intake")
    g.add_conditional_edges(
        "plan",
        lambda s: "review" if s["request"].review else "fetch",
        ["review", "fetch"],
    )
    g.add_edge("review", "fetch")
    g.add_conditional_edges("fetch", route, ["broaden", "analyze"])
    g.add_edge("broaden", "fetch")
    g.add_edge("analyze", "write")
    g.add_edge("write", END)
    serializer = JsonPlusSerializer(allowed_msgpack_modules=[Request, Plan, Job, Brief])
    return g.compile(checkpointer=MemorySaver(serde=serializer), store=store)
