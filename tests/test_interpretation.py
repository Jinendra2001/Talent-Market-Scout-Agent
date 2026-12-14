import unittest
from unittest.mock import Mock

from scout.interpretation import Interpretation, MarketReading, interpret
from scout.web import HiringRequest
from scout.brief import Insight
from pydantic import ValidationError


class InterpretationTests(unittest.TestCase):
    def test_references_are_checked_per_analysis_dimension(self):
        metrics = {"ids": ["a", "b"], "pay": {"disclosed_ids": ["a"]}, "skills": {"Python": ["b"]}}
        findings = [Insight(finding=text, confidence="Low", supporting_count=1, denominator=2, evidence_ids=[key])
                    for text, key in [("Observed 2 distinct postings.", "a"), ("Pay disclosed in 1 posting.", "a"), ("Python appeared in 1 posting.", "b")]]
        rows = [MarketReading(dimension=name, finding_numbers=[i], action="Review the source.")
                for i, name in enumerate(("Demand", "Compensation", "Skills"))]
        model = Mock()
        model.with_structured_output.return_value.invoke.return_value = Interpretation(readings=rows)
        result, method = interpret(model, {}, metrics, findings, [])
        self.assertEqual(len(result), 3)
        self.assertTrue(method.startswith("AI"))
        rows[1].finding_numbers = [2]
        fallback = [{"explanation": "Pay data is limited."}]
        result, method = interpret(model, {}, metrics, findings, fallback)
        self.assertEqual(result, fallback)
        self.assertIn("unavailable", method)

    def test_web_fields_are_validated_before_the_agent_runs(self):
        for role, location in [("", "Delhi"), ("Developer", " "), ("123", "Delhi"), ("Developer", "!!!")]:
            with self.subTest(role=role, location=location), self.assertRaises(ValidationError):
                HiringRequest(request="ignored", role=role, location=location, source="adzuna")
        request = HiringRequest(request="ignored", role=" Developer ", location=" New Delhi ", source="adzuna")
        self.assertEqual(request.request, "Developer, New Delhi")
        self.assertEqual(HiringRequest(request="Engineer, NYC").source, "nyc")
