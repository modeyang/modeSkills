#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Shared error types for douyin-monitor."""


class MonitorError(Exception):
    """Structured exception with a stable error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}
