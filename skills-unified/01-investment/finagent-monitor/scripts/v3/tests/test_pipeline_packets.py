from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.config import PipelineConfig
from finagent_monitor_v3.pipeline import FinAgentPipeline


class PipelinePacketIntegrationTest(unittest.TestCase):
    def test_synthetic_json_pipeline_writes_completeness_and_packet_queue(self) -> None:
        with TemporaryDirectory() as td:
            root = Path(td)
            input_path = root / "posts.json"
            db_path = root / "monitor.db"
            report_dir = root / "reports"
            weights_path = root / "weights.json"
            input_path.write_text(
                json.dumps(
                    {
                        "posts": [
                            {
                                "id": "200",
                                "text": "NVDA AI capex surprise, consider buy semis leaders",
                                "createdAt": "2026-04-19T09:00:00Z",
                                "author": {"username": "alpha", "name": "Alpha"},
                                "entities": {"urls": [], "media": []},
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            config = PipelineConfig(
                db_path=db_path,
                report_dir=report_dir,
                source_names=("json-file",),
                json_input=input_path,
                portfolio_path=None,
                enable_link_fetch=False,
                enable_image_ocr=False,
                enable_video_asr=False,
                enable_feedback_calibration=False,
                feedback_weights_path=weights_path,
                packet_min_score=0,
                packet_min_confidence=0,
                packet_min_completeness=0,
            )
            pipeline = FinAgentPipeline(config)
            try:
                result = pipeline.run(mode="intraday")
            finally:
                pipeline.close()

            self.assertEqual(result.latest_run_summaries[0]["status"], "success")
            conn = sqlite3.connect(db_path)
            try:
                completeness_count = conn.execute("SELECT COUNT(*) FROM content_completeness").fetchone()[0]
                packet_count = conn.execute("SELECT COUNT(*) FROM analysis_packets").fetchone()[0]
                self.assertEqual(completeness_count, 1)
                self.assertEqual(packet_count, 1)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
