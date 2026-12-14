"""The graph owns routing. CLI and web callers share this entry point."""

from contextlib import contextmanager
from datetime import timezone, datetime
from os import getenv
from pathlib import Path
import sqlite3
from uuid import uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph
from langgraph.types import Command

from .analysis import calculate, extract
from .brief import make_brief
from .intake import add_intake
from .model import make_model
from .plan import plan_node
from .roles import select_roles
from .search import make_jobs_tool, search_node
from .sources import fetch_page
from .state import ScoutState


def build_graph(model, saver, fetch=fetch_page):
    graph = StateGraph(ScoutState)
    add_intake(graph, model, "plan")
    jobs = make_jobs_tool(fetch)
    graph.add_node("plan", plan_node(model, jobs))
    graph.add_node("search", search_node(jobs))
    graph.add_conditional_edges("plan", lambda s: s["status"], {"planned": "search", "error": END})
    graph.add_node("extract", lambda s: extract(s, model))
    graph.add_node("aggregate", lambda s: {"metrics": calculate(s)})
    graph.add_node(
        "write",
        lambda s: {"brief": make_brief(s, s["metrics"], model).model_dump(), "status": "complete"},
    )
    graph.add_conditional_edges(
        "search",
        lambda s: s["status"],
        {"broaden": "search", "analyse": "extract", "partial": "extract", "error": END},
    )
    graph.add_edge("extract", "aggregate")
    graph.add_edge("aggregate", "write")
    graph.add_edge("write", END)
    return graph.compile(checkpointer=saver)


@contextmanager
def open_graph():
    db = Path(getenv("SCOUT_DB", ".scout/runs.db"))
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db, check_same_thread=False, timeout=15)
    try:
        yield build_graph(make_model(), SqliteSaver(conn))
    finally:
        conn.close()


def config(thread):
    return {"configurable": {"thread_id": thread}, "recursion_limit": 40}


def public_result(thread, result):
    interrupts = result.get("__interrupt__", ())
    if interrupts:
        item = interrupts[0]
        return {
            "thread": thread,
            "status": "needs_input",
            "questions": item.value["questions"],
            **({"role_choices": item.value["role_choices"]} if item.value.get("role_choices") else {}),
            "interrupt_id": item.id,
        }
    if result["status"] == "error":
        return {"thread": thread, "status": "error", "message": " ".join(result.get("warnings", []))}
    if result["status"] == "planned":
        return {"thread": thread, "status": "planned", "search_plan": result["search_plan"]}
    return {"thread": thread, "status": result["status"], "brief": result["brief"]}


def start(graph, request, source="nyc", target=30, *, preview_plan=False):
    if not request.strip() or len(request) > 1200:
        raise ValueError("Enter a hiring request between 1 and 1200 characters.")
    if source not in {"nyc", "adzuna"} or not 1 <= target <= 300:
        raise ValueError("Choose a known source and a target of 1–300 ads.")
    thread = uuid4().hex
    out = graph.invoke(
        {
            "request": request.strip(),
            "source": source,
            "as_of": datetime.now(timezone.utc).date().isoformat(),
            "target": target,
            "rounds": [],
            "exchanges": [],
            "postings": {},
            "warnings": [],
        },
        config(thread),
        interrupt_after=["plan"] if preview_plan else None,
        durability="sync",
    )
    return public_result(thread, out)


def resume(graph, thread, answer, interrupt_id=None, *, preview_plan=False):
    if not answer.strip() or len(answer) > 1200:
        raise ValueError("Enter an answer between 1 and 1200 characters.")
    cfg = config(thread)
    snapshot = graph.get_state(cfg)
    pending = [i for task in snapshot.tasks for i in task.interrupts]
    if not pending or (interrupt_id and pending[0].id != interrupt_id):
        raise ValueError("This question is already answered or the run is unavailable.")
    if choices := pending[0].value.get("role_choices"):
        # Validate before consuming the saved interrupt so an invalid answer can be retried.
        select_roles(choices, answer)
    out = graph.invoke(
        Command(resume={pending[0].id: answer.strip()}),
        cfg,
        interrupt_after=["plan"] if preview_plan else None,
        durability="sync",
    )
    return public_result(thread, out)


def execute_plan(graph, thread):
    cfg = config(thread)
    saved = graph.get_state(cfg)
    if saved.values.get("status") in {"complete", "error"} and saved.values.get("search_plan"):
        return public_result(thread, saved.values)
    if saved.values.get("status") != "planned" or saved.next != ("search",):
        raise ValueError("This run has no search plan waiting to execute.")
    return public_result(thread, graph.invoke(None, cfg, durability="sync"))
