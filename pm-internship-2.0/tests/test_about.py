import os
import unittest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

os.environ.setdefault("SESSION_SECRET", "about-page-test-secret-long-enough-for-tests")

from app.main import create_app


class AboutPageTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.client_context = TestClient(
            create_app(self.engine, "about-page-test-secret-long-enough-for-tests")
        )
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.engine.dispose()

    def test_about_route_renders_project_sections_and_actual_technology(self):
        response = self.client.get("/about")

        self.assertEqual(response.status_code, 200)
        for expected in (
            "The problem",
            "Proposed solution",
            "Key platform features",
            "How it works",
            "Technology",
            "Academic prototype disclaimer",
            "PyMuPDF",
            "Tesseract OCR",
            "Deterministic Python rules",
        ):
            self.assertIn(expected, response.text)
        self.assertIn('href="/about" aria-current="page"', response.text)
        self.assertNotIn("Gemini API powers", response.text)

    def test_about_navigation_uses_dedicated_route_and_active_state(self):
        home = self.client.get("/")
        about = self.client.get("/about")

        self.assertEqual(home.status_code, 200)
        self.assertIn('href="/about">About</a>', home.text)
        self.assertEqual(about.status_code, 200)
        self.assertIn('href="/about" aria-current="page">About</a>', about.text)


if __name__ == "__main__":
    unittest.main()