"""Validate model-proposed jobs tool calls and schedule at most two conditional broadenings."""

import re
from datetime import date, timedelta

from pydantic import TypeAdapter

from .model import messages
from .search import JobTitle
from .state import PlannedSearch, ScoutState, SearchPlan


TITLE = TypeAdapter(JobTitle)


def make_plan(state: ScoutState, titles: list[str]) -> SearchPlan:
    scope = state["scope"]
    location = scope["location"].strip()
    places = "|".join(re.escape(p) for p in dict.fromkeys((location, location.split(",")[0].strip())))
    suffix = r"(?:,?\s+(?:in\s+)?)(?:" + places + r")(?:,?\s+[A-Z]{2,3})?$"
    variants = {}
    role = scope["role"].strip()
    if 2 <= len(role) <= 90:
        variants[role.casefold()] = role
    for title in titles:
        title = TITLE.validate_python(
            re.sub(suffix, "", TITLE.validate_python(title), flags=re.I).strip()
        )
        variants.setdefault(title.casefold(), title)
    # Some tool-capable models emit only one call. Drop the first modifier for a second query.
    if len(variants) == 1:
        _, _, shorter = role.partition(" ")
        shorter = re.sub(r"^(?:of|the)\s+", "", shorter, flags=re.I).strip()
        if 2 <= len(shorter) <= 90 and re.search(r"[^\W\d_]{2}", shorter):
            variants.setdefault(shorter.casefold(), shorter)
    titles = list(variants.values())[:3]
    days = scope.get("days") or 30
    candidates = [(q, days) for q in titles[:2]]
    candidates.append((titles[2] if len(titles) == 3 else titles[0], scope.get("days") or 60))
    end = date.fromisoformat(state["as_of"])
    attempts = [
        PlannedSearch(query=query, days=width, from_date=(end - timedelta(days=width - 1)).isoformat())
        for query, width in dict.fromkeys(candidates)
    ]
    return SearchPlan(
        scope=dict(scope),
        source=state["source"],
        target=state["target"],
        as_of=state["as_of"],
        attempts=attempts,
    )


def plan_node(model, jobs):
    bound = model.bind_tools([jobs], tool_choice=jobs.name)

    def plan(state: ScoutState):
        prompt = messages(
            "Plan up to three search_jobs calls in order. Use the exact supplied occupation first. "
            "Then propose distinct shorter or equivalent title phrases for a thin search. "
            "Each call takes one title only. Omit locations and dates from all titles. "
            "The graph executes later calls only if needed.",
            {"occupation": state["scope"]["role"]},
        )
        for attempt in range(2):
            try:
                reply = bound.invoke(prompt, max_tokens=240)
                calls = reply.tool_calls[:3]
                if not calls or any(
                    c["name"] != jobs.name or set(c["args"]) != {"title"} for c in calls
                ):
                    raise ValueError("Missing jobs tool call")
                result = make_plan(state, [c["args"]["title"] for c in calls])
                return {"search_plan": result, "status": "planned"}
            except (KeyError, TypeError, ValueError) as exc:
                if attempt == 0:
                    prompt = messages(
                        "Call search_jobs with the occupation as its title.",
                        {"occupation": state["scope"]["role"]},
                    )
                    continue
                issue = f"Invalid model search plan ({type(exc).__name__})."
            except Exception as exc:
                issue = f"Could not plan the jobs search ({type(exc).__name__})."
            return {"status": "error", "warnings": [*state.get("warnings", []), issue]}

    return plan
