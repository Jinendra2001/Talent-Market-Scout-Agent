"""Build a validated brief. Every number is derived from recorded posting IDs."""

from collections import Counter
from typing import Literal

from pydantic import Field, model_validator

from .analysis import confidence
from .model import ModelUnavailable, structured
from .interpretation import interpret
from .sources import LABELS
from .state import Contract, SearchPlan


class EditorialChoice(Contract):
    title: str
    lead_skills: list[str] = Field(max_length=5)


class Insight(Contract):
    finding: str
    confidence: Literal["High", "Medium", "Low"]
    supporting_count: int
    denominator: int
    evidence_ids: list[str]


class Outlook(Contract):
    label: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str
    basis: Literal["observed demand", "planning assumption"]


class Recommendation(Contract):
    title: str
    salary_band: list[float] | None
    currency: str
    period: str
    salary_basis: str
    lead_skills: list[str]


class MarketBrief(Contract):
    summary: str
    insights: list[Insight]
    recommendations: Recommendation
    outlook: Outlook
    run_notes: dict
    demand: dict
    pay: dict
    sources: dict
    analysis: list[dict] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_evidence(self):
        for reading in self.analysis:
            if not set(reading.get("evidence_ids", [])) <= self.sources.keys():
                raise ValueError("Interpretation cites an unknown posting.")
        for item in self.insights:
            ids = set(item.evidence_ids)
            if (
                len(ids) != item.supporting_count
                or len(item.evidence_ids) != len(ids)
                or not ids.issubset(self.sources)
            ):
                raise ValueError("An insight has inconsistent evidence.")
            if not 0 <= item.supporting_count <= item.denominator <= len(self.sources):
                raise ValueError("Invalid evidence denominator.")
        return self


def outlook(state, metrics):
    n = len(metrics["ids"])
    recent = metrics["recent_ids"]
    employers = {state["postings"][k]["employer"] for k in recent} - {""}
    if n < 20 or state["source"] == "nyc":
        why = (
            "The sample covers agencies of one municipal employer."
            if state["source"] == "nyc" and n
            else f"Only {n} matching ads support this search."
        )
        return Outlook(
            label="Competitive",
            basis="planning assumption",
            reason=why + " Use the middle category provisionally.",
        )
    if len(recent) >= 12 and len(employers) >= 8:
        return Outlook(
            label="Hard to fill",
            basis="observed demand",
            reason=f"{len(employers)} employers posted {len(recent)} matching ads in the past week.",
        )
    if len(recent) <= 2 and len(metrics["employers"]) >= 4 and n < state["target"]:
        return Outlook(
            label="Favourable",
            basis="observed demand",
            reason=f"The sample includes {n} ads and only {len(recent)} were posted in the past week.",
        )
    return Outlook(
        label="Competitive",
        basis="observed demand",
        reason=f"The sample includes {len(metrics['employers'])} hiring organisations and {len(recent)} new ads in seven days.",
    )


