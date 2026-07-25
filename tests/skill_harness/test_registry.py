from __future__ import annotations

import json
import unittest
from pathlib import Path

import _api


FIXTURES = Path(__file__).with_name("fixtures")


class RegistryContractTests(unittest.TestCase):
    def test_accepts_valid_registry_with_unique_aliases(self):
        result = _api.validate_registry(FIXTURES / "registry-valid.json")
        items = _api.result_items(result)
        self.assertEqual(2, len(items))
        self.assertEqual(["alpha", "a"], _api.item_value(items[0], "aliases"))

    def test_rejects_duplicate_aliases_across_registry_entries(self):
        with self.assertRaises(Exception):
            _api.validate_registry(FIXTURES / "registry-duplicate-alias.json")

    def test_registry_fixture_is_json_array(self):
        raw = json.loads((FIXTURES / "registry-valid.json").read_text(encoding="utf-8"))
        self.assertIsInstance(raw, list)
        self.assertEqual("alpha", raw[0]["name"])
