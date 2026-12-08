from __future__ import annotations

import sys
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finagent_monitor_v3.ingest_watch import IngestEvent, assess  # noqa: E402
from finagent_monitor_v3.ingest_watch_state import notify_once, recovery_allowed  # noqa: E402


class IngestWatchTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 7, 12, 45, tzinfo=UTC)
        self.first = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
        self.second = self.first + timedelta(minutes=30)

    def event(self, slot, kind, source="scheduled", phase="end"):
        return IngestEvent(slot + timedelta(minutes=1), slot, kind, phase=phase, source=source)

    def test_untrusted_legacy_events_return_unknown_without_alert_or_recovery(self):
        events = [IngestEvent(self.first, self.first, "success"),
                  IngestEvent(self.second, self.second, "success")]
        result = assess(self.now, events)
        self.assertEqual(result.status, "unknown")
        self.assertIsNone(result.alert)
        self.assertFalse(recovery_allowed(attempted=False, running=False, rearm_at=None,
                                          now=1, status=result.status)[0])

    def test_calendar_slots_ignore_watcher_phase_and_normalize_timezones(self):
        east = timezone(timedelta(hours=8))
        events = [self.event(self.first.astimezone(east), "success_empty"),
                  self.event(self.second, "success")]
        result = assess(self.now.astimezone(east), events, schedule_verified=True)
        self.assertEqual(result.status, "healthy")
        self.assertIsNone(result.alert)

    def test_date_boundary_and_grace(self):
        first = datetime(2026, 12, 31, 23, 30, tzinfo=UTC)
        second = datetime(2027, 1, 1, 0, 0, tzinfo=UTC)
        events = [self.event(first, "success"), self.event(second, "success_empty")]
        result = assess(datetime(2027, 1, 1, 0, 5, tzinfo=UTC), events, schedule_verified=True)
        self.assertEqual(result.status, "healthy")

    def test_before_grace_latest_slot_is_not_yet_due(self):
        now = datetime(2027, 1, 1, 0, 4, 59, tzinfo=UTC)
        events = [self.event(datetime(2026, 12, 31, 23, 0, tzinfo=UTC), "success"),
                  self.event(datetime(2026, 12, 31, 23, 30, tzinfo=UTC), "success")]
        self.assertEqual(assess(now, events, schedule_verified=True).status, "healthy")

    def test_naive_clock_is_unknown(self):
        self.assertEqual(assess(self.now.replace(tzinfo=None), [], schedule_verified=True).status, "unknown")

    def test_two_missed_or_two_failures(self):
        self.assertEqual(assess(self.now, [], schedule_verified=True).alert.reason, "missed")
        events = [self.event(self.first, "failure"), self.event(self.second, "failure")]
        self.assertEqual(assess(self.now, events, schedule_verified=True).alert.reason, "double_failure")

    def test_manual_success_does_not_hide_missing_slots(self):
        events = [self.event(self.first, "success", "manual"), self.event(self.second, "success", "recovery")]
        self.assertEqual(assess(self.now, events, schedule_verified=True).alert.reason, "missed")

    def test_missed_then_failure_and_conflicting_results(self):
        self.assertEqual(assess(self.now, [self.event(self.second, "failure")], schedule_verified=True).alert.reason,
                         "double_failure")
        events = [self.event(self.first, "failure"), self.event(self.first, "success")]
        self.assertEqual(assess(self.now, events, schedule_verified=True).status, "unknown")

    def test_in_progress_not_counted_as_failure(self):
        events = [self.event(self.first, "failure"), self.event(self.second, "start", phase="start")]
        self.assertEqual(assess(self.now, events, schedule_verified=True).status, "pending")

    def test_unknown_source_cannot_establish_plan_identity(self):
        events = [IngestEvent(self.first, self.first, "success"), IngestEvent(self.second, self.second, "success")]
        self.assertEqual(assess(self.now, events, schedule_verified=True).status, "unknown")

    def test_alarm_dedup_and_recovery_rearm(self):
        self.assertTrue(notify_once(None, 1000).notify)
        self.assertFalse(notify_once(1000, 4599).notify)
        self.assertTrue(notify_once(1000, 4600).notify)
        self.assertTrue(recovery_allowed(attempted=False, running=False, rearm_at=None, now=1, status="alert")[0])
        self.assertFalse(recovery_allowed(attempted=True, running=False, rearm_at=None, now=2, status="alert")[0])
        self.assertTrue(recovery_allowed(attempted=True, running=False, rearm_at=10, now=10, status="alert")[0])
        self.assertFalse(recovery_allowed(attempted=False, running=True, rearm_at=None, now=2, status="alert")[0])
