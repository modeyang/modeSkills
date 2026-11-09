from __future__ import annotations

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.models import SourcePost
from finagent_monitor_v3.storage import Repository


class RepositorySyncStateTest(unittest.TestCase):
    def test_author_and_list_cursors_are_isolated_but_bird_raw_events_deduplicate(self) -> None:
        with TemporaryDirectory() as td:
            repo = Repository(Path(td) / "monitor.db")
            try:
                repo.init_schema()
                repo.upsert_cursor("bird:list:2002410599381393796", "100")
                repo.upsert_cursor("bird:user:alpha", "150")

                post = SourcePost(
                    source="bird",
                    source_post_id="200",
                    created_at="2026-04-19T09:00:00+00:00",
                    fetched_at="2026-04-19T09:01:00+00:00",
                    author_id="u1",
                    author_username="alpha",
                    author_name="Alpha",
                    text="same tweet",
                    raw_payload={"id": "200", "text": "same tweet"},
                )
                first = repo.insert_raw_event(post, source_cursor="100")
                second = repo.insert_raw_event(post, source_cursor="150")

                self.assertIsNotNone(first)
                self.assertIsNone(second)
                self.assertEqual(repo.get_cursor("bird:list:2002410599381393796"), "100")
                self.assertEqual(repo.get_cursor("bird:user:alpha"), "150")
            finally:
                repo.close()

    def test_author_timeline_sync_state_preserves_last_success_after_failure(self) -> None:
        with TemporaryDirectory() as td:
            repo = Repository(Path(td) / "monitor.db")
            try:
                repo.init_schema()
                repo.start_author_timeline_sync("@Alpha", 72)
                repo.finish_author_timeline_sync(
                    "@Alpha",
                    recovery_hours=72,
                    fetched_count=12,
                    latest_post_id="300",
                )
                repo.finish_author_timeline_sync(
                    "alpha",
                    recovery_hours=72,
                    fetched_count=0,
                    latest_post_id=None,
                    error_text="network timeout",
                )
                row = repo.conn.execute(
                    "SELECT * FROM author_timeline_sync_state WHERE author_username = 'alpha'"
                ).fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(row["recovery_hours"], 72)
                self.assertEqual(row["last_fetched_count"], 0)
                self.assertEqual(row["last_latest_post_id"], "300")
                self.assertIsNotNone(row["last_success_at"])
                self.assertEqual(row["last_error"], "network timeout")
            finally:
                repo.close()

    def test_observed_author_pool_rotates_to_unsynced_list_bloggers_first(self) -> None:
        with TemporaryDirectory() as td:
            repo = Repository(Path(td) / "monitor.db")
            try:
                repo.init_schema()
                for post_id, username in (("101", "alpha"), ("102", "beta")):
                    repo.insert_raw_event(
                        SourcePost(
                            source="bird",
                            source_post_id=post_id,
                            created_at="2026-07-26T09:00:00+00:00",
                            fetched_at="2026-07-26T09:01:00+00:00",
                            author_id=None,
                            author_username=username,
                            author_name=username.title(),
                            text="observed from FinAgent List",
                            raw_payload={"id": post_id},
                        ),
                        source_cursor=None,
                    )
                repo.finish_author_timeline_sync(
                    "alpha",
                    recovery_hours=72,
                    fetched_count=1,
                    latest_post_id="101",
                )
                self.assertEqual(repo.fetch_recent_authors_for_sync(limit=2), ["beta", "alpha"])
            finally:
                repo.close()


if __name__ == "__main__":
    unittest.main()
