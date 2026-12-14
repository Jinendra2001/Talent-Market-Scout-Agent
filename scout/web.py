"""A small browser interface over the same checkpointed graph as the CLI."""

from contextlib import contextmanager
import os
from pathlib import Path
from threading import Lock
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, model_validator

from .brief import MarketBrief, markdown
from .graph import execute_plan, open_graph, resume, start
from .state import Contract

load_dotenv()
HERE = Path(__file__).resolve().parent
SAMPLES = HERE.parent / "samples"


class FrontendAssets(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app = FastAPI(title="Talent Market Scout Agent", docs_url=None, redoc_url=None)
app.mount("/assets", FrontendAssets(directory=HERE / "static"), name="assets")
capacity = Lock()


def live_enabled():
    mode = os.getenv("SCOUT_MODE", "auto").lower()
    if mode in {"live", "samples"}:
        return mode == "live"
    return not os.getenv("RENDER") or bool(os.getenv("OPENAI_API_KEY") or os.getenv("OPENAI_BASE_URL"))


@contextmanager
def run_slot():
    if not live_enabled():
        raise HTTPException(
            503, "This deployment has saved briefs. Live runs require a configured model endpoint."
        )
    if not capacity.acquire(blocking=False):
        raise HTTPException(409, "Another search is running. Try again when it finishes.")
    try:
        with open_graph() as graph:
            yield graph
    finally:
        capacity.release()


class HiringRequest(Contract):
    request: str = Field(min_length=1, max_length=1200)
    source: Literal["nyc", "adzuna"] = "nyc"
    role: str | None = None
    location: str | None = None

    @model_validator(mode="after")
    def check_fields(self):
        if self.role is not None or self.location is not None:
            for name, limit in (("role", 900), ("location", 250)):
                value = (getattr(self, name) or "").strip()
                if not 2 <= len(value) <= limit or not any(c.isalpha() for c in value):
                    raise ValueError(f"Enter a valid {name}.")
                setattr(self, name, value)
            self.request = f"{self.role}, {self.location}"
        return self


class Answer(Contract):
    answer: str = Field(min_length=1, max_length=1200)
    interrupt_id: str = Field(min_length=1, max_length=100)


def response(result):
    if result["status"] == "complete":
        result["markdown"] = markdown(MarketBrief.model_validate(result["brief"]))
    return result


@app.get("/")
def index():
    return FileResponse(HERE / "static" / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.get("/api/config")
def settings():
    return {
        "live": live_enabled(),
        "adzuna": bool(os.getenv("ADZUNA_APP_ID") and os.getenv("ADZUNA_APP_KEY")),
        "samples": [n for n in ("clear", "ambiguous") if (SAMPLES / n / "brief.json").exists()],
    }


@app.get("/api/samples/{name}")
def sample(name: Literal["clear", "ambiguous"]):
    path = SAMPLES / name / "brief.json"
    if not path.exists():
        raise HTTPException(404, "This sample has not been recorded.")
    brief = MarketBrief.model_validate_json(path.read_text(encoding="utf-8"))
    return response({"status": "complete", "brief": brief.model_dump()})


@app.post("/api/runs")
def create(data: HiringRequest, preview_plan: bool = False):
    if data.source == "adzuna" and not settings()["adzuna"]:
        raise HTTPException(422, "This host has no Adzuna credentials configured.")
    with run_slot() as graph:
        try:
            return response(start(graph, data.request, data.source, preview_plan=preview_plan))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


@app.post("/api/runs/{thread}/resume")
def answer(thread: str, data: Answer, preview_plan: bool = False):
    with run_slot() as graph:
        try:
            return response(resume(graph, thread, data.answer, data.interrupt_id, preview_plan=preview_plan))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc


@app.post("/api/runs/{thread}/execute")
def execute(thread: str):
    with run_slot() as graph:
        try:
            return response(execute_plan(graph, thread))
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
