import sqlite3
import unittest
from unittest.mock import Mock

from langgraph.checkpoint.sqlite import SqliteSaver

from scout.graph import build_graph, resume, start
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
            out = resume(graph, pending["thread"], "Civil engineering", pending["interrupt_id"])
            self.assertEqual(out["status"], "complete")
            self.assertEqual(len(out["brief"]["run_notes"]["rounds"]), 3)
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(out["brief"]["run_notes"]["rounds"][-1]["days"], 60)
            with self.assertRaises(ValueError):
                resume(graph, pending["thread"], "same answer", pending["interrupt_id"])