def make_brief(state, metrics, model):
    ads, scope, pay = state.get("postings", {}), state["scope"], metrics["pay"]
    n = len(ads)
    warnings = list(state.get("warnings", []))
    titles = [t for t, _ in Counter(ad["title"] for ad in ads.values()).most_common(8)]
    skills = list(metrics["skills"])[:8]
    title, lead = (titles[0] if titles else scope["role"]), skills[:3]
    groups = pay.get("by_role", {})
    if n and not groups:
        try:
            choice = structured(
                model,
                EditorialChoice,
                "Select one exact observed title suited to the requested role. "
                "Select up to three exact supplied skill names for the ad, preferring higher counts. "
                "Use an empty list when there are no skills.",
                {
                    "role": scope["role"],
                    "titles": titles,
                    "skills": {s: len(metrics["skills"][s]) for s in skills},
                },
            )
            if choice.title in titles:
                title = choice.title
            chosen = [s for s in dict.fromkeys(choice.lead_skills) if s in skills]
            lead = chosen[:3] or lead
        except ModelUnavailable:
            warnings.append(
                "Selected the most frequent observed title and skills after a model output failure."
            )
    findings = []

    def add(finding, ids, usable):
        grade = confidence(len(ids), n, usable)
        counts = Counter(ads[k]["employer"] for k in ids if ads[k]["employer"])
        if grade != "Low" and counts and counts.most_common(1)[0][1] > 0.75 * len(ids):
            grade = "Medium" if grade == "High" else "Low"
        findings.append(
            Insight(
                finding=finding,
                confidence=grade,
                supporting_count=len(ids),
                denominator=n,
                evidence_ids=ids,
            )
        )

    add(f"Observed {n} distinct matching postings.", metrics["ids"], n)
    add(
        f"{len(metrics['recent_ids'])} postings were published in the past seven days.",
        metrics["recent_ids"],
        n,
    )
    for employer, ids in list(metrics["employers"].items())[:3]:
        add(
            f"{employer} advertised {len(ids)} matching {'posting' if len(ids) == 1 else 'postings'}.",
            ids,
            sum(map(len, metrics["employers"].values())),
        )
    disclosed = len(pay["disclosed_ids"])
    ratio = round(disclosed / n * 100, 1) if n else None
    add(
        f"Pay was disclosed in {disclosed} of {n} postings" + (f" ({ratio:g}%)." if n else "."),
        pay["disclosed_ids"],
        n,
    )
    if groups:
        for role, group in groups.items():
            add(f"{role} accounted for {len(group['posting_ids'])} matching postings.", group["posting_ids"], n)
            if group["ids"]:
                add(
                    f"Median advertised pay for {role} was {group['currency']} {group['median']:,.2f} ({group['period']}).",
                    group["ids"], len(group["posting_ids"]),
                )
    elif pay["ids"]:
        add(
            f"Median comparable advertised pay was {pay['currency']} {pay['median']:,.2f} ({pay['period']}).",
            pay["ids"],
            len(pay["ids"]),
        )
    for key, ids in list(metrics["skills"].items())[:5]:
        add(f"{key} appeared in {len(ids)} postings.", ids, len(state.get("facts", {})))
    if n < state["target"]:
        warnings.append(
            f"Found {n} of the target {state['target']} relevant ads. Interpret the sample directionally."
        )
    if state["source"] == "nyc":
        warnings.append(
            "Coverage is limited to external NYC municipal listings. Hiring organisations here are city agencies."
        )
    else:
        warnings.append(
            "Adzuna supplies snippets. Skill counts and observed pay disclosure can understate full advertisements."
        )
    if groups:
        title = scope["role"]
        why = "Each selected role has its own pay figures. A suggested band requires five comparable ads within that role."
    elif pay["band"]:
        why = f"Middle 50% of {len(pay['ids'])} comparable advertised salary midpoints."
    else:
        why = f"Only {len(pay['ids'])} comparable records. Five are required for a suggested band."
    notes = dict(
        request=state["request"],
        resolved_scope=scope,
        as_of=state["as_of"],
        source=LABELS[state["source"]],
        exchanges=state.get("exchanges", []),
        rounds=state.get("rounds", []),
        postings_analysed=n,
        target=state["target"],
        assumptions=warnings,
    )
    if "search_plan" in state:
        notes["search_plan"] = state["search_plan"]
    evidence = {
        k: {field: v for field, v in ad.items() if field not in {"text", "id"}}
        | {"skills": state.get("facts", {}).get(k, [])}
        for k, ad in ads.items()
    }
    top = next(iter(metrics["employers"]), "")
    fallback = [
        dict(dimension="Demand",
             explanation=f"The search found {n} distinct ads across {len(metrics['employers'])} organisations, with {len(metrics['recent_ids'])} posted in the past seven days.",
             action=f"Review {top}'s listings to compare the roles competing for applicants." if top else "Try an adjacent role or a wider location to gather evidence.",
             evidence_ids=metrics["ids"][:30]),
        dict(dimension="Compensation", explanation=f"{disclosed} of {n} ads disclosed pay. {why}",
             action="Use the observed band as a starting point for a budget conversation." if pay["band"] else "Confirm a budget with the hiring manager and compare disclosed ranges in the source listings.",
             evidence_ids=pay["disclosed_ids"][:30]),
        dict(dimension="Skills",
             explanation=("The most frequently observed skills include " + ", ".join(skills[:3]) + ".") if skills else "The available posting text did not provide enough skill evidence.",
             action="Discuss which observed skills are essential for the role before using them in the job description." if skills else "Review full job descriptions with the hiring manager before setting skill requirements.",
             evidence_ids=list(dict.fromkeys(k for ids in metrics["skills"].values() for k in ids))[:30]),
    ]
    analysis, method = interpret(model, scope, metrics, findings, fallback) if n else (fallback, "Evidence summary for an empty search")
    notes["analysis_method"] = method
    return MarketBrief(
        summary=f"The search found {n} matching postings for {scope['role']} in {scope['location']} across {len(metrics['employers'])} organisations. "
        f"{len(metrics['recent_ids'])} were published in the past seven days, and {disclosed} disclosed pay. "
        + ("Use the findings as a starting point for a hiring conversation because the sample is below the target." if n < state["target"] else "Use the observed titles, pay and skills to shape the hiring brief."),
        analysis=analysis,
        insights=findings,
        recommendations=Recommendation(
            title=title,
            salary_band=pay["band"],
            currency=pay["currency"],
            period=pay["period"],
            salary_basis=why,
            lead_skills=lead,
        ),
        outlook=outlook(state, metrics),
        run_notes=notes,
        demand={"recent_ids": metrics["recent_ids"], "organisations": metrics["employers"], "skills": metrics["skills"]},
        pay=dict(pay, disclosure_percent=ratio),
        sources=evidence,
    )


