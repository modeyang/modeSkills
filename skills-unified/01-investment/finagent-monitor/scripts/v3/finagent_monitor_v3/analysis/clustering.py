from __future__ import annotations

from difflib import SequenceMatcher
import json

from ..models import NormalizedPost
from ..storage import Repository
from ..utils.url import url_domain
from .scoring import build_event_key


class EventClusterer:
    def __init__(
        self,
        repo: Repository,
        similarity_threshold: float = 0.83,
        lookback_hours: int = 48,
        candidate_limit: int = 120,
    ):
        self.repo = repo
        self.similarity_threshold = similarity_threshold
        self.lookback_hours = lookback_hours
        self.candidate_limit = candidate_limit

    def assign_event_key(self, post: NormalizedPost) -> str:
        candidates = self.repo.fetch_recent_event_candidates(
            hours=self.lookback_hours,
            limit=self.candidate_limit,
        )
        if not candidates:
            return build_event_key(post)

        current_domain = url_domain(post.links[0]) if post.links else ""
        current_text = (post.canonical_text or "")[:600]
        if len(current_text) < 8:
            return build_event_key(post)

        best_key = ""
        best_score = 0.0

        for cand in candidates:
            cand_text = str(cand.get("canonical_text") or "")[:600]
            if len(cand_text) < 8:
                continue

            sim = SequenceMatcher(None, current_text, cand_text).ratio()

            cand_domain = ""
            links_json = cand.get("links_json")
            if links_json:
                try:
                    links = json.loads(links_json)
                except json.JSONDecodeError:
                    links = []
                if isinstance(links, list) and links:
                    cand_domain = url_domain(str(links[0]))

            if current_domain and cand_domain and current_domain == cand_domain:
                sim += 0.10

            if sim > best_score:
                best_score = sim
                best_key = str(cand.get("event_key") or "")

        if best_key and best_score >= self.similarity_threshold:
            return best_key

        return build_event_key(post)
