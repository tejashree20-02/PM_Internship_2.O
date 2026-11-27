import os
import math
import unittest
from datetime import datetime
from email.message import Message
import socket
import threading
import time
from unittest.mock import patch
from urllib.error import URLError

from sqlalchemy import create_engine, select
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, ensure_internship_status_check_schema
from app.models import Internship
from app import status_checker
from app.status_checker import (
    DNS_RESOLUTION_TIMEOUT_SECONDS,
    USER_AGENT,
    _acquire_run_lock,
    _fetch_page,
    _release_run_lock,
    _renew_run_lock,
    assess_application_status,
    check_application_statuses,
    configured_max_listings,
)


class _FakeResponse:
    def __init__(
        self,
        content: str | bytes,
        content_type: str = "text/html; charset=utf-8",
        status: int = 200,
    ):
        self.status = status
        self.payload = content.encode("utf-8") if isinstance(content, str) else content
        self.offset = 0
        self.headers = Message()
        self.headers["Content-Type"] = content_type

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self, limit: int) -> bytes:
        chunk = self.payload[self.offset : self.offset + limit]
        self.offset += len(chunk)
        return chunk


class InternshipStatusCheckerTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        ensure_internship_status_check_schema(self.engine)
        self.database_sessions = sessionmaker(
            bind=self.engine,
            autoflush=False,
            autocommit=False,
        )
        with self.database_sessions() as db:
            db.add(
                Internship(
                    id=42,
                    title="Status Test Internship",
                    organization="Example Organization",
                    location="Remote",
                    sector="Technology",
                    description="Test listing.",
                    required_skills="",
                    source_url="https://example.org/careers/internship",
                    is_demo=False,
                )
            )
            db.commit()

    def tearDown(self):
        self.engine.dispose()

    def check_mocked_page(self, page: str):
        public_dns = [(None, None, None, None, ("93.184.216.34", 443))]
        with (
            patch("app.status_checker.socket.getaddrinfo", return_value=public_dns),
            patch(
                "app.status_checker._open_request",
                return_value=_FakeResponse(page),
            ) as request,
        ):
            result = check_application_statuses(self.database_sessions, request_delay=0)

        with self.database_sessions() as db:
            record = db.scalar(select(Internship).where(Internship.id == 42))
            return result, record, request

    def test_explicit_open_signal_sets_open_and_records_reason_and_time(self):
        result, record, request = self.check_mocked_page(
            "<html><body><p>Applications are open. Apply now.</p></body></html>"
        )

        self.assertEqual(result.checked, 1)
        self.assertEqual(record.application_status, "open")
        self.assertIn("explicit open-application signal", record.status_reason)
        self.assertIsNotNone(record.last_checked_at)
        request_argument = request.call_args.args[0]
        self.assertEqual(request_argument.get_header("User-agent"), USER_AGENT)

    def test_explicit_closed_signal_sets_closed(self):
        _, record, _ = self.check_mocked_page(
            "<html><body><p>Applications are closed.</p></body></html>"
        )

        self.assertEqual(record.application_status, "closed")
        self.assertIn("explicit closed", record.status_reason)
        self.assertIsNotNone(record.last_checked_at)

    def test_reachable_page_without_status_evidence_remains_uncertain(self):
        _, record, _ = self.check_mocked_page(
            "<html><body><p>Welcome to our careers page.</p></body></html>"
        )

        self.assertEqual(record.application_status, "uncertain")
        self.assertIn("did not provide clear", record.status_reason)

    def test_unreachable_source_is_uncertain_and_recorded(self):
        public_dns = [(None, None, None, None, ("93.184.216.34", 443))]
        with (
            patch("app.status_checker.socket.getaddrinfo", return_value=public_dns),
            patch(
                "app.status_checker._open_request",
                side_effect=URLError("offline"),
            ),
        ):
            result = check_application_statuses(self.database_sessions, request_delay=0)

        with self.database_sessions() as db:
            record = db.get(Internship, 42)
        self.assertEqual(result.checked, 1)
        self.assertEqual(record.application_status, "uncertain")
        self.assertEqual(record.status_reason, "Source page could not be reached.")
        self.assertIsNotNone(record.last_checked_at)

    def test_past_application_deadline_sets_closed(self):
        _, record, _ = self.check_mocked_page(
            "<html><body><p>Application deadline: 2020-01-15</p></body></html>"
        )

        self.assertEqual(record.application_status, "closed")
        self.assertIn("deadline passed on 2020-01-15", record.status_reason)

    def test_conflicting_open_and_closed_signals_remain_uncertain(self):
        _, record, _ = self.check_mocked_page(
            "<html><body><p>Applications are open.</p>"
            "<p>Applications are closed.</p></body></html>"
        )

        self.assertEqual(record.application_status, "uncertain")
        self.assertIn("Conflicting open and closed", record.status_reason)

    def test_multiple_application_deadlines_remain_uncertain(self):
        _, record, _ = self.check_mocked_page(
            "<html><body><p>Application deadline: 2020-01-15, "
            "updated to 2027-01-15.</p></body></html>"
        )

        self.assertEqual(record.application_status, "uncertain")
        self.assertIn("deadline is ambiguous", record.status_reason)

    def test_status_text_inside_scripts_is_not_treated_as_evidence(self):
        public_dns = [(None, None, None, None, ("93.184.216.34", 443))]
        with (
            patch("app.status_checker.socket.getaddrinfo", return_value=public_dns),
            patch(
                "app.status_checker._open_request",
                return_value=_FakeResponse(
                    "<html><script>Applications are open</script>"
                    "<body>Careers portal</body></html>"
                ),
            ),
        ):
            page_text, error = _fetch_page("https://example.org/careers/internship")

        self.assertIsNone(error)
        assessment = assess_application_status(
            page_text or "", today=datetime(2026, 11, 4).date()
        )
        self.assertEqual(assessment.status, "uncertain")

    def test_database_lock_contention_returns_busy(self):
        owner_token = "another-process-owner"
        self.assertTrue(_acquire_run_lock(self.database_sessions, owner_token))
        try:
            result = check_application_statuses(self.database_sessions, request_delay=0)
        finally:
            _release_run_lock(self.database_sessions, owner_token)

        self.assertTrue(result.busy)
        self.assertEqual(result.checked, 0)

    def test_lock_renewal_covers_a_long_request_delay(self):
        owner_token = "long-delay-owner"
        with patch("app.status_checker.time.time", return_value=1000):
            self.assertTrue(_acquire_run_lock(self.database_sessions, owner_token))
            _renew_run_lock(self.database_sessions, owner_token, minimum_lease_seconds=180)
            with self.database_sessions() as db:
                lease_until = db.execute(
                    text("SELECT lease_until FROM internship_status_check_lock WHERE id = 1")
                ).scalar_one()
            self.assertFalse(_acquire_run_lock(self.database_sessions, "contender"))
            _release_run_lock(self.database_sessions, owner_token)

        self.assertEqual(lease_until, 1180)

    def test_concurrent_in_process_run_returns_busy(self):
        request_started = threading.Event()
        continue_request = threading.Event()
        first_result = []

        def delayed_fetch(source_url):
            request_started.set()
            continue_request.wait(timeout=2)
            return "Applications are open", None

        def run_first_check():
            first_result.append(
                check_application_statuses(self.database_sessions, request_delay=0)
            )

        with patch("app.status_checker._fetch_page", side_effect=delayed_fetch):
            worker = threading.Thread(target=run_first_check)
            worker.start()
            self.assertTrue(request_started.wait(timeout=1))
            second_result = check_application_statuses(self.database_sessions, request_delay=0)
            continue_request.set()
            worker.join(timeout=2)

        self.assertFalse(worker.is_alive())
        self.assertTrue(second_result.busy)
        self.assertEqual(len(first_result), 1)
        self.assertFalse(first_result[0].busy)
        self.assertEqual(first_result[0].checked, 1)

    def test_repeated_check_is_idempotent_for_listing_rows(self):
        first_result, first_record, _ = self.check_mocked_page("Applications are open.")
        second_result, second_record, _ = self.check_mocked_page("Applications are open.")

        with self.database_sessions() as db:
            record_count = len(db.scalars(select(Internship)).all())

        self.assertEqual(first_result.checked, 1)
        self.assertEqual(second_result.checked, 1)
        self.assertEqual(record_count, 1)
        self.assertEqual(first_record.application_status, second_record.application_status)
        self.assertEqual(first_record.status_reason, second_record.status_reason)

    def test_per_run_listing_cap_is_enforced(self):
        with self.database_sessions() as db:
            for listing_id in (43, 44):
                db.add(
                    Internship(
                        id=listing_id,
                        title=f"Status Test {listing_id}",
                        organization="Example Organization",
                        location="Remote",
                        sector="Technology",
                        description="Test listing.",
                        required_skills="",
                        source_url=f"https://example.org/careers/{listing_id}",
                        is_demo=False,
                    )
                )
            db.commit()

        requested_urls = []

        def mocked_fetch(source_url):
            requested_urls.append(source_url)
            return "Applications are open", None

        with patch("app.status_checker._fetch_page", side_effect=mocked_fetch):
            result = check_application_statuses(
                self.database_sessions,
                request_delay=0,
                max_listings=2,
            )

        self.assertEqual(result.checked, 2)
        self.assertEqual(len(requested_urls), 2)
        with self.database_sessions() as db:
            unchecked = db.get(Internship, 44)
            self.assertIsNone(unchecked.last_checked_at)

    def test_http_timeout_never_marks_listing_open(self):
        public_dns = [(None, None, None, None, ("93.184.216.34", 443))]
        with (
            patch("app.status_checker.socket.getaddrinfo", return_value=public_dns),
            patch("app.status_checker._open_request", side_effect=socket.timeout),
        ):
            page_text, error = _fetch_page("https://example.org/careers/internship")

        self.assertIsNone(page_text)
        self.assertEqual(error, "Source request timed out.")
        assessment = assess_application_status(page_text or "")
        self.assertEqual(assessment.status, "uncertain")

    def test_redirect_invalid_content_type_oversize_and_http_error_are_rejected(self):
        public_dns = [(None, None, None, None, ("93.184.216.34", 443))]
        cases = [
            (_FakeResponse("Applications are open", status=302), "redirected"),
            (_FakeResponse("Applications are open", "application/pdf"), "did not return an HTML page"),
            (_FakeResponse("Applications are open", status=503), "HTTP 503"),
        ]
        for response, reason in cases:
            with self.subTest(reason=reason), patch(
                "app.status_checker.socket.getaddrinfo",
                return_value=public_dns,
            ), patch("app.status_checker._open_request", return_value=response):
                page_text, error = _fetch_page("https://example.org/careers/internship")
                self.assertIsNone(page_text)
                self.assertIn(reason, error)
                self.assertEqual(assess_application_status(page_text or "").status, "uncertain")

        with (
            patch("app.status_checker.MAX_RESPONSE_BYTES", 32),
            patch("app.status_checker.socket.getaddrinfo", return_value=public_dns),
            patch(
                "app.status_checker._open_request",
                return_value=_FakeResponse(b"x" * 33),
            ),
        ):
            page_text, error = _fetch_page("https://example.org/careers/internship")

        self.assertIsNone(page_text)
        self.assertIn("response-size limit", error)
        self.assertEqual(assess_application_status(page_text or "").status, "uncertain")

    def test_dns_lookup_is_time_bounded(self):
        lookup_started = threading.Event()
        finish_lookup = threading.Event()

        def delayed_lookup(*args, **kwargs):
            lookup_started.set()
            finish_lookup.wait(1)
            return []

        try:
            with (
                patch("app.status_checker.socket.getaddrinfo", side_effect=delayed_lookup),
                patch("app.status_checker.DNS_RESOLUTION_TIMEOUT_SECONDS", 0.02),
            ):
                started = time.monotonic()
                page_text, error = _fetch_page("https://example.org/careers/internship")
                elapsed = time.monotonic() - started

            self.assertTrue(lookup_started.is_set())
            self.assertIsNone(page_text)
            self.assertIn("resolution timed out", error)
            self.assertLess(elapsed, 0.5)
        finally:
            finish_lookup.set()

    def test_slow_response_body_hits_overall_read_deadline(self):
        public_dns = [(None, None, None, None, ("93.184.216.34", 443))]
        response = _FakeResponse("Applications are open.")
        with (
            patch("app.status_checker.socket.getaddrinfo", return_value=public_dns),
            patch("app.status_checker._open_request", return_value=response),
            patch("app.status_checker.time.monotonic", side_effect=[0, 16]),
        ):
            page_text, error = _fetch_page("https://example.org/careers/internship")

        self.assertIsNone(page_text)
        self.assertIn("read-time limit", error)

    def test_listing_limit_is_read_from_environment(self):
        with patch.dict(os.environ, {"INTERNSHIP_STATUS_CHECK_MAX_LISTINGS": "7"}):
            self.assertEqual(configured_max_listings(), 7)

        with patch.dict(os.environ, {"INTERNSHIP_STATUS_CHECK_MAX_LISTINGS": "0"}):
            with self.assertRaises(ValueError):
                configured_max_listings()

    def test_timeout_updates_database_to_uncertain_not_open(self):
        public_dns = [(None, None, None, None, ("93.184.216.34", 443))]
        with (
            patch("app.status_checker.socket.getaddrinfo", return_value=public_dns),
            patch("app.status_checker._open_request", side_effect=socket.timeout),
        ):
            result = check_application_statuses(self.database_sessions, request_delay=0)

        with self.database_sessions() as db:
            listing = db.get(Internship, 42)
        self.assertEqual(result.checked, 1)
        self.assertEqual(listing.application_status, "uncertain")
        self.assertIn("timed out", listing.status_reason)

if __name__ == "__main__":
    unittest.main()
