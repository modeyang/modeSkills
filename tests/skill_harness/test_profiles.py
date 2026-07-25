from __future__ import annotations

import unittest

import _api


class ProfileResolutionTests(unittest.TestCase):
    def test_profile_override_wins_over_core_defaults(self):
        resolved = _api.normalize_mapping(
            _api.resolve_profile(
                {"mode": "core", "timeout": 10, "budget_tokens": 500},
                {"timeout": 30},
                {},
            )
        )
        self.assertEqual(30, resolved.get("timeout"))

    def test_core_values_fill_missing_override_fields(self):
        resolved = _api.normalize_mapping(
            _api.resolve_profile(
                {"mode": "core", "timeout": 10, "budget_tokens": 500},
                {"timeout": 30},
                {},
            )
        )
        self.assertEqual("core", resolved.get("mode"))

    def test_budget_overrides_replace_profile_budget(self):
        resolved = _api.normalize_mapping(
            _api.resolve_profile(
                {"mode": "core", "timeout": 10, "budget_tokens": 500},
                {"timeout": 30},
                {"budget_tokens": 1200},
            )
        )
        self.assertEqual(1200, resolved.get("budget_tokens"))
