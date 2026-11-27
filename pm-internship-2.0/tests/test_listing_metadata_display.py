import os
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

os.environ.setdefault("SESSION_SECRET", "listing-metadata-test-secret-is-long-enough")

from app.main import create_app
from app.models import Internship


class ListingMetadataDisplayTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.engine = create_engine(
            f"sqlite:///{Path(self.temp_dir.name) / 'test.db'}",
            connect_args={"check_same_thread": False},
        )
        self.client_context = TestClient(
            create_app(self.engine, "listing-metadata-test-secret-is-long-enough")
        )
        self.client = self.client_context.__enter__()
        with Session(self.engine) as db:
            db.add_all(
                [
                    Internship(
                        title="Imported Research Internship",
                        organization="Example Organization",
                        location="Remote",
                        sector="Research",
                        description="Imported test record.",
                        required_skills="",
                        is_demo=False,
                        source_url="https://example.org/internship",
                        verified_at=date(2026, 11, 4),
                        application_status="uncertain",
                        last_checked_at=datetime(2026, 11, 4, 9, 30, tzinfo=timezone.utc),
                        status_reason="The source page did not provide clear application-status evidence.",
                    ),
                    Internship(
                        title="Open Test Internship",
                        organization="Example Organization",
                        location="Remote",
                        sector="Research",
                        description="Test listing with an explicitly open status.",
                        required_skills="",
                        is_demo=False,
                        source_url="https://example.org/open-internship",
                        verified_at=date(2026, 11, 4),
                        application_status="open",
                    ),
                    Internship(
                        title="Closed Test Internship",
                        organization="Example Organization",
                        location="Remote",
                        sector="Research",
                        description="Test listing with an explicitly closed status.",
                        required_skills="",
                        is_demo=False,
                        source_url="https://example.org/closed-internship",
                        verified_at=date(2026, 11, 4),
                        application_status="closed",
                    ),
                    Internship(
                        title="Community Health Internship",
                        organization="Community Health Lab",
                        location="Pune, India",
                        sector="Health",
                        description="Test listing with a unique location and sector.",
                        required_skills="public health, field methodology",
                        is_demo=False,
                        source_url="https://example.org/community-health",
                        verified_at=date(2026, 11, 5),
                        application_status="uncertain",
                        last_checked_at=datetime(2026, 11, 6, 10, 15, tzinfo=timezone.utc),
                        status_reason="The source page did not provide clear application-status evidence.",
                    ),
                ]
            )
            db.commit()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_imported_listing_shows_source_date_and_uncertain_status(self):
        response = self.client.get("/internships?keyword=Imported+Research")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Imported listing", response.text)
        self.assertIn(
            '<a class="button button-outline" href="https://example.org/internship" target="_blank" rel="noopener noreferrer">View listing',
            response.text,
        )
        self.assertNotIn("View original listing", response.text)
        self.assertIn(
            '<time datetime="2026-11-04">2026-11-04</time>',
            response.text,
        )
        self.assertIn("Last status check:", response.text)
        self.assertIn("2026-11-04T09:30:00", response.text)
        self.assertIn("The source page did not provide clear application-status evidence.", response.text)
        self.assertRegex(
            response.text,
            r"Application status:</strong>\s*<span[^>]*>Availability uncertain</span>",
        )
        self.assertNotIn("Currently open", response.text)
        self.assertNotIn("Open for applications", response.text)

    def test_open_and_closed_statuses_are_displayed_without_changing_their_meaning(self):
        open_response = self.client.get("/internships?keyword=Open+Test+Internship")
        closed_response = self.client.get("/internships?keyword=Closed+Test+Internship")

        self.assertEqual(open_response.status_code, 200)
        self.assertRegex(
            open_response.text,
            r"Application status:</strong>\s*<span[^>]*>Open</span>",
        )
        self.assertEqual(closed_response.status_code, 200)
        self.assertRegex(
            closed_response.text,
            r"Application status:</strong>\s*<span[^>]*>Closed</span>",
        )
        self.assertNotIn("Currently open", closed_response.text)
        self.assertNotIn("Open for applications", closed_response.text)

    def test_demo_listing_remains_labeled_as_demo_without_imported_source_metadata(self):
        response = self.client.get("/internships?keyword=Policy+Research")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Demo opportunity", response.text)
        self.assertIn("Availability uncertain", response.text)
        self.assertNotIn("View original listing", response.text)
        self.assertNotIn("Source last verified:", response.text)

    def test_keyword_route_searches_title_organization_location_sector_and_skills(self):
        cases = (
            ("Community Health Internship", "Community Health Internship"),
            ("Community Health Lab", "Community Health Internship"),
            ("Pune, India", "Community Health Internship"),
            ("Health", "Community Health Internship"),
            ("field methodology", "Community Health Internship"),
        )

        for keyword, expected_title in cases:
            with self.subTest(keyword=keyword):
                response = self.client.get("/internships", params={"keyword": keyword})
                self.assertEqual(response.status_code, 200)
                self.assertIn(expected_title, response.text)
                self.assertIn(f'value="{keyword}"', response.text)

    def test_sector_filter_route_returns_only_matching_sector(self):
        response = self.client.get("/internships", params={"sector": "Health"})

        self.assertEqual(response.status_code, 200)
        self.assertIn("Community Health Internship", response.text)
        self.assertNotIn("Imported Research Internship", response.text)
        self.assertNotIn("Open Test Internship", response.text)

    def test_location_filter_route_returns_only_matching_location(self):
        response = self.client.get("/internships", params={"location": "Pune, India"})

        self.assertEqual(response.status_code, 200)
        self.assertIn("Community Health Internship", response.text)
        self.assertNotIn("Imported Research Internship", response.text)
        self.assertNotIn("Open Test Internship", response.text)

    def test_combined_filters_preserve_listing_status_source_and_verification(self):
        response = self.client.get(
            "/internships",
            params={
                "keyword": "field methodology",
                "sector": "Health",
                "location": "Pune, India",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("Community Health Internship", response.text)
        self.assertIn(
            'href="https://example.org/community-health" target="_blank" rel="noopener noreferrer"',
            response.text,
        )
        self.assertIn('<time datetime="2026-11-05">2026-11-05</time>', response.text)
        self.assertIn("Availability uncertain", response.text)
        self.assertIn("The source page did not provide clear application-status evidence.", response.text)
        self.assertNotIn("Imported Research Internship", response.text)

    def test_no_result_search_shows_helpful_empty_state_and_clear_link(self):
        response = self.client.get("/internships", params={"keyword": "no matching internship"})

        self.assertEqual(response.status_code, 200)
        self.assertIn("No listings match those filters.", response.text)
        self.assertIn("Try a broader keyword or clear your filters", response.text)
        self.assertIn('href="/internships"', response.text)


if __name__ == "__main__":
    unittest.main()
