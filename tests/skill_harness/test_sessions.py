from __future__ import annotations

import unittest
from pathlib import Path

import _api


SESSION_PATH = Path(__file__).with_name("fixtures") / "session" / "session.jsonl"


class SessionJsonlIngestionTests(unittest.TestCase):
    def test_ingests_skill_md_paths_from_jsonl(self):
        result = _api.ingest_session_jsonl(SESSION_PATH)
        items = _api.result_items(result)
        self.assertEqual(3, len(items))

    def test_normalizes_windows_path_aliases(self):
        result = _api.ingest_session_jsonl(SESSION_PATH)
        items = _api.result_items(result)
        aliases = [_api.item_value(item, "alias") for item in items]
        self.assertIn("mx-finsearch", aliases)

    def test_preserves_skill_md_suffix_for_path_alias_entries(self):
        result = _api.ingest_session_jsonl(SESSION_PATH)
        items = _api.result_items(result)
        paths = [_api.item_value(item, "skill_path") or _api.item_value(item, "path") for item in items]
        self.assertTrue(all(path.endswith("SKILL.md") for path in paths))
