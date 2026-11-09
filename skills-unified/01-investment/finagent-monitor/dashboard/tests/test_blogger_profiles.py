import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from dashboard.blogger_profiles import fetch_blogger_profile, fetch_blogger_profiles
from dashboard.tests.test_queries import _seed_db


def _add_post(
    conn: sqlite3.Connection,
    *,
    row_id: int,
    username: str,
    text: str,
    created_at: str,
    score: float | None = None,
    confidence: float = 0.8,
    genre: str = "flash",
    links: list[str] | None = None,
    is_repost: bool = False,
    source: str = "bird",
) -> None:
    links = links or []
    raw = {
        "text": text,
        "author": {"username": username, "name": username.title()},
        "entities": {"urls": links, "media": []},
    }
    conn.execute(
        """
        INSERT INTO raw_events(
            id, source, source_post_id, author_username, author_name,
            created_at, fetched_at, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row_id,
            source,
            f"post-{row_id}",
            username,
            username.title(),
            created_at,
            created_at,
            json.dumps(raw, ensure_ascii=False),
        ),
    )
    conn.execute(
        """
        INSERT INTO normalized_posts(
            raw_event_id, canonical_text, links_json, image_urls_json,
            video_urls_json, is_reply, is_repost
        ) VALUES (?, ?, ?, '[]', '[]', 0, ?)
        """,
        (row_id, text, json.dumps(links), int(is_repost)),
    )
    conn.execute(
        """
        INSERT INTO content_enrichments(raw_event_id, status, updated_at)
        VALUES (?, 'success', ?)
        """,
        (row_id, created_at),
    )
    conn.execute(
        """
        INSERT INTO content_completeness(
            raw_event_id, completeness_score, missing_reasons_json,
            coverage_json, updated_at
        ) VALUES (?, 90, '[]', '{}', ?)
        """,
        (row_id, created_at),
    )
    if score is not None:
        conn.execute(
            """
            INSERT INTO fact_signals(
                id, raw_event_id, signal_type, sentiment, score, confidence,
                categories_json, tags_json, evidence_json, generated_at, event_key
            ) VALUES (?, ?, 'alpha_candidate', 'positive', ?, ?, ?, '[]', ?, ?, ?)
            """,
            (
                100 + row_id,
                row_id,
                score,
                confidence,
                json.dumps(["sectors"]),
                json.dumps({"content_genre": genre}),
                created_at,
                f"event-{row_id}",
            ),
        )


class BloggerProfilesTest(unittest.TestCase):
    def test_profiles_only_include_finagent_list_sources_and_rank_explainably(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db.sqlite"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            _add_post(
                conn,
                row_id=2,
                username="semipro",
                text="半导体设备订单同比增长35%，催化剂是国产替代；风险是下游扩产不及预期。",
                created_at="2026-07-20T08:00:00+00:00",
                score=86,
                genre="essay",
                links=["https://example.com/report"],
            )
            _add_post(
                conn,
                row_id=3,
                username="semipro",
                text="先进封装与HBM需求改善，估值需要结合明年利润验证，若订单回落则证伪。",
                created_at="2026-07-21T08:00:00+00:00",
                score=82,
                genre="essay",
            )
            conn.execute(
                """
                INSERT INTO raw_events(
                    id, source, source_post_id, author_username, author_name,
                    created_at, fetched_at, raw_json
                ) VALUES(4, 'x-search', 'search-4', 'outsider', 'Outsider',
                    '2026-07-21T08:00:00+00:00', '2026-07-21T08:00:00+00:00',
                    '{"text":"半导体"}')
                """
            )
            conn.commit()
            conn.close()

            profiles = fetch_blogger_profiles(db_path, limit=20, sort_by="professionalism")
            by_key = {item["username"]: item for item in profiles}

            self.assertIn("semipro", by_key)
            self.assertNotIn("outsider", by_key)
            profile = by_key["semipro"]
            self.assertGreater(profile["professionalism"]["score"], 50)
            self.assertIn("evidence_quality", profile["professionalism"]["components"])
            self.assertEqual(profile["top_clusters"][0]["key"], "semiconductor")
            self.assertIn(profile["sample_confidence"]["level"], {"low", "medium", "high"})

    def test_manual_author_sync_rows_refresh_list_member_profile_only(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db.sqlite"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            _add_post(
                conn,
                row_id=2,
                username="alice",
                text="同步后的作者时间线内容：半导体设备订单改善。",
                created_at="2026-07-20T08:00:00+00:00",
                source="x-authors:alice",
            )
            _add_post(
                conn,
                row_id=3,
                username="outsider",
                text="没有 List 锚点的同步内容不应创建博主画像。",
                created_at="2026-07-20T08:00:00+00:00",
                source="x-authors:outsider",
            )
            conn.commit()
            conn.close()

            detail = fetch_blogger_profile(db_path, "alice")
            self.assertIsNotNone(detail)
            assert detail is not None
            self.assertEqual(detail["post_count"], 2)
            self.assertEqual(detail["recent_posts"][0]["source_post_id"], "post-2")

            profiles = fetch_blogger_profiles(db_path, limit=20)
            usernames = {item["username"] for item in profiles}
            self.assertIn("alice", usernames)
            self.assertNotIn("outsider", usernames)

    def test_profile_detail_contains_clusters_history_and_gap_recommendations(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db.sqlite"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            for row_id in range(2, 8):
                _add_post(
                    conn,
                    row_id=row_id,
                    username="chipwatch",
                    text=f"半导体设备第{row_id}期跟踪：订单增长{row_id}%，关注国产替代。",
                    created_at=f"2026-06-{row_id + 1:02d}T08:00:00+00:00",
                    score=70 + row_id,
                    genre="flash",
                )
            conn.commit()
            conn.close()

            detail = fetch_blogger_profile(db_path, "chipwatch", history_limit=3)

            self.assertIsNotNone(detail)
            assert detail is not None
            self.assertEqual(detail["identity"]["username"], "chipwatch")
            self.assertEqual(detail["clusters"][0]["key"], "semiconductor")
            self.assertEqual(len(detail["recent_posts"]), 3)
            self.assertIn("opinion_summary", detail)
            self.assertIn(detail["opinion_summary"]["stance"], {"bullish", "bearish", "mixed"})
            self.assertIn("sentiment", detail["recent_posts"][0])
            self.assertIn("entities", detail["recent_posts"][0])
            self.assertIn("coverage_audit", detail)
            self.assertTrue(detail["coverage_audit"]["recommendations"])
            self.assertTrue(all("code" in item for item in detail["coverage_audit"]["recommendations"]))

    def test_profile_lookup_is_case_insensitive(self) -> None:
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db.sqlite"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            conn.close()

            detail = fetch_blogger_profile(db_path, "ALICE")

            self.assertIsNotNone(detail)
            assert detail is not None
            self.assertEqual(detail["identity"]["username"], "alice")


if __name__ == "__main__":
    unittest.main()
