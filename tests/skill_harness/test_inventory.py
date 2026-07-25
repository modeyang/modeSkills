from __future__ import annotations

import unittest
from pathlib import Path

import _api


INVENTORY_ROOT = Path(__file__).with_name("fixtures") / "inventory"


class InventoryParsingTests(unittest.TestCase):
    def test_parses_skill_metadata_from_frontmatter(self):
        result = _api.build_inventory(INVENTORY_ROOT)
        items = _api.result_items(result)
        alpha = next(item for item in items if (_api.item_value(item, "name") or "").startswith("Alpha"))
        self.assertEqual("test-suite", _api.item_value(alpha, "owner"))

    def test_preserves_declared_source_metadata(self):
        result = _api.build_inventory(INVENTORY_ROOT)
        items = _api.result_items(result)
        beta = next(item for item in items if (_api.item_value(item, "name") or "").startswith("Beta"))
        self.assertEqual("generated", _api.item_value(beta, "source"))

    def test_collects_declared_aliases(self):
        result = _api.build_inventory(INVENTORY_ROOT)
        items = _api.result_items(result)
        alpha = next(item for item in items if (_api.item_value(item, "name") or "").startswith("Alpha"))
        self.assertEqual(["alpha", "a"], _api.item_value(alpha, "aliases"))
