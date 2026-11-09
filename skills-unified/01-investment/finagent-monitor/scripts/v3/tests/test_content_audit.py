from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

ROOT_DIR = Path(__file__).resolve().parents[3]
V3_DIR = ROOT_DIR / "scripts" / "v3"
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.completeness import compute_content_completeness
from finagent_monitor_v3.analysis.content_resolution import resolve_content
from finagent_monitor_v3.analysis.extractors import extract_links
from finagent_monitor_v3.analysis.enrichers import ContentEnricher
from finagent_monitor_v3.models import NormalizedPost
from finagent_monitor_v3.storage import Repository

AUDIT = ROOT_DIR / "scripts" / "v3" / "ops" / "content_audit.py"
FIXTURE = Path(__file__).parent / "fixtures" / "content_audit" / "url_only_card.json"
CASES = Path(__file__).parent / "fixtures" / "content_audit" / "content_cases.json"


class ContentAuditTest(unittest.TestCase):
    def test_url_only_card_is_recovered_not_text_missing(self) -> None:
        post = NormalizedPost(1, "bird", "p1", "2026-07-26T00:00:00Z", "https://t.co/a", "", "h")
        resolution = resolve_content(post, payload={"card": {"title": "Card title", "description": "Evidence"}}, enrichment={})
        result = compute_content_completeness(post, {"link_meta": [], "image_ocr": [], "video_meta": [], "content_resolution": resolution})
        self.assertEqual(resolution["text_state"], "recovered")
        self.assertNotIn("text_missing", result.missing_reasons)
        self.assertNotIn("text_url_only", result.missing_reasons)

    def test_deferred_media_is_not_reported_as_failed(self) -> None:
        post = NormalizedPost(1, "bird", "p1", "2026-07-26T00:00:00Z", "body", "body", "h", image_urls=["https://x/a.jpg", "https://x/b.jpg"])
        result = compute_content_completeness(post, {"link_meta": [], "image_ocr": [{"url": "https://x/a.jpg", "status": "ok", "text": "done"}, {"url": "https://x/b.jpg", "status": "deferred_budget", "text": ""}], "video_meta": []})
        self.assertIn("image_ocr_deferred", result.missing_reasons)
        self.assertNotIn("image_ocr_failed", result.missing_reasons)

    def test_fixture_cases_keep_media_and_status_urls_out_of_link_coverage(self) -> None:
        cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
        image_case = next(item for item in cases if item["name"] == "single_image")
        self.assertEqual(extract_links(image_case, image_case["text"]), [])
        link_case = next(item for item in cases if item["name"] == "external_link")
        self.assertEqual(extract_links(link_case, link_case["text"]), ["https://t.co/report", "https://example.com/report"])

    def test_missing_ocr_dependency_records_every_image(self) -> None:
        post = NormalizedPost(1, "bird", "p1", "2026-07-26T00:00:00Z", "body", "body", "h", image_urls=["https://x/a.jpg", "https://x/b.jpg"])
        with mock.patch("finagent_monitor_v3.analysis.enrichers.Image", None), mock.patch("finagent_monitor_v3.analysis.enrichers.pytesseract", None):
            result = ContentEnricher(max_images_per_post=1).enrich_post(post)
        self.assertEqual([item["status"] for item in result.image_ocr], ["unavailable", "deferred_budget"])

    def test_audit_apply_is_idempotent_for_raw_events(self) -> None:
        with TemporaryDirectory() as td:
            db = Path(td) / "monitor.db"
            payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
            repo = Repository(db)
            try:
                repo.init_schema()
                repo.conn.execute("INSERT INTO raw_events(source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) VALUES (?, ?, ?, ?, ?, ?, ?)", ("bird", payload["id"], "fixture_author", "Fixture", payload["createdAt"], payload["createdAt"], json.dumps(payload)))
                repo.conn.commit()
            finally:
                repo.close()
            counts: list[int] = []
            for _ in range(2):
                proc = subprocess.run([sys.executable, str(AUDIT), "apply", "--apply", "--db", str(db), "--limit", "1"], text=True, capture_output=True, check=False)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                with sqlite3.connect(db) as conn:
                    counts.append(conn.execute("SELECT COUNT(*) FROM content_remediation_cases").fetchone()[0])
            with sqlite3.connect(db) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM raw_events").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM normalized_posts").fetchone()[0], 1)
                self.assertEqual(counts[0], counts[1])
                self.assertGreater(counts[1], 0)
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM fact_signals").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
