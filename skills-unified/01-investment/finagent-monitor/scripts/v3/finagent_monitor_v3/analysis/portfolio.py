from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_DEFAULT_PORTFOLIO_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "portfolio.sample.json"
)

A_SHARE_CODEC = re.compile(r"\b\d{6}\b")
US_TICKER_CODEC = re.compile(r"\b[A-Z]{2,5}\b")
FINANCIAL_CONTEXT_TERMS = frozenset(
    {
        "stock",
        "stocks",
        "share",
        "shares",
        "ticker",
        "tickers",
        "position",
        "positions",
        "holding",
        "holdings",
        "portfolio",
        "fund",
        "funds",
        "market",
        "markets",
        "price",
        "prices",
        "bid",
        "ask",
        "trading",
        "trade",
        "earnings",
        "dividend",
        "analyst",
        "report",
        "investment",
        "capital",
        "valuation",
        "buy",
        "sell",
        "short",
        "long",
        "ipo",
        "etf",
        "nasdaq",
        "nyse",
        "financial",
        "institution",
        "news",
        "buyback",
        "signal",
        "alert",
        "a股",
        "美股",
        "港股",
        "财报",
        "业绩",
        "估值",
        "仓位",
        "持仓",
        "买入",
        "卖出",
        "增持",
        "减持",
        "调研",
        "调仓",
        "龙虎",
        "盘中",
        "评级",
    }
)
FINANCIAL_CONTEXT_WINDOW = 40
NOISE_TICKERS = {
    "CO",
    "GCC",
    "USD",
    "CNY",
    "HTTP",
    "HTTPS",
    "NEWS",
    "LIVE",
    "PHOTO",
    "VIDEO",
    "ETF",
    "CEO",
    "CFO",
    "IPO",
    "USD",
    "CNY",
}


def load_portfolio(path: Path | None = None) -> dict[str, Any]:
    """Return a safe portfolio dict with positions and theme keywords."""
    target = Path(path) if path is not None else _DEFAULT_PORTFOLIO_PATH
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"positions": [], "themes": {}}

    return {
        "positions": _normalize_positions(raw.get("positions")),
        "themes": _normalize_themes(raw.get("themes")),
    }


def infer_tickers(text: str, portfolio: dict[str, Any] | None = None) -> list[str]:
    """Extract A-share six-digit strings and uppercase US tickers from text."""
    if not text:
        return []

    normalized = str(text)
    lower_text = normalized.lower()
    portfolio_set: set[str] = set()
    if portfolio and isinstance(portfolio, dict):
        for p in portfolio.get("positions", []):
            if isinstance(p, dict):
                t = str(p.get("ticker") or "").upper().strip()
                if t:
                    portfolio_set.add(t)

    hits: set[str] = set()
    hits.update(match.group(0) for match in A_SHARE_CODEC.finditer(normalized))
    for match in US_TICKER_CODEC.finditer(normalized.upper()):
        token = match.group(0)
        if token in NOISE_TICKERS:
            continue
        if token in portfolio_set:
            hits.add(token)
            continue
        if len(token) < 3:
            continue
        if len(token) == 3 and not _has_ticker_style_context(normalized, match.start(), match.end()):
            continue
        if _has_financial_context(lower_text, match.start(), match.end()):
            hits.add(token)
    return sorted(hits)