def plan_lines(plan: SearchPlan):
    scope = plan["scope"]
    lines = [
        f"{scope['role']} in {scope['location']} · {LABELS[plan['source']]} · target {plan['target']} postings."
    ]
    filters = [
        scope.get("seniority"),
        scope.get("work_mode") if scope.get("work_mode") != "any" else "",
        scope.get("currency"),
    ]
    if any(filters):
        lines.append("Requested filters — " + ", ".join(value for value in filters if value))
    groups = scope.get("role_groups", [])
    for i, attempt in enumerate(plan["attempts"], start=1):
        when = "First search" if i == 1 else f"If still below target, search {i}"
        if len(groups) > 1 and i <= len(groups):
            when = f"Selected role {i} of {len(groups)}"
        lines.append(
            f"{when} — {attempt['query']} · {attempt['from_date']} to {plan['as_of']} ({attempt['days']} days)."
        )
    return lines


def markdown(brief: MarketBrief):
    def safe(text):
        return (
            str(text)
            .replace("\n", " ")
            .replace("[", "\\[")
            .replace("]", "\\]")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    rec, notes = brief.recommendations, brief.run_notes
    groups = brief.pay.get("by_role", {})
    band = (
        f"{rec.currency} {rec.salary_band[0]:,.0f}–{rec.salary_band[1]:,.0f} ({rec.period})"
        if rec.salary_band
        else "Insufficient comparable pay"
    )
    lines = [
        f"# {safe(notes['resolved_scope']['role'])} · {safe(notes['resolved_scope']['location'])}",
        "",
        brief.summary,
        "",
        "## Recommendations",
        "",
        f"- {'Selected roles' if groups else 'Suggested title'} — {safe(rec.title)}",
        f"- Salary band — {rec.salary_basis}" if groups else f"- Salary band — {band}. {rec.salary_basis}",
        ("- Skills seen across roles — " if groups else "- Skills to lead with — ")
        + (", ".join(map(safe, rec.lead_skills)) or "Insufficient evidence"),
        f"- Hiring outlook — {brief.outlook.label} ({brief.outlook.basis}). {brief.outlook.reason}",
    ]
    if groups:
        lines += ["", "### Pay by role", ""]
        for role, group in groups.items():
            amount = f"{group['currency']} {group['median']:,.0f} ({group['period']})" if group["ids"] else "Unavailable"
            band = group["band"]
            span = f"{group['currency']} {band[0]:,.0f}–{band[1]:,.0f} ({group['period']})" if band else "Insufficient comparable pay"
            lines.append(f"- **{safe(role)}** · {len(group['posting_ids'])} postings · Median {amount} from {len(group['ids'])} comparable ads · Suggested band {span}.")
    lines += ["", "## Insights", ""]
    for reading in brief.analysis:
        lines += [f"### {safe(reading['dimension'])}", "", safe(reading["explanation"]),
                  "", "Suggested action — " + safe(reading["action"]),
                  "", "Supporting postings — " + (", ".join(map(safe, reading["evidence_ids"])) or "No supporting postings"), ""]
    for insight in brief.insights:
        lines.append(
            f"- **{insight.confidence}** · {safe(insight.finding)} Supported by {insight.supporting_count}/{insight.denominator} ads."
        )
    lines += [
        "",
        "## Run notes",
        "",
        f"- Source — {notes['source']}",
        f"- Data retrieved — {notes['as_of']}",
        f"- Postings analysed — {notes['postings_analysed']}",
    ]
    for q in notes["exchanges"]:
        lines += ["- Asked — " + " ".join(map(safe, q["questions"])), "- Answer — " + safe(q["answer"])]
    if plan := notes.get("search_plan"):
        lines += ["", "### Search plan", ""]
        lines.extend("- " + safe(item) for item in plan_lines(plan))
        lines += ["", "### Actual searches and assumptions", ""]
    for r in notes["rounds"]:
        lines.append(
            f"- Search “{safe(r['query'])}”, {r['days']} days — {r['received']} returned, {r['added']} new relevant ads."
        )
    lines += ["- " + safe(w) for w in notes["assumptions"]]
    lines += ["", "## Posting evidence", ""]
    for key, ad in brief.sources.items():
        lines.append(
            f"- [{safe(key)} · {safe(ad['title'])}]({ad['url']}) · {safe(ad['employer'])} · {ad['date']}"
        )
    return "\n".join(lines) + "\n"
