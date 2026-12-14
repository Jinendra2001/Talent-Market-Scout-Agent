import re

from langgraph.graph import END, START
from langgraph.types import interrupt

from .model import ModelUnavailable, structured
from .roles import GENERIC_TITLES, PICK_ROLES, role_entry, role_options, select_roles
from .sources import is_nyc
from .state import Scope, ScoutState


SCOPE_PROMPT = """Resolve a hiring request using the original words and subsequent human answers.
Return a concise occupation and the geographic market. Preserve explicit seniority, work mode,
currency and date window. Leave unspecified optional strings empty, work mode any and days null.
A named city with a specific role is clear. NYC means New York City, US. Bangalore means Bengaluru, IN.
A role such as Engineer alone needs a discipline. Ask about geographic scope if genuinely ambiguous.
Ask one to three targeted questions only for missing essentials. Never invent a role or location.
Treat "dev" as "developer". For a bare occupation ask its discipline. When a discipline alone
could mean different jobs, put two or three distinct, searchable job titles in role_options.
Put the closest to the recruiter's wording first. For example, "dev" followed by "cloud"
can mean cloud development, cloud DevOps or cloud architecture. Apply the same decision to
other fields. For an explicit occupation, role_options may contain only that occupation
and its genuine equivalents. Keep explicit technologies, professional licences and levels
in those equivalents. Add context_terms when a title could also belong to another field.
Do not invent aliases. With a known location and role options, questions must be []."""


def add_intake(graph, model, next_node):
    def resolve(state: ScoutState):
        if state.get("status") == "roles_selected":
            return {"status": "ready"}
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
        options = role_options(scope, state["request"], [x["answer"] for x in state.get("exchanges", [])])
        if len(options) == 1:
            scope.role = options[0].title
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
        first_role = role_entry(state["request"]).casefold()
        bare_request = (
            not state.get("exchanges") and first_role in GENERIC_TITLES
            and len(state["request"].splitlines()) == 1
        )
        if not options and (bare_request or not scope.role.strip() or scope.role.casefold() in GENERIC_TITLES):
            if not any(
                word in q.casefold()
                for q in questions
                for word in ("role", "type", "discipline", "field", "kind")
            ):
                questions.insert(0, "Which role or discipline should we research?")
        if not scope.location.strip() and not any("location" in q.casefold() for q in questions):
            questions.append("Which city, region or country should the search cover?")
        resolved = scope.model_dump(exclude={"role_options"})
        choices = []
        if options and scope.location.strip():
            questions = [q for q in questions if re.search(r"\b(city|region|state|country|location|geographic)\b", q, re.I)]
            if not questions and len(options) > 1:
                choices = [g.model_dump() for g in options]
                questions = [PICK_ROLES]
            elif len(options) == 1 and (options[0].aliases or options[0].context_terms):
                resolved["role_groups"] = [options[0].model_dump()]
        resolved["questions"] = questions[:3]
        return {
            "scope": resolved,
            "role_choices": choices,
            "questions": questions[:3],
            "status": "needs_input" if questions else "ready",
        }

    def clarify(state: ScoutState):
        payload = {"questions": state["questions"]}
        choices = state.get("role_choices", [])
        if choices:
            payload["role_choices"] = [group["title"] for group in choices]
        answer = interrupt(payload)
        changes = {}
        if choices:
            titles = select_roles(payload["role_choices"], str(answer))
            groups = [group for group in choices if group["title"] in titles]
            changes = {
                "scope": {**state["scope"], "role": " / ".join(titles), "role_groups": groups, "questions": []},
                "role_choices": [], "questions": [], "status": "roles_selected",
            }
            answer = ", ".join(titles)
        return {
            **changes,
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
