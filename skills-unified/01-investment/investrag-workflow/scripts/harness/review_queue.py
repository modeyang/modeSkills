"""Review queue convenience wrapper."""

from __future__ import annotations

from typing import Dict, List

from .ledger import HarnessLedger


class ReviewQueue:
    def __init__(self, ledger: HarnessLedger):
        self.ledger = ledger

    def add(self, run_id: str, step_name: str, reason: str) -> None:
        self.ledger.enqueue_review(run_id, step_name, reason)

    def list_open(self) -> List[Dict[str, str]]:
        return self.ledger.list_reviews(status="open")
