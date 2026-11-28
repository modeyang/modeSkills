"""Manual source adapter."""

from __future__ import annotations

from typing import Dict

from .base import BaseAdapter


class ManualAdapter(BaseAdapter):
    source_type = "manual"

    def normalize(self, source_uri: str) -> Dict[str, str]:
        return {
            "source_type": self.source_type,
            "source_uri": source_uri,
            "content_hint": source_uri[:120],
        }
