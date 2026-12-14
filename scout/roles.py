"""Keep equivalent titles inside an occupation and adjacent occupations opt-in."""

import re

from .state import RoleGroup


PICK_ROLES = "Which roles should this search include?"
GENERIC_TITLES = {"dev", "developer", "engineer", "analyst", "manager"}
OCCUPATION_ENDINGS = {
    "developer", "engineer", "architect", "analyst", "manager", "specialist", "designer",
    "nurse", "scientist", "technician", "accountant", "director", "administrator", "coordinator",
}

# Common cloud titles also work with small local models that infer a single job from "cloud".
CLOUD_TERMS = ["cloud", "AWS", "Azure", "GCP", "Google Cloud", "Amazon Web Services"]
CLOUD_ROLES = [
    RoleGroup(title="Cloud Developer", aliases=[
        "AWS Developer", "Cloud Application Developer", "Azure Developer", "GCP Developer", "Cloud Software Engineer",
    ]),
    RoleGroup(title="DevOps Engineer", aliases=["Cloud Infrastructure Engineer", "DevOps Specialist"],
              context_terms=CLOUD_TERMS),
    RoleGroup(title="Cloud Architect", aliases=[
        "Cloud Solutions Architect", "AWS Solutions Architect", "Azure Solutions Architect", "Solutions Architect",
    ], context_terms=CLOUD_TERMS),
]


def words(value):
    value = re.sub(r"\bsr\.?\b", "senior", value.casefold())
    value = re.sub(r"\bjr\.?\b", "junior", value)
    return set(re.findall(r"[\w+#]+", value)) - {"of", "and", "the", "a", "an"}


def role_entry(text):
    return re.split(r",|\s+in\s+|\n", text.strip(), maxsplit=1, flags=re.I)[0].strip(" .!?")


def role_options(scope, request, answers):
    """Use the intake model's proposals, constrained by what the recruiter actually supplied."""
    entry = role_entry(request).casefold()
    latest = role_entry(answers[-1] if answers else request)
    field = latest.casefold()
    if field in {"cloud", "cloud computing", "cloud roles", "cloud jobs"} and (
        not answers or entry in GENERIC_TITLES or not scope.role
    ):
        return CLOUD_ROLES
    if entry in GENERIC_TITLES and not answers and len(request.splitlines()) == 1:
        return []

    supplied = " ".join([request, *answers]).casefold()
    options = {g.title.casefold(): g for g in scope.role_options if g.title.casefold() not in GENERIC_TITLES}
    if field == "cloud developer":
        return [CLOUD_ROLES[0]]
    # A model can shorten "AWS Developer" to "Developer". Keep an explicitly typed
    # title intact before considering any adjacent titles the model suggested.
    parts = field.split()
    if (
        len(field) <= 90 and 1 < len(parts) <= 6 and parts[-1] in OCCUPATION_ENDINGS
        and re.fullmatch(r"[\w+#. -]+", field)
        and not re.search(r"\b(and|or|any|all|need|want)\b", field)
    ):
        if field in options:
            return [options[field]]
        if field == scope.role.casefold():
            return []
        return [RoleGroup(title=latest)]
    role = scope.role.casefold()
    # A named occupation should not trigger another question about neighbouring careers.
    if role and role not in GENERIC_TITLES and role in supplied:
        explicit = [g for key, g in options.items() if key in supplied]
        if len(explicit) < 2:
            return [options[role]] if role in options else []
    return list(options.values())


def select_roles(titles, answer):
    """Accept the printed option numbers or the canonical names sent by the checkboxes."""
    value = answer.strip().casefold()
    all_answers = {"all", "all roles", f"all {len(titles)}", "both" if len(titles) == 2 else "all three"}
    if value in all_answers:
        return titles
    keys = {title.casefold(): title for title in titles}
    keys.update({str(i): title for i, title in enumerate(titles, 1)})
    if value in keys:
        return [keys[value]]
    parts = [p.strip() for p in (value.splitlines() if "\n" in value else re.split(r"[,;]", value))]
    if not parts or any(p not in keys for p in parts):
        raise ValueError("Choose one or more of the offered roles by name or number, or enter 'all'.")
    chosen = {keys[p] for p in parts}
    return [title for title in titles if title in chosen]


def match_title(ad, scope):
    title_words = words(ad["title"])
    groups = scope.get("role_groups", [])
    if not groups:
        required = words(scope["role"])
        return scope["role"] if required and required <= title_words else ""
    best, score = "", (0, False)
    evidence = ad["title"] + " " + ad["text"]
    for group in groups:
        terms = group.get("context_terms", [])
        if terms and not any(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", evidence, re.I) for t in terms):
            continue
        for label in [group["title"], *group.get("aliases", [])]:
            tokens = words(label)
            # A bare "Engineer" or "Developer" cannot admit a posting for a specialised role.
            if not tokens or label.casefold() in GENERIC_TITLES:
                continue
            specificity = (len(tokens), label == group["title"])
            if specificity > score and tokens <= title_words:
                best, score = group["title"], specificity
    return best
