"""One bounded search round. The model proposes the tool call and Python enforces the hiring scope."""

import math
import re
from datetime import date

import httpx
from langchain_core.tools import tool
from pydantic import Field, ValidationError

from .model import messages
from .sources import SourceError, fetch_page
from .state import Contract, ScoutState


class SearchArgs(Contract):
    title: str = Field(min_length=2, max_length=90, description="One concise job title to search for")


def words(value):
    value = re.sub(r"\bsr\.?\b", "senior", value.casefold())
    value = re.sub(r"\bjr\.?\b", "junior", value)
    return set(re.findall(r"[a-z0-9+#]+", value))


def relevant(ad, scope, source, as_of, days):
    tokens = words(scope["role"]) - {"of", "and", "the", "a", "an"}
    title = words(ad["title"])
    if not tokens or not tokens.issubset(title):
        return False
    if source == "adzuna":

        def location_terms(text):
            return words(
                text.replace("Bengaluru", "Bangalore").lower().replace("bengaluru", "bangalore")
            )

        if not location_terms(scope["location"]).issubset(location_terms(ad["location"])):
            return False
    if scope.get("seniority") and not words(scope["seniority"]).issubset(title):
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
                if not relevant(ad, state["scope"], state["source"], state["as_of"], days):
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
            if len(existing) >= state["target"] or len(batch) < 50:
                break
    return existing, record


def search_node(model, fetch=fetch_page):
    def search(state: ScoutState):
        history = state.get("rounds", [])
        days = state["scope"].get("days") or (60 if len(history) == 2 else 30)

        @tool(args_schema=SearchArgs)
        def search_jobs(title: str):
            """Fetch real job listings for one title within the confirmed place, date range and hard filters."""
            return collect(title.strip(), state, days, fetch)

        instruction = "Call search_jobs exactly once. Put the supplied occupation in title."
        query_input = {"occupation": state["scope"]["role"]}
        if history:
            instruction += (
                " Choose a shorter or alternate occupational title that can find more matching ads."
            )
            query_input["previous_titles"] = [r["query"] for r in history]
            query_input["strategy"] = state.get("strategy", "Try a shorter occupational title.")
        prompt = messages(instruction, query_input)
        try:
            reply = model.bind_tools(
                [search_jobs], tool_choice="search_jobs", parallel_tool_calls=False
            ).invoke(prompt, max_tokens=110)
            if len(reply.tool_calls) != 1 or reply.tool_calls[0]["name"] != "search_jobs":
                raise ValueError("Missing search tool call")
            args = SearchArgs.model_validate(reply.tool_calls[0]["args"])
            place = state["scope"]["location"].split(",")[0].strip()
            suffix = r"(?:,?\s+(?:in\s+)?)" + re.escape(place) + r"(?:,?\s+[A-Z]{2,3})?$"
            args = SearchArgs(title=re.sub(suffix, "", args.title.strip(), flags=re.I).strip())
            if any(
                r["query"].casefold() == args.title.strip().casefold() and r["days"] == days
                for r in history
            ):
                existing = state.get("postings", {})
                record = dict(
                    query=args.title,
                    days=days,
                    received=0,
                    rejected=0,
                    duplicates=0,
                    added=0,
                    pages=0,
                    issue="Identical query already searched.",
                )
            else:
                existing, record = search_jobs.invoke(args.model_dump())
        except (ValueError, ValidationError, IndexError, KeyError) as exc:
            return {
                "status": "partial" if any(r["pages"] for r in history) else "error",
                "warnings": [
                    *state.get("warnings", []),
                    f"Invalid model search call ({type(exc).__name__}).",
                ],
            }
        except Exception as exc:
            return {
                "status": "partial" if any(r["pages"] for r in history) else "error",
                "warnings": [*state.get("warnings", []), f"Search call failed ({type(exc).__name__})."],
            }
        rounds = [*history, record]
        warnings = list(state.get("warnings", []))
        if record["issue"]:
            warnings.append(record["issue"])
        if not record["pages"] and record["issue"] != "Identical query already searched.":
            status = "partial" if any(r["pages"] for r in history) else "error"
        elif len(existing) >= state["target"] or len(rounds) >= 3 or record["issue"] and record["pages"]:
            status = "analyse"
        else:
            status = "broaden"
        return {"postings": existing, "rounds": rounds, "warnings": warnings, "status": status}

    return search
