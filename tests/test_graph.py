import sqlite3
import unittest
from unittest.mock import Mock

from langgraph.checkpoint.sqlite import SqliteSaver

from scout.brief import MarketBrief, markdown
from scout.graph import build_graph, config, execute_plan, resume, start
from scout.plan import make_plan
from scout.state import Scope


class GraphTests(unittest.TestCase):
    def test_clarify_then_exhaust_search(self):
        m = Mock()
        m.with_structured_output.return_value.invoke.side_effect = [
            Scope(
                role="Engineer", location="New York City", country="US", questions=["Which discipline?"]
            ),
            Scope(role="Civil Engineer", location="New York City", country="US"),
        ]
        m.bind_tools.return_value.invoke.side_effect = [
            Mock(tool_calls=[{"name": "search_jobs", "args": {"title": t}}])
            for t in ["Civil Engineer", "Engineer", "Civil Engineer"]
        ]
        fetch = Mock(return_value=[])
        with sqlite3.connect(":memory:", check_same_thread=False) as conn:
            graph = build_graph(m, SqliteSaver(conn), fetch)
            pending = start(graph, "Engineer, NYC")
            self.assertEqual(pending["status"], "needs_input")
            fetch.assert_not_called()
            preview = resume(
                graph, pending["thread"], "Civil engineering", pending["interrupt_id"], preview_plan=True
            )
            self.assertEqual(preview["status"], "planned")
            fetch.assert_not_called()
            plan = preview["search_plan"]
            self.assertEqual(graph.get_state(config(pending["thread"])).values["search_plan"], plan)
            out = execute_plan(graph, pending["thread"])
            self.assertEqual(out["status"], "complete")
            self.assertEqual(out["brief"]["run_notes"]["search_plan"], plan)
            self.assertIn("### Search plan", markdown(MarketBrief.model_validate(out["brief"])))
            self.assertEqual(
                [(c.args[2], c.args[4]) for c in fetch.call_args_list],
                [(a["query"], a["days"]) for a in plan["attempts"]],
            )
            self.assertEqual(len(out["brief"]["run_notes"]["rounds"]), 3)
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(out["brief"]["run_notes"]["rounds"][-1]["days"], 60)
            with self.assertRaises(ValueError):
                resume(graph, pending["thread"], "same answer", pending["interrupt_id"])
            self.assertEqual(execute_plan(graph, pending["thread"]), out)
            self.assertEqual(fetch.call_count, 3)

    def test_plan_preserves_explicit_window_and_skips_duplicate_requests(self):
        state = {
            "source": "adzuna",
            "target": 40,
            "as_of": "2026-12-14",
            "scope": Scope(
                role="Civil Engineer", location="Austin, Texas", country="US", work_mode="hybrid", days=7
            ).model_dump(),
        }
        plan = make_plan(state, ["Civil Engineer", "civil engineer", "Engineer"])
        self.assertEqual(plan["scope"], state["scope"])
        self.assertEqual((plan["source"], plan["target"]), ("adzuna", 40))
        self.assertEqual(
            [(a["query"], a["from_date"], a["days"]) for a in plan["attempts"]],
            [("Civil Engineer", "2026-12-08", 7), ("Engineer", "2026-12-08", 7)],
        )

    def test_invalid_tool_plan_never_calls_the_source(self):
        model, fetch = Mock(), Mock()
        model.with_structured_output.return_value.invoke.return_value = Scope(
            role="Nurse", location="NYC", country="US"
        )
        model.bind_tools.return_value.invoke.return_value = Mock(tool_calls=[])
        with sqlite3.connect(":memory:", check_same_thread=False) as conn:
            out = start(build_graph(model, SqliteSaver(conn), fetch), "Nurse, NYC")
        self.assertEqual(out["status"], "error")
        self.assertEqual(model.bind_tools.return_value.invoke.call_count, 2)
        fetch.assert_not_called()
