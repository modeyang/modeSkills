from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.adapters.base import FetchBatch
from finagent_monitor_v3.config import PipelineConfig
from finagent_monitor_v3.pipeline import FinAgentPipeline


class _RecoveredAuthorAdapter:
    name = "x-authors:alpha"
    post_source = "x-authors"
    sync_username = "alpha"
    sync_lookback_hours = 72

    def __init__(self) -> None:
        self.received_cursor: str | None = None

    def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        self.received_cursor = cursor
        return FetchBatch(
            source=self.name,
            posts=[
                {
                    "id": "150",
                    "text": "post recovered after a transient network failure",
                    "createdAt": datetime.now(timezone.utc).isoformat(),
                    "author": {"username": "alpha", "name": "Alpha"},
                }
            ],
            next_cursor="150",
        )


class AuthorTimelineRecoveryPipelineTest(unittest.TestCase):
    def test_recovered_post_is_ingested_even_when_older_than_source_high_water(self) -> None:
        with TemporaryDirectory() as td:
            root = Path(td)
            config = PipelineConfig(
                db_path=root / "monitor.db",
                report_dir=root / "reports",
                source_names=(),
                portfolio_path=None,
                enable_link_fetch=False,
                enable_image_ocr=False,
                enable_video_asr=False,
                enable_feedback_calibration=False,
                feedback_weights_path=root / "weights.json",
            )
            adapter = _RecoveredAuthorAdapter()
            pipeline = FinAgentPipeline(config)
            try:
                pipeline.repo.upsert_cursor(adapter.name, "200")
                pipeline._build_adapters = lambda: [adapter]  # type: ignore[method-assign]
                result = pipeline.run(mode="intraday", generate_reports=False)
            finally:
                pipeline.close()

            self.assertEqual(adapter.received_cursor, "200")
            self.assertEqual(result.latest_run_summaries[0]["inserted_raw_count"], 1)
            conn = sqlite3.connect(config.db_path)
            try:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM raw_events").fetchone()[0], 1)
                state = conn.execute(
                    "SELECT last_success_at, last_latest_post_id, last_error "
                    "FROM author_timeline_sync_state WHERE author_username = 'alpha'"
                ).fetchone()
                self.assertIsNotNone(state)
                self.assertIsNotNone(state[0])
                self.assertEqual(state[1], "150")
                self.assertIsNone(state[2])
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
