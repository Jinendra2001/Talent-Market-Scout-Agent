"""Match an Adzuna posting using its display label and country-to-locality hierarchy."""

import re

# USPS state and territory abbreviations, including the District of Columbia.
US_STATES = {
    "al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas", "ca": "california",
    "co": "colorado", "ct": "connecticut", "de": "delaware", "dc": "district of columbia",
    "fl": "florida", "ga": "georgia", "hi": "hawaii", "id": "idaho", "il": "illinois",
    "in": "indiana", "ia": "iowa", "ks": "kansas", "ky": "kentucky", "la": "louisiana",
    "me": "maine", "md": "maryland", "ma": "massachusetts", "mi": "michigan", "mn": "minnesota",
    "ms": "mississippi", "mo": "missouri", "mt": "montana", "ne": "nebraska", "nv": "nevada",
    "nh": "new hampshire", "nj": "new jersey", "nm": "new mexico", "ny": "new york",
    "nc": "north carolina", "nd": "north dakota", "oh": "ohio", "ok": "oklahoma", "or": "oregon",
    "pa": "pennsylvania", "ri": "rhode island", "sc": "south carolina", "sd": "south dakota",
    "tn": "tennessee", "tx": "texas", "ut": "utah", "vt": "vermont", "va": "virginia",
    "wa": "washington", "wv": "west virginia", "wi": "wisconsin", "wy": "wyoming",
    "as": "american samoa", "gu": "guam", "mp": "northern mariana islands",
    "pr": "puerto rico", "vi": "virgin islands",
}
STATE_CODES = {name: code for code, name in US_STATES.items()} | {code: code for code in US_STATES}
STATE_SUFFIX = re.compile(r"(?:^| )(" + "|".join(sorted(STATE_CODES, key=len, reverse=True)) + r")$")
US_COUNTRIES = {"us", "usa", "united states", "united states of america"}
COUNTRY_SUFFIX = re.compile(r"(?:^| )(?:united states of america|united states|usa|us)$")


def normalized(place):
    return " ".join(re.findall(r"[^\W_]+", place.casefold().replace(".", "")))


def provider_locality(place, country):
    # The Adzuna endpoint already selects the country. A model may append its ISO code.
    locality, comma, suffix = place.rpartition(",")
    if comma and locality.strip() and normalized(suffix) == country.strip().casefold():
        return locality.strip()
    return place


def us_parts(label):
    parts = [part for chunk in label.split(",") if (part := normalized(chunk))]
    if parts:
        parts[-1] = COUNTRY_SUFFIX.sub("", parts[-1])
        if not parts[-1]:
            parts.pop()
    state = STATE_SUFFIX.search(parts[-1]) if parts else None
    if state:
        parts[-1] = parts[-1][:state.start()]
        if not parts[-1]:
            parts.pop()
    return parts, STATE_CODES[state[1]] if state else ""


def matches_location(requested, country, ad):
    if not requested.strip():
        return False
    area = [normalized(part) for part in ad.get("location_area", [])]
    if country.casefold() != "us":
        def terms(text):
            return set(normalized(text).replace("bengaluru", "bangalore").split())
        return terms(provider_locality(requested, country)).issubset(terms(" ".join([ad["location"], *area])))

    places, state = us_parts(requested)
    displayed, display_state = us_parts(ad["location"])
    region = area[1] if len(area) > 1 and area[0] in US_COUNTRIES else ""
    if state and state != (STATE_CODES.get(region) or display_state):
        return False
    # Match complete place names so "Austin County" alone cannot stand in for the city of Austin.
    names = set(displayed) | set(area)
    return all(place in names for place in places)
