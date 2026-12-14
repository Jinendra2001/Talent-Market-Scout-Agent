"""Public posting adapters. Credentials are never included in returned URLs or errors."""
import os
import re
import time
from datetime import date, timedelta
from html import unescape
from urllib.parse import urlencode

import httpx

from .location import provider_locality
from .state import Posting

NYC_URL = "https://data.cityofnewyork.us/resource/kpav-sd4t.json"
LABELS = {"nyc": "NYC Open Data · external municipal job postings", "adzuna": "Adzuna · job advertisement listings"}
CURRENCIES = {"gb": "GBP", "us": "USD", "in": "INR", "au": "AUD", "ca": "CAD", "de": "EUR",
              "fr": "EUR", "nl": "EUR", "at": "EUR", "be": "EUR", "es": "EUR", "it": "EUR",
              "ch": "CHF", "za": "ZAR", "nz": "NZD", "sg": "SGD", "pl": "PLN", "br": "BRL", "mx": "MXN"}


class SourceError(RuntimeError):
    pass


def clean(value):
    return " ".join(re.sub(r"<[^>]*>", " ", unescape(str(value or ""))).split())


def amount(value):
    try:
        n = float(value)
        return n if 0 < n < 1e9 else None
    except (ValueError, TypeError):
        return None


def get_page(client, url, params):
    for attempt in range(2):
        try:
            response = client.get(url, params=params)
        except httpx.RequestError as exc:
            if attempt:
                raise SourceError("The jobs source could not be reached.") from exc
            time.sleep(0.3)
            continue
        if response.status_code in {429, 500, 502, 503, 504} and not attempt:
            wait = response.headers.get("Retry-After", "1")
            if wait.isdecimal() and int(wait) <= 3:
                time.sleep(int(wait))
                continue
        if response.status_code != 200:
            raise SourceError(f"Jobs source returned HTTP {response.status_code}.")
        try:
            return response.json()
        except ValueError as exc:
            raise SourceError("Jobs source returned an unreadable page.") from exc


def nyc_row(row) -> Posting:
    job_id = str(row["job_id"])
    return Posting(id="nyc-" + job_id, url=NYC_URL + "?" + urlencode({"job_id": job_id, "posting_type": "External"}),
        title=clean(row.get("business_title")), employer=clean(row.get("agency")),
        location=clean(row.get("work_location")), date=str(row.get("posting_date", ""))[:10],
        text=clean(" ".join(str(row.get(k) or "") for k in ("job_description", "preferred_skills")))[:11000],
        low=amount(row.get("salary_range_from")), high=amount(row.get("salary_range_to")),
        currency="USD", period=clean(row.get("salary_frequency")).lower(), predicted=False)


def adzuna_row(row, country) -> Posting:
    predicted = str(row.get("salary_is_predicted", "unknown")).lower() not in {"0", "false"}
    text = clean(row.get("description"))
    low, high = amount(row.get("salary_min")), amount(row.get("salary_max"))
    # The numeric fields alone do not state a pay period. Only use an explicit figure and period together.
    period = "unspecified"
    currency = CURRENCIES.get(country, "")
    explicit = re.search(r"([$£€₹])\s*([\d,]+(?:\.\d+)?)\s*(?:[-–]\s*[$£€₹]?\s*([\d,]+(?:\.\d+)?))?\s*(?:per\s+|/\s*|an?\s+)(year|annum|hour)\b", text, re.I)
    if explicit and not predicted:
        low = amount(explicit[2].replace(",", ""))
        high = amount((explicit[3] or explicit[2]).replace(",", ""))
        period = "hourly" if explicit[4].lower() == "hour" else "annual"
        if explicit[1] != "$":
            currency = {"£": "GBP", "€": "EUR", "₹": "INR"}[explicit[1]]
    url = str(row.get("redirect_url") or "")
    location = row.get("location") or {}
    area = location.get("area")
    hierarchy = [clean(part) for part in area if isinstance(part, str) and part.strip()] if isinstance(area, list) else []
    return Posting(id="adzuna-" + str(row["id"]), url=url if url.startswith(("http://", "https://")) else "",
        title=clean(row.get("title")), employer=clean((row.get("company") or {}).get("display_name")),
        location=clean(location.get("display_name")), location_area=hierarchy, date=str(row.get("created", ""))[:10],
        text=text, low=low, high=high, currency=currency, period=period, predicted=predicted)


def is_nyc(location):
    return re.sub(r"[^a-z]+", " ", location.lower()).strip() in {
        "nyc", "new york city", "new york city ny", "new york city new york", "new york city usa",
        "new york city us", "new york ny", "new york city united states"}


def fetch_page(client, source, title, scope, days, as_of, page, size=50):
    if source == "nyc":
        if not is_nyc(scope["location"]):
            raise SourceError("The key-free source covers New York City municipal jobs citywide. Choose NYC or configure Adzuna for this location.")
        date_floor = (date.fromisoformat(as_of) - timedelta(days=days-1)).isoformat()
        escaped = re.sub(r"[^A-Z0-9 ']+", " ", title.upper()).strip().replace("'", "''")
        if not escaped:
            raise SourceError("The search title contained no searchable words.")
        clauses = ["posting_type='External'", f"posting_date >= '{date_floor}T00:00:00'",
                   f"posting_date <= '{as_of}T23:59:59'", f"upper(business_title) like '%{escaped}%'"]
        rows = get_page(client, NYC_URL, {"$where": " AND ".join(clauses), "$order": "posting_date DESC, job_id ASC",
                                         "$limit": size, "$offset": (page-1)*size})
        if not isinstance(rows, list):
            raise SourceError("Unexpected NYC Open Data response.")
        return [nyc_row(row) for row in rows if isinstance(row, dict) and row.get("job_id")]
    country = scope["country"].lower()
    if country not in CURRENCIES:
        raise SourceError("Adzuna needs a supported two-letter country for this search.")
    app_id, key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not app_id or not key:
        raise SourceError("Set the Adzuna application ID and key in the private environment.")
    payload = get_page(client, f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}",
                       {"app_id": app_id, "app_key": key, "what": title, "where": provider_locality(scope["location"], country),
                        "max_days_old": days, "results_per_page": size, "sort_by": "date"})
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise SourceError("Unexpected Adzuna response.")
    return [adzuna_row(row, country) for row in payload["results"] if isinstance(row, dict) and row.get("id")]
