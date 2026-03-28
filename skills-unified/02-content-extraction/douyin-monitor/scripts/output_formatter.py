#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Output formatting helpers for douyin-monitor."""

from __future__ import annotations

import json
from typing import Any


def to_json(data: dict[str, Any]) -> str:
    """Render UTF-8 JSON for stdout."""
    return json.dumps(data, ensure_ascii=False, indent=2)
