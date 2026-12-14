import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph
from langgraph.types import Command

from scout.intake import add_intake
from scout.state import Scope, ScoutState


def scope(role, location, questions=()):
    return Scope(role=role, location=location, country="US", questions=list(questions))


def app(connection, replies):
    model = Mock()
    model.with_structured_output.return_value.invoke.side_effect = replies
    graph = StateGraph(ScoutState)
    add_intake(graph, model, END)
    return graph.compile(checkpointer=SqliteSaver(connection))


class IntakeTests(unittest.TestCase):
    def test_explicit_city_prevents_optional_questions_and_invented_filters(self):
        with sqlite3.connect(":memory:", check_same_thread=False) as conn:
            reply = scope(
                "Civil Engineer",
                "New York City",
                ["What is your work location?", "What is your work date range?"],
            )
            reply.seniority, reply.work_mode = "Yes", "remote"
            graph = app(conn, [reply])
            result = graph.invoke(
                {"request": "Civil Engineer, NYC"}, {"configurable": {"thread_id": "filters"}}
            )
            self.assertEqual(result["status"], "ready")
            self.assertEqual((result["scope"]["seniority"], result["scope"]["work_mode"]), ("", "any"))

    def test_literal_human_role_survives_a_generic_model_reply(self):
        with sqlite3.connect(":memory:", check_same_thread=False) as conn:
            graph = app(
                conn,
                [
                    scope("Engineer", "NYC", ["Which discipline?"]),
                    scope("Engineer", "NYC", ["Which discipline?"]),
                ],
            )
            cfg = {"configurable": {"thread_id": "literal"}}
            graph.invoke({"request": "Engineer, NYC"}, cfg)
            result = graph.invoke(Command(resume="Civil engineer in New York City, citywide."), cfg)
            self.assertEqual(result["scope"]["role"], "Civil Engineer")
            self.assertEqual(result["questions"], [])

    def test_named_occupation_does_not_require_extra_specialisation(self):
        with sqlite3.connect(":memory:", check_same_thread=False) as conn:
            graph = app(
                conn,
                [
                    scope(
                        "Project Manager",
                        "NYC",
                        ["What specific discipline within Project Manager roles?"],
                    )
                ],
            )
            result = graph.invoke(
                {"request": "Project Manager, NYC"}, {"configurable": {"thread_id": "specific"}}
            )
            self.assertEqual(result["status"], "ready")

    def test_clear_request(self):
        with sqlite3.connect(":memory:", check_same_thread=False) as conn:
            graph = app(conn, [scope("Civil Engineer", "New York City")])
            out = graph.invoke(
                {"request": "Civil Engineer, NYC"}, {"configurable": {"thread_id": "clear"}}
            )
            self.assertEqual(out["status"], "ready")

    def test_restart_and_vague_answer(self):
        cfg = {"configurable": {"thread_id": "same-thread"}}
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "runs.db"
            with closing(sqlite3.connect(file, check_same_thread=False)) as conn:
                graph = app(conn, [scope("Engineer", "NYC", ["Which discipline?"])])
                first = graph.invoke({"request": "Engineer, NYC"}, cfg)
                self.assertTrue(first["__interrupt__"])
            with closing(sqlite3.connect(file, check_same_thread=False)) as conn:
                graph = app(
                    conn,
                    [
                        scope("Engineer", "NYC", ["Civil or software engineering?"]),
                        scope("Civil Engineer", "NYC"),
                    ],
                )
                pending = graph.invoke(Command(resume="Engineering"), cfg)
                self.assertTrue(pending["__interrupt__"])
                result = graph.invoke(Command(resume="Civil engineering"), cfg)
                self.assertEqual(result["status"], "ready")
                self.assertEqual(len(result["exchanges"]), 2)
