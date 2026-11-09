import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.entity_extraction import (
    EntityExtractor,
    ExtractedEntity,
    ExtractionResult,
)
from finagent_monitor_v3.analysis.llm_client import LLMConfig
from finagent_monitor_v3.config import PipelineConfig
from finagent_monitor_v3.pipeline import FinAgentPipeline
from finagent_monitor_v3.storage.repository import Repository


class PipelineEntityExtractionTest(unittest.TestCase):
    def _pipeline(self, root: Path, enabled: bool) -> FinAgentPipeline:
        return FinAgentPipeline(
            PipelineConfig(
                db_path=root / "db.sqlite",
                report_dir=root / "reports",
                feedback_weights_path=root / "weights.json",
                enable_entity_extraction=enabled,
            )
        )

    def test_disabled_is_a_noop(self) -> None:
        with TemporaryDirectory() as td:
            pipeline = self._pipeline(Path(td), enabled=False)
            try:
                with mock.patch("finagent_monitor_v3.pipeline.EntityExtractor") as extractor:
                    result = pipeline._run_entity_extraction()
                self.assertEqual(result["status"], "disabled")
                extractor.assert_not_called()
            finally:
                pipeline.close()

    def test_missing_llm_key_does_not_block(self) -> None:
        with TemporaryDirectory() as td:
            pipeline = self._pipeline(Path(td), enabled=True)
            try:
                with mock.patch(
                    "finagent_monitor_v3.pipeline.LLMConfig.from_env",
                    return_value=LLMConfig(api_key=None),
                ):
                    result = pipeline._run_entity_extraction()
                self.assertEqual(result["status"], "skipped")
                self.assertEqual(result["reason"], "llm_not_configured")
            finally:
                pipeline.close()

    def test_entity_extraction_is_idempotent(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db.sqlite"
            repository = Repository(db_path)
            repository.init_schema()
            repository.conn.execute(
                """
                INSERT INTO raw_events(
                    source, source_post_id, author_username, created_at, fetched_at, raw_json
                ) VALUES ('json-file', 'post-1', 'alice', ?, ?, ?)
                """,
                (
                    "2026-09-23T10:00:00+00:00",
                    "2026-09-23T10:00:00+00:00",
                    '{"text":"半导体设备订单增长35%"}',
                ),
            )
            raw_id = repository.conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            repository.conn.execute(
                """
                INSERT INTO normalized_posts(
                    raw_event_id, canonical_text, normalized_text_hash,
                    links_json, image_urls_json, video_urls_json,
                    is_reply, is_repost
                ) VALUES (?, ?, ?, '[]', '[]', '[]', 0, 0)
                """,
                (raw_id, "半导体设备订单增长35%", "hash-1"),
            )
            repository.conn.execute(
                """
                INSERT INTO raw_events(
                    source, source_post_id, author_username, created_at, fetched_at, raw_json
                ) VALUES ('json-file', 'post-2', 'bob', ?, ?, ?)
                """,
                (
                    "2026-09-23T10:01:00+00:00",
                    "2026-09-23T10:01:00+00:00",
                    '{"text":"半导体设备订单增长35%"}',
                ),
            )
            raw_id_2 = repository.conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            repository.conn.execute(
                """
                INSERT INTO normalized_posts(
                    raw_event_id, canonical_text, normalized_text_hash,
                    links_json, image_urls_json, video_urls_json,
                    is_reply, is_repost
                ) VALUES (?, ?, ?, '[]', '[]', '[]', 0, 0)
                """,
                (raw_id_2, "半导体设备订单增长35%", "hash-1"),
            )
            repository.conn.commit()
            extractor = EntityExtractor(repository.conn, LLMConfig(api_key="test"))
            result = ExtractionResult(
                raw_event_id=0,
                entities=[
                    ExtractedEntity(
                        entity_type="sector",
                        entity_value="半导体设备",
                        canonical_key="半导体设备",
                    )
                ],
                stance="bullish",
                summary="订单改善",
            )
            try:
                with mock.patch(
                    "finagent_monitor_v3.analysis.entity_extraction.extract_text",
                    return_value=result,
                ):
                    first = extractor.run(limit=10, since_hours=0, workers=1)
                    second = extractor.run(limit=10, since_hours=0, workers=1)
                self.assertEqual(first["processed"], 1)
                self.assertEqual(first["entities"], 1)
                self.assertEqual(second["processed"], 0)
                self.assertEqual(
                    repository.conn.execute("SELECT COUNT(*) FROM signal_entities").fetchone()[0],
                    1,
                )
            finally:
                repository.close()

    def test_enabled_stage_is_bounded_and_failure_safe(self) -> None:
        with TemporaryDirectory() as td:
            root = Path(td)
            pipeline = self._pipeline(root, enabled=True)
            pipeline.config.entity_extraction_limit = 7
            pipeline.config.entity_extraction_since_hours = 12
            pipeline.config.entity_extraction_workers = 2
            pipeline.config.entity_extraction_genre = "essay"
            try:
                with (
                    mock.patch(
                        "finagent_monitor_v3.pipeline.LLMConfig.from_env",
                        return_value=LLMConfig(api_key="test"),
                    ),
                    mock.patch("finagent_monitor_v3.pipeline.EntityExtractor") as extractor,
                ):
                    extractor.return_value.run.return_value = {
                        "processed": 7,
                        "ok": 7,
                        "empty": 0,
                        "error": 0,
                        "entities": 9,
                    }
                    result = pipeline._run_entity_extraction()
                    self.assertEqual(result["status"], "success")
                    extractor.return_value.run.assert_called_once_with(
                        limit=7,
                        since_hours=12,
                        workers=2,
                        genre="essay",
                    )

                with (
                    mock.patch(
                        "finagent_monitor_v3.pipeline.LLMConfig.from_env",
                        return_value=LLMConfig(api_key="test"),
                    ),
                    mock.patch(
                        "finagent_monitor_v3.pipeline.EntityExtractor",
                        side_effect=RuntimeError("endpoint down"),
                    ),
                ):
                    result = pipeline._run_entity_extraction()
                self.assertEqual(result["status"], "error")
                self.assertIn("endpoint down", result["error"])
            finally:
                pipeline.close()


if __name__ == "__main__":
    unittest.main()
