from __future__ import annotations

import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.ingest_watch import IngestEvent, assess  # noqa: E402


class IngestWatchTest(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
        self.previous = self.now - timedelta(minutes=30)
        self.current = self.now
        self.interval = timedelta(minutes=30)
        self.grace = timedelta(minutes=5)

    def events(self, first: str, second: str) -> list[IngestEvent]:
        return [
            IngestEvent(self.previous, self.previous, first),
            IngestEvent(self.current, self.current, second),
        ]

    def test_missed_two_cycles(self) -> None:
        result = assess(self.now, [], interval=self.interval, grace=self.grace)
        self.assertEqual(result.alert and result.alert.reason, "missed")

    def test_healthy_empty_batch_is_success(self) -> None:
        result = assess(self.now, self.events("success_empty", "success_empty"))
        self.assertIsNone(result.alert)

    def test_double_failure(self) -> None:
        result = assess(self.now, self.events("failure", "failure"))
        self.assertEqual(result.alert and result.alert.reason, "double_failure")

    def test_missed_then_failure(self) -> None:
        result = assess(self.now, [IngestEvent(self.current, self.current, "failure")])
        self.assertEqual(result.alert and result.alert.reason, "double_failure")

    def test_success_then_failure_does_not_fire(self) -> None:
        result = assess(self.now, self.events("success_empty", "failure"))
        self.assertIsNone(result.alert)
        self.assertEqual(result.rearm_at, self.now + self.interval)

    def test_manual_backfill_cannot_hide_missed_plan(self) -> None:
        events = [
            IngestEvent(self.previous, self.previous + timedelta(minutes=2), "success"),
            IngestEvent(self.now, self.now - timedelta(minutes=2), "success"),
        ]
        with self.assertRaisesRegex(ValueError, "manual backfill"):
            assess(self.now, events, interval=self.interval, grace=timedelta(minutes=1))

    def test_long_run_prevails_without_false_double_failure(self) -> None:
        original = self.previous - timedelta(minutes=5)
        events = [
            IngestEvent(original, original, "failure"),
            IngestEvent(self.previous + timedelta(minutes=40), self.previous, "failure", started_at=original),
        ]
        result = assess(self.now, events, interval=self.interval, max_run=timedelta(minutes=30))
        self.assertIsNone(result.alert)


if __name__ == "__main__":
    unittest.main()
