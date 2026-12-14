"""Execute one planned jobs tool call and measure its yield within the confirmed scope."""

import math
import re
from datetime import date
from typing import Annotated

import httpx
from langchain_core.tools import InjectedToolArg, tool

from .location import matches_location
from .roles import match_title, words
from .sources import SourceError, fetch_page
from .state import JobTitle, ScoutState


def relevant(ad, scope, source, as_of, days):
    if not match_title(ad, scope):
        return False
    if source == "adzuna" and not matches_location(scope["location"], scope["country"], ad):
        return False
    if scope.get("seniority") and not words(scope["seniority"]).issubset(words(ad["title"])):
        return False
    work_mode = scope.get("work_mode", "any")
    description = (ad["title"] + " " + ad["text"]).lower()
    mode_patterns = {"remote": r"\bremote\b", "hybrid": r"\bhybrid\b", "onsite": r"\bon[ -]?site\b"}
    if work_mode in mode_patterns and not re.search(mode_patterns[work_mode], description):
        return False
    try:
        return 0 <= (date.fromisoformat(as_of) - date.fromisoformat(ad["date"])).days < days
    except ValueError:
        return False


def fingerprint(ad):
    if not all(ad[k] for k in ("employer", "title", "location", "text")):
        return None
    return tuple(" ".join(ad[k].casefold().split()) for k in ("employer", "title", "location", "text"))


def collect(title, state, days, fetch=fetch_page):
    existing = dict(state.get("postings", {}))
    scope = state["scope"]
    groups = scope.get("role_groups", [])
    group_target = 0
    if len(groups) > 1:
        for group in groups:
            if group["title"] == title:
                scope = {**scope, "role_groups": [group]}
                group_target = math.ceil(state["target"] / len(groups))
                break
    prints = {fp for ad in existing.values() if (fp := fingerprint(ad))}
    record = dict(
        query=title, days=days, received=0, rejected=0, duplicates=0, added=0, pages=0, issue=""
    )
    pages = min(6, max(2, math.ceil(state["target"] / 50) + 1))
    with httpx.Client(timeout=15) as client:
        for page in range(1, pages + 1):
            try:
                batch = fetch(client, state["source"], title, state["scope"], days, state["as_of"], page)
            except SourceError as exc:
                record["issue"] = str(exc)
                break
            record["pages"] += 1
            record["received"] += len(batch)
            for ad in batch:
                if not relevant(ad, scope, state["source"], state["as_of"], days):
                    record["rejected"] += 1
                    continue
                fp = fingerprint(ad)
                if ad["id"] in existing or (fp and fp in prints):
                    record["duplicates"] += 1
                    continue
                existing[ad["id"]] = ad
                if fp:
                    prints.add(fp)
                record["added"] += 1
            enough = record["added"] >= group_target if group_target else len(existing) >= state["target"]
            if enough or len(batch) < 50:
                break
    return existing, record


def make_jobs_tool(fetch=fetch_page):
    @tool
    def search_jobs(
        title: JobTitle, state: Annotated[dict, InjectedToolArg], days: Annotated[int, InjectedToolArg]
    ):
        """Search real job listings for one occupational title within the confirmed market and filters."""
        return collect(title, state, days, fetch)

    return search_jobs


def search_node(jobs):
    def search(state: ScoutState):
        plan = state["search_plan"]
        history = state.get("rounds", [])
        attempt = plan["attempts"][len(history)]
        context = {**plan, "postings": state.get("postings", {})}
        warnings = list(state.get("warnings", []))
        try:
            existing, record = jobs.invoke(
                {"title": attempt["query"], "state": context, "days": attempt["days"]}
            )
        except Exception as exc:
            warnings.append(f"Search call failed ({type(exc).__name__}).")
            return {
                "status": "partial" if any(r["pages"] for r in history) else "error",
                "warnings": warnings,
            }

        rounds = [*history, record]
        if record["issue"]:
            warnings.append(record["issue"])
        if not record["pages"]:
            status = "partial" if any(r["pages"] for r in history) else "error"
        elif record["issue"] or len(rounds) >= len(plan["attempts"]):
            status = "analyse"
        elif len(existing) >= plan["target"] and len(rounds) >= len(plan["scope"].get("role_groups", [])):
            status = "analyse"
        else:
            status = "broaden"
        return {"postings": existing, "rounds": rounds, "warnings": warnings, "status": status}

    return search
