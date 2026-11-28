"""Error classification and retry policy."""

from __future__ import annotations

from dataclasses import dataclass

from .models import ErrorResolution


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 2


class ErrorClassifier:
    """Maps runtime failures into operational categories and resolution modes."""

    @staticmethod
    def classify(error_message: str) -> ErrorResolution:
        text = (error_message or "").lower()

        if any(word in text for word in ("timeout", "temporar", "429", "503", "network")):
            return ErrorResolution("Transient", "retry", True)

        if any(word in text for word in ("fallback", "degraded", "empty result")):
            return ErrorResolution("Recoverable", "fallback", False)

        if any(word in text for word in ("review", "ambiguous", "conflict", "judgment")):
            return ErrorResolution("JudgmentRequired", "manual_review", False)

        return ErrorResolution("Deterministic", "drop", False)


def should_retry(category: str, attempt: int, max_attempts: int) -> bool:
    return category == "Transient" and attempt < max_attempts
