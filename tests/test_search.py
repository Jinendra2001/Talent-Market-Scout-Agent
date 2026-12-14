import unittest
from unittest.mock import Mock

import httpx

from scout.plan import make_plan
from scout.search import collect, make_jobs_tool, relevant, search_node
from scout.sources import SourceError, adzuna_row, fetch_page, get_page, nyc_row


def row(i, title="Civil Engineer"):
    return nyc_row({"job_id": str(i), "business_title": title, "posting_date": "2026-12-10",
                    "agency": "City Agency", "work_location": "NYC", "job_description": f"Design role {i}"})


def request():
    return {"target": 30, "source": "nyc", "as_of": "2026-12-14",
            "scope": {"role": "Civil Engineer", "location": "New York City", "country": "US"}}


class SearchTests(unittest.TestCase):
    def test_adzuna_city_and_state_use_the_location_hierarchy(self):
        def posting(job_id, city, county, state):
            return adzuna_row({
                "id": job_id, "title": "Civil Engineer", "created": "2026-12-10",
                "location": {"display_name": f"{city}, {county}", "area": ["US", state, county, city]},
            }, "us")

        austin = posting("a", "Austin", "Travis County", "Texas")
        other_state = posting("b", "Austin", "Mower County", "Minnesota")
        named_county = posting("c", "Bellville", "Austin County", "Texas")
        for location in ("Austin", "Austin, Texas", "Austin, TX", "Austin TX, U.S."):
            with self.subTest(location=location):
                scope = dict(request()["scope"], location=location)
                self.assertTrue(relevant(austin, scope, "adzuna", "2026-12-14", 30))
                if location != "Austin":
                    self.assertFalse(relevant(other_state, scope, "adzuna", "2026-12-14", 30))
                self.assertFalse(relevant(named_county, scope, "adzuna", "2026-12-14", 30))
        self.assertEqual(austin["location"], "Austin, Travis County")
        self.assertEqual(austin["location_area"], ["US", "Texas", "Travis County", "Austin"])

    def test_location_evidence_without_a_hierarchy_and_outside_the_us(self):
        ad = adzuna_row({"id": 1, "title": "Civil Engineer", "created": "2026-12-10",
                         "location": {"display_name": "Austin, TX"}}, "us")
        ad.pop("location_area", None)  # Older checkpoints have the display label only.
        scope = dict(request()["scope"], location="Austin, Texas")
        self.assertTrue(relevant(ad, scope, "adzuna", "2026-12-14", 30))
        self.assertFalse(relevant(dict(ad, location="Austin, Travis County"), scope, "adzuna", "2026-12-14", 30))
        bengaluru = dict(ad, location="Bangalore, Karnataka", location_area=["India", "Karnataka", "Bangalore"])
        self.assertTrue(relevant(bengaluru, dict(scope, country="IN", location="Bengaluru, India"),
                                 "adzuna", "2026-12-14", 30))

    def test_relevance_dedup_and_audit_counts(self):
        good = row(1)
        ads = [good, dict(good, id="another-id"), row(2, "Software Engineer"), row(3)]
        kept, record = collect("Engineer", request(), 30, fetch=lambda *a: ads)
        self.assertEqual((len(kept), record["duplicates"], record["rejected"]), (2, 1, 1))

    def test_failed_api_is_an_error_and_empty_result_can_broaden(self):
        state = request()
        state["search_plan"] = make_plan(state, ["Civil Engineer", "Engineer"])
        with self.subTest("unreachable"):
            out = search_node(make_jobs_tool(Mock(side_effect=SourceError("source offline"))))(state)
            self.assertEqual(out["status"], "error")
            self.assertEqual(out["rounds"][0]["pages"], 0)
        out = search_node(make_jobs_tool(lambda *a: []))(state)
        self.assertEqual(out["status"], "broaden")
        self.assertEqual(out["rounds"][0]["pages"], 1)

    def test_partial_pages_survive_timeout(self):
        pages = Mock(side_effect=[[row(i) for i in range(50)], SourceError("timeout")])
        state = dict(request(), target=80)
        ads, record = collect("Civil Engineer", state, 30, pages)
        self.assertEqual((len(ads), record["pages"], record["issue"]), (50, 1, "timeout"))

    def test_location_and_prediction(self):
        with self.assertRaises(SourceError):
            fetch_page(None, "nyc", "Engineer", {"location": "Austin"}, 30, "2026-12-14", 1)
        ad = adzuna_row({"id": "77", "salary_is_predicted": "1", "salary_min": 50000}, "gb")
        self.assertTrue(ad["predicted"])

    def test_rate_limit_stops_at_long_retry_after(self):
        with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429, headers={"Retry-After": "60"}))) as client:
            with self.assertRaisesRegex(SourceError, "429"):
                get_page(client, "https://example.com", {})
