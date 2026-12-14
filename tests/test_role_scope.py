import sqlite3
import unittest
from contextlib import closing
from unittest.mock import Mock

from langgraph.checkpoint.sqlite import SqliteSaver

from scout.analysis import SkillBatch
from scout.brief import MarketBrief, markdown
from scout.graph import build_graph, execute_plan, resume, start
from scout.location import provider_locality
from scout.roles import CLOUD_ROLES, select_roles
from scout.search import collect, relevant
from scout.state import RoleGroup, Scope


def new_delhi(role, **extra):
    return Scope(role=role, location="New Delhi, IN", country="IN", **extra)


def posting(key, title, text="Build applications", amount=100):
    return dict(id=key, title=title, text=text, employer="Example Employer", location="New Delhi",
                location_area=["India", "Delhi", "New Delhi"], url="", date="2026-12-14",
                low=amount, high=amount, currency="INR", period="annual", predicted=False)


class RoleScopeTests(unittest.TestCase):
    def test_full_first_group_does_not_end_pagination_for_the_next_role(self):
        scope = {"role": "Cloud Developer / DevOps Engineer", "location": "New Delhi, IN", "country": "IN",
                 "role_groups": [g.model_dump() for g in CLOUD_ROLES[:2]]}
        state = {"scope": scope, "target": 1, "as_of": "2026-12-14", "source": "adzuna",
                 "postings": {"earlier": posting("earlier", "Cloud Developer")}}
        pages = Mock(side_effect=[
            [posting(str(i), "Cloud Developer") for i in range(50)],
            [posting("infra", "DevOps Engineer", "Manage Azure deployments")],
        ])
        ads, audit = collect("DevOps Engineer", state, 30, pages)
        self.assertEqual(set(ads), {"earlier", "infra"})
        self.assertEqual((audit["pages"], audit["rejected"]), (2, 50))

    def test_persisted_choices_cover_every_role_before_stopping_and_keep_pay_separate(self):
        model = Mock()
        model.with_structured_output.return_value.invoke.side_effect = [
            new_delhi("Developer"), new_delhi("Cloud Developer", days=7),
            SkillBatch(ads=[]), SkillBatch(ads=[]),
        ]
        # A planner that suggests one title cannot drop the recruiter's other selected groups.
        model.bind_tools.return_value.invoke.return_value = Mock(
            tool_calls=[{"name": "search_jobs", "args": {"title": "Cloud Developer"}}]
        )
        devs = [posting(str(i), "AWS Developer", f"Build application {i}", 100 + i) for i in range(5)]
        ads = {
            "Cloud Developer": devs,
            "DevOps Engineer": [devs[0], posting("infra", "DevOps Engineer", "Maintain AWS infrastructure", 350),
                                posting("onprem", "DevOps Engineer", "Maintain on-premises hardware")],
            "Cloud Architect": [posting("arch", "Cloud Solutions Architect", amount=900)],
        }
        def fetch(client, source, title, scope, days, as_of, page):
            return [dict(row, date=as_of) for row in ads[title]]

        source = Mock(side_effect=fetch)
        with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
            saver = SqliteSaver(db)
            graph = build_graph(model, saver, source)
            first = start(graph, "dev, New Delhi", "adzuna", target=1, preview_plan=True)
            self.assertNotIn("role_choices", first)
            thread = first["thread"]
            pick = resume(graph, thread, "cloud", first["interrupt_id"], preview_plan=True)
            self.assertEqual(pick["role_choices"], list(ads))
            graph = build_graph(model, saver, source)
            with self.assertRaisesRegex(ValueError, "offered roles"):
                resume(graph, thread, "4", pick["interrupt_id"], preview_plan=True)
            preview = resume(graph, thread, "all", pick["interrupt_id"], preview_plan=True)
            plan = preview["search_plan"]
            self.assertEqual([(a["query"], a["days"]) for a in plan["attempts"]], [(q, 7) for q in ads])
            source.assert_not_called()
            result = execute_plan(graph, thread)
            self.assertEqual([c.args[2] for c in source.call_args_list], list(ads))
            brief = MarketBrief.model_validate(result["brief"])
            groups = brief.pay["by_role"]
            self.assertEqual([len(g["posting_ids"]) for g in groups.values()], [5, 1, 1])
            self.assertEqual([g["median"] for g in groups.values()], [102, 350, 900])
            self.assertEqual(groups["Cloud Developer"]["band"], [101, 103])
            self.assertIsNone(groups["Cloud Architect"]["band"])
            self.assertIsNone(brief.pay["median"])
            self.assertIsNone(brief.recommendations.salary_band)
            self.assertEqual(len(brief.sources), 7)
            self.assertIn("### Pay by role", markdown(brief))
            self.assertEqual(brief.run_notes["exchanges"][-1]["answer"], ", ".join(ads))
            self.assertEqual(execute_plan(graph, thread), result)
            self.assertEqual(source.call_count, 3)

    def test_exact_role_counteracts_a_model_guess_and_keeps_adjacent_roles_out(self):
        model, fetch = Mock(), Mock()
        model.with_structured_output.return_value.invoke.return_value = new_delhi(
            "Developer", role_options=CLOUD_ROLES
        )
        model.bind_tools.return_value.invoke.return_value = Mock(
            tool_calls=[{"name": "search_jobs", "args": {"title": "Cloud Architect"}}]
        )
        with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
            graph = build_graph(model, SqliteSaver(db), fetch)
            plan = start(graph, "Cloud Developer, New Delhi", "adzuna", preview_plan=True)["search_plan"]
        scope = plan["scope"]
        self.assertEqual(scope["role"], "Cloud Developer")
        queries = [a["query"] for a in plan["attempts"]]
        self.assertIn("AWS Developer", queries)
        self.assertNotIn("Cloud Architect", queries)
        self.assertEqual(provider_locality(scope["location"], scope["country"]), "New Delhi")
        for title, expected in [("AWS Developer", True), ("Cloud Application Developer", True),
                                ("DevOps Engineer", False), ("Cloud Architect", False), ("Developer", False)]:
            with self.subTest(title=title):
                self.assertEqual(relevant(posting("a", title), scope, "adzuna", "2026-12-14", 30), expected)
        elsewhere = dict(posting("b", "AWS Developer"), location="Mumbai", location_area=["India", "Mumbai"])
        self.assertFalse(relevant(elsewhere, scope, "adzuna", "2026-12-14", 30))
        fetch.assert_not_called()

    def test_model_can_offer_other_fields_and_the_recruiter_can_select_a_subset(self):
        model, fetch = Mock(), Mock()
        options = [RoleGroup(title=t) for t in ("Clinical Data Analyst", "Healthcare Financial Analyst", "Health Policy Analyst")]
        model.with_structured_output.return_value.invoke.side_effect = [
            new_delhi("Analyst"), new_delhi("Healthcare Analyst", role_options=options)
        ]
        model.bind_tools.return_value.invoke.return_value = Mock(
            tool_calls=[{"name": "search_jobs", "args": {"title": "Healthcare Financial Analyst"}}]
        )
        with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
            graph = build_graph(model, SqliteSaver(db), fetch)
            first = start(graph, "Analyst, New Delhi", "adzuna", preview_plan=True)
            pick = resume(graph, first["thread"], "healthcare", first["interrupt_id"], preview_plan=True)
            self.assertEqual(pick["role_choices"], [g.title for g in options])
            chosen = resume(graph, first["thread"], "1,3", pick["interrupt_id"], preview_plan=True)
            queries = [a["query"] for a in chosen["search_plan"]["attempts"]]
            self.assertEqual(queries[:2], [options[0].title, options[2].title])
            self.assertNotIn(options[1].title, queries)
            self.assertEqual(select_roles(["Director, Finance", "Controller"], "Director, Finance\nController"),
                             ["Director, Finance", "Controller"])
            fetch.assert_not_called()
