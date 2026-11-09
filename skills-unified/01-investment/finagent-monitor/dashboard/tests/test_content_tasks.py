from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from dashboard.queries import fetch_feed_rows
from test_queries import _seed_db


class ContentTaskQueryTest(unittest.TestCase):
    def test_latest_unscored_content_precedes_old_high_score_and_research_excludes_opinions(self):
        with TemporaryDirectory() as folder:
            db = Path(folder) / 'db'
            with sqlite3.connect(db) as conn:
                _seed_db(conn)
                for i, text in ((2, '半导体公司新增订单观点'), (3, '半导体产业链深度研究报告：新增订单与供需条件')):
                    conn.execute('INSERT INTO raw_events VALUES(?,?,?,?,?,?,?,?)',
                        (i, 'x-authors', f'post{i}', 'alice', 'Alice', f'2026-04-19T{8+i}:00:00+00:00',
                         f'2026-04-19T{8+i}:01:00+00:00', '{}'))
                    conn.execute('INSERT INTO normalized_posts(raw_event_id,canonical_text) VALUES(?,?)', (i, text))
            latest = fetch_feed_rows(db, Path(folder), task='latest')
            self.assertEqual([item['raw_event_id'] for item in latest], [3, 2, 1])
            research = fetch_feed_rows(db, Path(folder), task='research')
            self.assertEqual([item['raw_event_id'] for item in research], [3])
            self.assertIsNone(research[0]['report_date'])

    def test_high_rated_bloggers_show_latest_relevant_post_per_author(self):
        with TemporaryDirectory() as folder:
            db = Path(folder) / 'db'
            with sqlite3.connect(db) as conn:
                _seed_db(conn)
                conn.execute('CREATE TABLE author_professionalism(author_username TEXT PRIMARY KEY,score REAL)')
                conn.execute("INSERT INTO author_professionalism VALUES('alice',80)")
                conn.execute("INSERT INTO author_professionalism VALUES('bob',30)")
                for i, author in ((2, 'alice'), (3, 'bob')):
                    conn.execute('INSERT INTO raw_events VALUES(?,?,?,?,?,?,?,?)',
                        (i, 'x-authors', f'post{i}', author, author, f'2026-04-19T{8+i}:00:00+00:00',
                         f'2026-04-19T{8+i}:01:00+00:00', '{}'))
                    conn.execute('INSERT INTO normalized_posts(raw_event_id,canonical_text) VALUES(?,?)', (i, '半导体公司新增订单观点'))
            rows = fetch_feed_rows(db, Path(folder), task='bloggers')
            self.assertEqual([row['raw_event_id'] for row in rows], [2])
            self.assertEqual(rows[0]['author_professionalism'], 80)


if __name__ == '__main__':
    unittest.main()
