import asyncio
import os
import queue
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

os.environ.setdefault("SESSION_SECRET", "status-scheduler-test-secret-is-long-enough")

from app import main
from app.main import (
    _run_status_check_schedule,
    configured_status_check_interval,
    create_app,
)


class _ControlledSleep:
    def __init__(self):
        self.calls = asyncio.Queue()

    async def __call__(self, interval_seconds):
        release = asyncio.Event()
        await self.calls.put((interval_seconds, release))
        await release.wait()


class StatusSchedulerTests(unittest.IsolatedAsyncioTestCase):
    def test_interval_defaults_to_24_hours_and_reads_configuration(self):
        setting = "INTERNSHIP_STATUS_CHECK_INTERVAL_SECONDS"
        with patch.dict(os.environ):
            os.environ.pop(setting, None)
            self.assertEqual(configured_status_check_interval(), 86400)

            os.environ[setting] = "3600"
            self.assertEqual(configured_status_check_interval(), 3600)

            os.environ[setting] = "not-a-number"
            with self.assertRaisesRegex(RuntimeError, "whole number"):
                configured_status_check_interval()

            os.environ[setting] = "3599"
            with self.assertRaisesRegex(RuntimeError, "at least one hour"):
                configured_status_check_interval()

    async def test_lifespan_starts_scheduler_with_configured_interval_and_stops_it(self):
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        started = asyncio.Event()
        stopped = asyncio.Event()
        scheduler_sessions = []

        async def scheduler(database_sessions, interval_seconds):
            scheduler_sessions.append((database_sessions, interval_seconds))
            started.set()
            try:
                await asyncio.Future()
            finally:
                stopped.set()

        try:
            with (
                patch.object(main, "STATUS_CHECK_INTERVAL_SECONDS", 37),
                patch.object(main, "_run_status_check_schedule", new=scheduler),
                tempfile.TemporaryDirectory() as upload_dir,
            ):
                app = create_app(
                    engine,
                    "status-scheduler-app-test-secret-long-enough",
                    upload_dir=Path(upload_dir),
                )
                async with app.router.lifespan_context(app):
                    await asyncio.wait_for(started.wait(), timeout=2)
                    self.assertEqual(len(scheduler_sessions), 1)
                    self.assertEqual(scheduler_sessions[0][1], 37)
                await asyncio.wait_for(stopped.wait(), timeout=2)
        finally:
            engine.dispose()

    async def test_first_check_waits_for_interval_and_failures_recover_without_overlap(self):
        sleep = _ControlledSleep()
        check_calls = queue.Queue()
        database_sessions = object()

        def checker(sessions):
            check_calls.put(sessions)
            if check_calls.qsize() == 1:
                raise RuntimeError("mock check failure")

        scheduler = asyncio.create_task(
            _run_status_check_schedule(database_sessions, 0.25, sleep)
        )
        with patch.object(main, "check_application_statuses", side_effect=checker):
            try:
                first_interval, first_release = await asyncio.wait_for(
                    sleep.calls.get(), timeout=2
                )
                self.assertEqual(first_interval, 0.25)
                self.assertTrue(check_calls.empty())

                with self.assertLogs("app.main", level="ERROR") as logged:
                    first_release.set()
                    self.assertIs(
                        await asyncio.to_thread(check_calls.get, True, 2),
                        database_sessions,
                    )
                    second_interval, second_release = await asyncio.wait_for(
                        sleep.calls.get(), timeout=2
                    )
                    self.assertEqual(second_interval, 0.25)
                    self.assertTrue(check_calls.empty())
                    second_release.set()
                    self.assertIs(
                        await asyncio.to_thread(check_calls.get, True, 2),
                        database_sessions,
                    )
                    await asyncio.wait_for(sleep.calls.get(), timeout=2)
                self.assertIn("Scheduled internship status check failed.", logged.output[0])
            finally:
                scheduler.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await scheduler

    async def test_shutdown_waits_for_in_progress_checker_thread(self):
        sleep = _ControlledSleep()
        checker_started = threading.Event()
        finish_checker = threading.Event()
        checker_finished = threading.Event()

        def checker(_sessions):
            checker_started.set()
            try:
                finish_checker.wait()
            finally:
                checker_finished.set()

        scheduler = asyncio.create_task(_run_status_check_schedule(object(), 1, sleep))
        with patch.object(main, "check_application_statuses", side_effect=checker):
            _, release = await asyncio.wait_for(sleep.calls.get(), timeout=2)
            release.set()
            self.assertTrue(await asyncio.to_thread(checker_started.wait, 2))
            self.assertTrue(sleep.calls.empty())

            scheduler.cancel()
            await asyncio.sleep(0)
            self.assertFalse(scheduler.done())
            finish_checker.set()
            with self.assertRaises(asyncio.CancelledError):
                await scheduler

        self.assertTrue(checker_finished.is_set())


if __name__ == "__main__":
    unittest.main()
