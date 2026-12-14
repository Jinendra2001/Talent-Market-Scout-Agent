from contextlib import closing, contextmanager
import os
import re
import sqlite3
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from langgraph.checkpoint.sqlite import SqliteSaver

from scout.graph import build_graph
from scout.state import Scope
from scout.web import app


class WebTests(unittest.TestCase):
    def test_health_and_asset(self):
        with TestClient(app) as client:
            self.assertEqual(client.get("/healthz").json(), {"status": "ok"})
            home = client.get("/")
            self.assertEqual(home.headers["cache-control"], "no-cache")
            self.assertIn('id="clarify"', home.text)
            assets = re.findall(r'(?:href|src)="(/assets/[^"]+)"', home.text)
            self.assertTrue(assets)
            for asset in [*assets, "/assets/brief.js"]:
                with self.subTest(asset=asset):
                    response = client.get(asset)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers["cache-control"], "no-cache")
                    cached = client.get(asset, headers={"If-None-Match": response.headers["etag"]})
                    self.assertEqual(cached.status_code, 304)

    def test_saved_mode_disables_live_api(self):
        with patch.dict(os.environ, {"SCOUT_MODE": "samples"}), TestClient(app) as client:
            self.assertFalse(client.get("/api/config").json()["live"])
            self.assertEqual(
                client.post("/api/runs", json={"request": "Civil Engineer, NYC"}).status_code, 503
            )

    def test_pause_shape_and_input_validation(self):
        fake = Mock()

        @contextmanager
        def slot():
            yield fake

        with (
            patch("scout.web.run_slot", slot),
            patch(
                "scout.web.start",
                return_value={
                    "thread": "example",
                    "status": "needs_input",
                    "questions": ["Which discipline?"],
                    "interrupt_id": "abc",
                },
            ),
            TestClient(app) as client,
        ):
            self.assertEqual(
                client.post("/api/runs", json={"request": "Engineer, NYC"}).json()["interrupt_id"], "abc"
            )
            self.assertEqual(client.post("/api/runs", json={"request": ""}).status_code, 422)

    def test_preview_before_fetch_and_default_api_compatibility(self):
        model, fetch = Mock(), Mock(return_value=[])
        model.with_structured_output.return_value.invoke.return_value = Scope(
            role="Civil Engineer", location="Austin, Texas", country="US"
        )
        model.bind_tools.return_value.invoke.return_value = Mock(
            tool_calls=[
                {"name": "search_jobs", "args": {"title": "Civil Engineer"}},
                {"name": "search_jobs", "args": {"title": "Engineer"}},
            ]
        )
        with closing(sqlite3.connect(":memory:", check_same_thread=False)) as conn:
            graph = build_graph(model, SqliteSaver(conn), fetch)

            @contextmanager
            def slot():
                yield graph

            with patch("scout.web.run_slot", slot), TestClient(app) as client:
                # All fetching is intercepted by the injected provider.
                with patch.dict(os.environ, {"ADZUNA_APP_ID": "fixture", "ADZUNA_APP_KEY": "fixture"}):
                    body = {"request": "Civil Engineer, Austin, Texas", "source": "adzuna"}
                    planned = client.post("/api/runs?preview_plan=true", json=body).json()
                    self.assertEqual(planned["status"], "planned")
                    fetch.assert_not_called()
                    path = "/api/runs/" + planned["thread"] + "/execute"
                    final = client.post(path).json()
                    self.assertEqual(final["brief"]["run_notes"]["search_plan"], planned["search_plan"])
                    self.assertEqual(fetch.call_count, 3)
                    self.assertEqual(client.post(path).json(), final)
                    self.assertEqual(fetch.call_count, 3)
                    self.assertEqual(client.post("/api/runs", json=body).json()["status"], "complete")
