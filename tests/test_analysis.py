import unittest
from unittest.mock import Mock

from scout.analysis import AdSkills, SkillBatch, calculate, extract
from scout.brief import EditorialChoice, MarketBrief, make_brief, markdown
from tests.test_search import request, row


class AnalysisTests(unittest.TestCase):
    def test_201_ads_batch_and_evidence(self):
        ads = {
            ad["id"]: dict(ad, text="Use Postgres and PostgreSQL for project work.")
            for ad in (row(i) for i in range(201))
        }
        seen = []

        def run(prompt):
            import json

            batch = json.loads(prompt[1].content)
            self.assertLessEqual(len(batch), 5)
            seen.extend(a["id"] for a in batch)
            return SkillBatch(
                ads=[
                    AdSkills(id=a["id"], skills=["Postgres", "PostgreSQL", "invented skill"])
                    for a in batch
                ]
            )

        model = Mock()
        model.with_structured_output.return_value.invoke.side_effect = run
        state = dict(request(), postings=ads)
        results = extract(state, model)
        self.assertEqual(set(seen), set(ads))
        self.assertEqual(len(seen), 201)
        self.assertEqual(len(calculate(state | results)["skills"]["PostgreSQL"]), 201)
        self.assertNotIn("invented skill", results["facts"]["nyc-0"])

    def test_salary_percentiles_and_missing_data(self):
        ads = {
            str(i): dict(row(i), low=10.0 * i, high=10.0 * i, period="annual", currency="USD")
            for i in range(1, 6)
        }
        ads["hourly"] = dict(row(7), low=10, high=30, period="hourly")
        ads["predicted"] = dict(row(8), low=1e6, high=1e6, period="annual", predicted=True)
        ads["one-sided"] = dict(row(9), low=30, high=None, period="annual")
        state = request() | {"postings": ads, "request": "Civil Engineer, NYC"}
        metrics = calculate(state)
        self.assertEqual((metrics["pay"]["median"], metrics["pay"]["band"]), (30, [20, 40]))
        self.assertEqual(len(metrics["pay"]["disclosed_ids"]), 7)
        model = Mock()
        model.with_structured_output.return_value.invoke.return_value = EditorialChoice(
            title="Civil Engineer", lead_skills=[]
        )
        brief = make_brief(state, metrics, model)
        self.assertEqual(MarketBrief.model_validate_json(brief.model_dump_json()), brief)
        self.assertIn("USD 20–40", markdown(brief))
        self.assertEqual(brief.pay["disclosure_percent"], 87.5)

    def test_empty_search(self):
        state = request() | {"request": "Civil Engineer, NYC", "postings": {}}
        brief = make_brief(state, calculate(state), None)
        self.assertIsNone(brief.recommendations.salary_band)
        self.assertEqual(brief.outlook.basis, "planning assumption")
        self.assertIsNone(brief.pay["disclosure_percent"])
