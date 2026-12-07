from __future__ import annotations

from typing import Any


class HqReceiveError(Exception):
    def __init__(self, code: str, message: str, *, extra: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = dict(extra or {})