def score_portfolio_relevance(
    text: str,
    categories: list[str],
    link_summary: str,
    portfolio: dict[str, Any],
) -> dict[str, Any]:
    """Score how tightly text and summary align with a portfolio."""
    text_value = str(text or "").strip()
    summary_value = str(link_summary or "").strip()
    search_text = " ".join(part for part in (text_value, summary_value) if part)
    search_lower = search_text.lower()
    search_upper = search_text.upper()

    matched_positions: list[dict[str, str]] = []
    seen_tickers: set[str] = set()
    for entry in portfolio.get("positions", []):
        ticker = str(entry.get("ticker") or "").upper()
        if not ticker:
            continue
        name = str(entry.get("name") or "").strip()
        aliases = [str(alias).strip() for alias in entry.get("aliases") or [] if alias]

        found = False
        if ticker in search_upper:
            found = True
        elif name and name.lower() in search_lower:
            found = True
        else:
            for alias in aliases:
                if alias and alias.lower() in search_lower:
                    found = True
                    break

        if found and ticker not in seen_tickers:
            seen_tickers.add(ticker)
            matched_positions.append(
                {
                    "ticker": ticker,
                    "name": name,
                    "type": str(entry.get("type") or "").strip(),
                }
            )

    themes_data = portfolio.get("themes", {}) or {}
    matched_themes: list[str] = []
    lower_categories = {cat.lower() for cat in (categories or []) if cat}
    for theme, keywords in themes_data.items():
        keyword_list = [kw for kw in keywords if isinstance(kw, str)]
        theme_lower = str(theme).lower()
        if theme_lower in lower_categories:
            matched_themes.append(theme)
            continue

        if any(keyword.lower() in search_lower for keyword in keyword_list):
            matched_themes.append(theme)

    inferred_tickers = infer_tickers(text_value, portfolio=portfolio)

    relevance_score = _compute_score(matched_positions, matched_themes, lower_categories)

    return {
        "relevance_score": round(relevance_score, 3),
        "matched_positions": matched_positions,
        "matched_themes": matched_themes,
        "inferred_tickers": inferred_tickers,
    }


def _compute_score(
    positions: list[Any], themes: list[Any], categories: set[str]
) -> float:
    """Translate matches into a normalized score."""
    if positions:
        return min(1.0, 0.72 + min(len(positions), 3) * 0.07)
    if themes:
        return min(1.0, 0.45 + min(len(themes), 3) * 0.06)
    if categories:
        return min(1.0, 0.3 + min(len(categories), 3) * 0.04)
    return 0.18


def _has_financial_context(text: str, start: int, end: int) -> bool:
    """Detect whether financial keywords are near the candidate ticker."""
    if not isinstance(text, str) or start < 0 or end > len(text):
        return False
    window_start = max(0, start - FINANCIAL_CONTEXT_WINDOW)
    window_end = min(len(text), end + FINANCIAL_CONTEXT_WINDOW)
    window_text = text[window_start:window_end]
    return any(term in window_text for term in FINANCIAL_CONTEXT_TERMS)


def _has_ticker_style_context(text: str, start: int, end: int) -> bool:
    """Require explicit ticker-like formatting for short (3-char) tokens."""
    if not isinstance(text, str) or start < 0 or end > len(text):
        return False

    before = text[start - 1] if start > 0 else ""
    after = text[end] if end < len(text) else ""
    if before == "$":
        return True
    if before == "(" and after == ")":
        return True

    window_start = max(0, start - 6)
    window_end = min(len(text), end + 8)
    window = text[window_start:window_end].lower()
    token = text[start:end].lower()
    return f"{token} us" in window or f"{token}.us" in window


def _normalize_positions(raw_positions: Any) -> list[dict[str, Any]]:
    """Guard against malformed position data."""
    if not isinstance(raw_positions, list):
        return []

    safe_positions: list[dict[str, Any]] = []
    for item in raw_positions:
        if not isinstance(item, dict):
            continue
        ticker = str(item.get("ticker") or "").upper().strip()
        if not ticker:
            continue

        name = str(item.get("name") or "").strip()
        aliases = [str(alias).strip() for alias in item.get("aliases") or [] if alias]
        safe_positions.append(
            {
                "ticker": ticker,
                "name": name,
                "aliases": aliases,
                "type": str(item.get("type") or "").strip(),
            }
        )
    return safe_positions


def _normalize_themes(raw_themes: Any) -> dict[str, list[str]]:
    """Ensure themes map to lowercase keyword lists."""
    if not isinstance(raw_themes, dict):
        return {}

    normalized: dict[str, list[str]] = {}
    for theme, keywords in raw_themes.items():
        if not theme:
            continue
        candidates = keywords if isinstance(keywords, (list, tuple)) else [keywords]
        keyword_list: list[str] = []
        for keyword in candidates or []:
            keyword_text = str(keyword or "").strip()
            if keyword_text:
                keyword_list.append(keyword_text.lower())
        if keyword_list:
            normalized[str(theme)] = keyword_list
    return normalized
