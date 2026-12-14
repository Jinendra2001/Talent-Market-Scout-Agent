"""Validate model-proposed jobs tool calls and schedule at most two conditional broadenings."""

import re
from datetime import date, timedelta

from pydantic import TypeAdapter

from .model import messages
from .state import JobTitle, PlannedSearch, ScoutState, SearchPlan


TITLE = TypeAdapter(JobTitle)


def make_plan(state: ScoutState, titles: list[str]) -> SearchPlan:
    scope = state["scope"]
    location = scope["location"].strip()
    places = "|".join(re.escape(p) for p in dict.fromkeys((location, location.split(",")[0].strip())))
    suffix = r"(?:,?\s+(?:in\s+)?)(?:" + places + r")(?:,?\s+[A-Z]{2,3})?$"
    role = scope["role"].strip()
    groups = scope.get("role_groups", [])
    primary = [g["title"] for g in groups] or [role]
    variants = {q.casefold(): q for q in primary if 2 <= len(q) <= 90}
    aliases = [alias for group in groups for alias in group.get("aliases", [])]
    allowed = {q.casefold() for q in [*primary, *aliases]}
    for title in titles:
        title = TITLE.validate_python(
            re.sub(suffix, "", TITLE.validate_python(title), flags=re.I).strip()
        )
        if not groups or title.casefold() in allowed:
            variants.setdefault(title.casefold(), title)
    for alias in aliases:
        variants.setdefault(alias.casefold(), alias)
    # Some tool-capable models emit only one call. Drop the first modifier for a second query.
    if len(variants) == 1 and not groups:
        _, _, shorter = role.partition(" ")
        shorter = re.sub(r"^(?:of|the)\s+", "", shorter, flags=re.I).strip()
        if 2 <= len(shorter) <= 90 and re.search(r"[^\W\d_]{2}", shorter):
            variants.setdefault(shorter.casefold(), shorter)
    titles = list(variants.values())[:3]
    days = scope.get("days") or 30
    candidates = [(q, days) for q in titles[:2]]
    final_days = days if len(primary) == 3 else scope.get("days") or 60
    candidates.append((titles[2] if len(titles) == 3 else titles[0], final_days))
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
        groups = state["scope"].get("role_groups", [])
        occupations = [g["title"] for g in groups] or [state["scope"]["role"]]
        prompt = messages(
            "Plan up to three search_jobs calls. Start with one exact title per selected occupation, "
            "in order. Use remaining calls for shorter or equivalent titles for a thin search. "
            "Each call takes one title only. Omit locations and dates.",
            {"occupations": occupations, "equivalents": [a for g in groups for a in g.get("aliases", [])]},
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
                        {"occupation": occupations[0]},
                    )
                    continue
                issue = f"Invalid model search plan ({type(exc).__name__})."
            except Exception as exc:
                issue = f"Could not plan the jobs search ({type(exc).__name__})."
            return {"status": "error", "warnings": [*state.get("warnings", []), issue]}

    return plan
