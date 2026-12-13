import os
from collections import deque
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, Field

from scout.analysis import markdown
from scout.graph import build, model_client
from scout.models import Brief, Request

app = FastAPI(title="Scout")
model = model_client()
graph = build(model)
ROOT = Path(__file__).parent
app.mount(
    "/walkthrough",
    StaticFiles(directory=ROOT / "walkthrough", html=True),
    name="walkthrough",
)
gate = Lock()
starts = deque()
paused = {}


@app.get("/health")
def health():
    provider = "Google Gemini" if os.getenv("GEMINI_API_KEY", "").strip() else "OpenAI"
    return {
        "status": "ok",
        "configured_model": model.model_name if model else None,
        "provider": provider if model else None,
    }


@app.get("/")
def home():
    return FileResponse(ROOT / "index.html")


@app.get("/sample")
def sample():
    brief = Brief.model_validate_json(
        (ROOT / "samples/clear/brief.json").read_text(encoding="utf8")
    )
    return {"brief": brief, "markdown": markdown(brief)}


class Answers(BaseModel):
    role: str = Field(default="", max_length=90)
    location: str = Field(default="", max_length=90)
    titles: list[str] = Field(default_factory=list, max_length=5)


def run(thread, payload):
    # Serialize graph access across requests. Analysis within a run still fans out.
    if not gate.acquire(blocking=False):
        raise HTTPException(429, "Another search is running. Try again shortly.")
    try:
        now = monotonic()
        for key in list(paused):
            if paused[key] <= now:
                graph.checkpointer.delete_thread(str(key))
                del paused[key]
        while starts and starts[0] <= now - 3600:
            starts.popleft()
        if isinstance(payload, Command):
            if thread not in paused:
                raise HTTPException(
                    409, "Session expired or completed. Start a new request."
                )
        else:
            if len(starts) >= 20:
                raise HTTPException(429, "Demo limit reached. Please try again later.")
            starts.append(now)
        try:
            response = invoke(thread, payload)
        except Exception:
            graph.checkpointer.delete_thread(str(thread))
            paused.pop(thread, None)
            raise
        if "pause" in response:
            paused[thread] = now + 900
        else:
            paused.pop(thread, None)
        return response
    finally:
        gate.release()


def invoke(thread, payload):
    config = {"configurable": {"thread_id": str(thread)}, "max_concurrency": 2}
    result = graph.invoke(payload, config)
    if result.get("__interrupt__"):
        return {"thread": thread, "pause": result["__interrupt__"][0].value}
    brief = result["brief"]
    graph.checkpointer.delete_thread(str(thread))
    return {"brief": brief, "markdown": markdown(brief)}


@app.post("/runs")
def start(request: Request):
    return run(
        uuid4(),
        {
            "request": request,
            "notes": [f"Initial request: {request.role}, {request.location}"],
        },
    )


@app.post("/runs/{thread}")
def resume(thread: UUID, answers: Answers):
    return run(thread, Command(resume=answers.model_dump()))
