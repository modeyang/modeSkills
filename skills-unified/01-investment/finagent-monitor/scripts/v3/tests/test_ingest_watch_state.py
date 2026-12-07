from __future__ import annotations

import sys
import unittest
from pathlib import Path

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.ingest_watch_state import notify_once, recovery_allowed  # noqa: E402


class IngestWatchStateTest(unittest.TestCase):
    def test_duplicate_alarm_suppressed(self) -> None:
        self.assertTrue(notify_once(None, 1000).notify)
        self.assertFalse(notify_once(1000, 1000 + 3599).notify)
        self.assertTrue(notify_once(1000, 1000 + 3600).notify)

    def test_clock_rollback_resends(self) -> None:
        self.assertTrue(notify_once(1000, 900, clock_rollback=True).notify)

    def test_recovery_once_per_episode(self) -> None:
        self.assertEqual(recovery_allowed(attempted=False, running=False, rearm_at=None, now=1, status="alert"), (True, "first_attempt"))
        self.assertEqual(recovery_allowed(attempted=True, running=False, rearm_at=None, now=2, status="alert"), (False, "already_attempted"))

    def test_recovery_after_rearm(self) -> None:
        self.assertEqual(recovery_allowed(attempted=True, running=False, rearm_at=10, now=9, status="alert"), (False, "already_attempted"))
        self.assertEqual(recovery_allowed(attempted=True, running=False, rearm_at=10, now=10, status="alert"), (True, "rearmed"))

    def test_running_process_never_killed(self) -> None:
        self.assertEqual(recovery_allowed(attempted=False, running=True, rearm_at=None, now=1, status="alert"), (False, "running"))


if __name__ == "__main__":
    unittest.main()
