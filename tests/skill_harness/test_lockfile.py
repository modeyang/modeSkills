from __future__ import annotations

import hashlib
import unittest
from pathlib import Path

import _api


INVENTORY_ROOT = Path(__file__).with_name("fixtures") / "inventory"


class LockfileContractTests(unittest.TestCase):
    def test_returns_same_lock_hash_for_repeated_builds(self):
        first = _api.normalize_mapping(_api.build_lock(INVENTORY_ROOT))
        second = _api.normalize_mapping(_api.build_lock(INVENTORY_ROOT))
        self.assertEqual(first.get("lock_hash") or first.get("hash"), second.get("lock_hash") or second.get("hash"))

    def test_uses_sha256_for_fixture_file_hashes(self):
        result = _api.normalize_mapping(_api.build_lock(INVENTORY_ROOT))
        entries = result.get("entries") or result.get("items") or []
        hashes_by_path = {
            (entry.get("path") or entry.get("relative_path")): (entry.get("sha256") or entry.get("hash"))
            for entry in entries
            if isinstance(entry, dict)
        }
        expected = hashlib.sha256(
            (INVENTORY_ROOT / "alpha" / "SKILL.md").read_bytes()
        ).hexdigest()
        self.assertEqual(expected, hashes_by_path.get("alpha/SKILL.md"))

    def test_emits_stable_sorted_entry_paths(self):
        result = _api.normalize_mapping(_api.build_lock(INVENTORY_ROOT))
        entries = result.get("entries") or result.get("items") or []
        paths = [
            entry.get("path") or entry.get("relative_path")
            for entry in entries
            if isinstance(entry, dict)
        ]
        self.assertEqual(sorted(paths), paths)
