import re

from langgraph.graph import END, START
from langgraph.types import interrupt

from .model import ModelUnavailable, structured
from .sources import is_nyc
from .state import Scope, ScoutState


SCOPE_PROMPT = """Resolve a hiring request using the original words and subsequent human answers.
Return a concise occupation and the geographic market. Preserve explicit seniority, work mode,
currency and date window. Leave unspecified optional strings empty, work mode any and days null.
A named city with a specific role is clear. NYC means New York City, US. Bangalore means Bengaluru, IN.
A role such as Engineer alone needs a discipline. Ask about geographic scope if genuinely ambiguous.
Ask one to three targeted questions only for missing essentials. Never invent a role or location.
If a human answer remains vague, offer specific choices. For clear requests questions must be []."""


def add_intake(graph, model, next_node):
    def resolve(state: ScoutState):
        try:
            scope = structured(
                model,
                Scope,
                SCOPE_PROMPT,
                {"request": state["request"], "clarifications": state.get("exchanges", [])},
            )
        except ModelUnavailable as exc:
            return {"status": "error", "warnings": [str(exc)]}
        supplied = " ".join(
            [state["request"], *(turn["answer"] for turn in state.get("exchanges", []))]
        ).casefold()
        if state.get("exchanges") and scope.role.casefold() in {
            "",
            "engineer",
            "analyst",
            "manager",
            "developer",
        }:
            latest = state["exchanges"][-1]["answer"]
            named = re.match(
                r"^(?:an? |the )?([\w -]{2,55}?\s(?:engineer|analyst|manager|developer))\b",
                latest.strip(),
                re.I,
            )
            if named and named[1].split()[0].lower() not in {"any", "all", "some", "which", "whatever"}:
                scope.role = named[1].strip().title()
        if (
            scope.seniority.casefold() in {"manager", "yes", "no", "any level", "all levels"}
            or re.search(r"no seniority|any seniority|all seniorit", supplied)
        ):
            scope.seniority = ""
        mode_evidence = {
            "remote": r"\b(remote|remotely|wfh|work from home|home.based|telecommut\w*)\b",
            "hybrid": r"\bhybrid\b",
            "onsite": r"\b(on[ -]?site|in[ -]person|office.based|in the office)\b",
        }
        if scope.work_mode in mode_evidence and not re.search(mode_evidence[scope.work_mode], supplied):
            scope.work_mode = "any"
        questions = [
            q.strip()
            for q in scope.questions
            if q.strip()
            and not re.search(r"work.mode|currenc|date range|date window|seniority|pay period", q, re.I)
        ]
        # The NYC adapter is citywide. A literal, citywide request already supplies its geography.
        if is_nyc(scope.location) and re.search(r"\b(?:nyc|new york city)\b", supplied):
            questions = [
                q
                for q in questions
                if not re.search(r"work location|which city|geographic|city or state", q, re.I)
            ]
        # A named occupation can be searched without specifying an industry or level.
        if len(scope.role.split()) > 1 and scope.role.casefold() in supplied and scope.location.strip():
            questions = [
                q
                for q in questions
                if not re.search(
                    r"discipline|speciali[sz]ation|seniority|industry|work.mode|currenc|(?:current|specific|desired) (?:job )?role", q, re.I
                )
                or re.search(r"which city|which region|geographic|city or state", q, re.I)
            ]
        if not scope.role.strip() or scope.role.strip().casefold() in {
            "engineer",
            "developer",
            "analyst",
            "manager",
        }:
            if not any(
                word in q.casefold()
                for q in questions
                for word in ("role", "type", "discipline", "field", "kind")
            ):
                questions.insert(0, "Which role or discipline should we research?")
        if not scope.location.strip() and not any("location" in q.casefold() for q in questions):
            questions.append("Which city, region or country should the search cover?")
        scope.questions = questions[:3]
        return {
            "scope": scope.model_dump(),
            "questions": questions[:3],
            "status": "needs_input" if questions else "ready",
        }

    def clarify(state: ScoutState):
        answer = interrupt({"questions": state["questions"]})
        return {
            "exchanges": [
                *state.get("exchanges", []),
                {"questions": state["questions"], "answer": str(answer).strip()[:1200]},
            ]
        }

    graph.add_node("resolve", resolve)
    graph.add_node("clarify", clarify)
    graph.add_edge(START, "resolve")
    graph.add_conditional_edges(
        "resolve", lambda s: s["status"], {"needs_input": "clarify", "ready": next_node, "error": END}
    )
    graph.add_edge("clarify", "resolve")
