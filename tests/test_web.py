from contextlib import contextmanager
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from scout.web import app


class WebTests(unittest.TestCase):
    def test_health_and_asset(self):
        with TestClient(app) as client:
            self.assertEqual(client.get("/healthz").json(), {"status": "ok"})
            self.assertIn('id="clarify"', client.get("/").text)
            self.assertEqual(client.get("/assets/app.js").status_code, 200)

    def test_saved_mode_disables_live_api(self):
        with patch.dict(os.environ, {"SCOUT_MODE": "samples"}), TestClient(app) as client:
            self.assertFalse(client.get("/api/config").json()["live"])
            self.assertEqual(
                client.post("/api/runs", json={"request": "Civil Engineer, NYC"}).status_code, 503
            )

    def test_pause_shape_and_input_validation(self):
        from unittest.mock import Mock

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
