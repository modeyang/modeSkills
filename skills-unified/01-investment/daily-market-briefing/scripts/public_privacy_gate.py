#!/usr/bin/env python3
"""Unified public-sharing privacy gate for self-contained HTML/JSON artifacts.

Intended to be executed before publishing any 07:30 / 15:00 / 20:00 report to
public endpoints (e.g. share.orca.dev).

Two enforcement layers:
  1. Static structure & forbidden-token layer:
     Blocks private ledger / section-6 / privacy-toggle / broker-account markers
     while avoiding false positives on ordinary English words like "cost" or
     "quantity" in public equity research.
  2. Dynamic portfolio fingerprint layer (read-only SQLite):
     Reads the latest `observed_snapshots` row from portfolio.sqlite (unless
     `--no-dynamic` is passed) and checks for leaked account IDs or
     holding-name/code co-occurrence with exact quantity/cost/value metrics or
     Chinese portfolio-exposure keywords within a ±120-char window.

Security rule:
  NEVER echo matched source lines, account IDs, holding names, or numeric
  fingerprint values to stdout/stderr/JSON output. Report only file path,
  detection layer, rule category, and 1-based line number.

Zero external dependencies (Python 3.11 standard library only).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any


DEFAULT_PORTFOLIO_DB = Path.home() / ".local/share/investrag-portfolio/portfolio.sqlite"
WINDOW_CHARS = 120
EXIT_OK = 0
EXIT_VIOLATION = 2


@dataclass(frozen=True)
class Finding:
    """Sanitized privacy violation record (strictly free of raw source text)."""

    file: str
    layer: str  # "static" | "dynamic"
    rule: str
    line: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "layer": self.layer,
            "rule": self.rule,
            "line": self.line,
        }


@dataclass(frozen=True)
class HoldingFingerprint:
    """In-memory fingerprint for a single observed holding (never serialized)."""

    code: str
    name: str
    metric_variants: frozenset[str]


@dataclass(frozen=True)
class DynamicFingerprint:
    """In-memory dynamic fingerprint snapshot (never serialized)."""

    checked: bool
    reason: str | None = None
    account_ids: frozenset[str] = field(default_factory=frozenset)
    holdings: tuple[HoldingFingerprint, ...] = ()


# ------------------------------------------------------------------------------
# Static structure & forbidden-marker rules
# ------------------------------------------------------------------------------
STATIC_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("sec6_anchor", re.compile(r"#sec-6(?![0-9A-Za-z_-])", re.IGNORECASE)),
    ("sec6_id", re.compile(r"""\bid\s*=\s*["']sec-6["']""", re.IGNORECASE)),
    ("ledger_badge_class", re.compile(r"\bb-ledger\b", re.IGNORECASE)),
    ("portfolio_sync_marker", re.compile(r"\bportfolio-sync\b", re.IGNORECASE)),
    (
        "sensitive_class",
        re.compile(r"""\bclass\s*=\s*["'][^"']*\bsensitive\b[^"']*["']""", re.IGNORECASE),
    ),
    ("data_privacy_attr", re.compile(r"\bdata-privacy\b", re.IGNORECASE)),
    ("privacy_btn", re.compile(r"\bprivacyBtn\b", re.IGNORECASE)),
    ("rzrq_fund_key", re.compile(r"\brzrqFundKey\b", re.IGNORECASE)),
    ("fund_key", re.compile(r"\bfund_key\b", re.IGNORECASE)),
    ("account_id_key", re.compile(r"\baccount_id\b", re.IGNORECASE)),
)

# Chinese portfolio-exposure keywords that indicate private position disclosure
# when appearing near a known holding name or 6-digit code.
HOLDING_EXPOSURE_KEYWORD_RE = re.compile(
    r"(?:成本价|持仓成本|持仓股数|持仓数量|持仓市值|持有市值|持仓金额|持仓均价|"
    r"浮盈|浮亏|持仓盈亏|账面盈亏|仓位占比|持仓占比|组合占比)"
)

SHORT_INT_CONTEXT_WINDOW = 12
SHORT_INT_CONTEXT_RE = re.compile(
    r"(?:持仓|持有|持股|股数|仓位|加仓|减仓|重仓|轻仓|底仓|建仓|实仓|清仓|"
    r"买|卖|增持|减持|成本|市值|盈亏)"
)
SHORT_INT_UNIT_AFTER_RE = re.compile(r"^\s*(?:股(?![价市指票权份东本])|手|份)")
SHORT_INT_TOKEN_RE = re.compile(r"^\d{1,3}$")

HTML_TAG_RE = re.compile(r"<[^>]+>")


def _line_number_at(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _strip_html_preserving_lines(text: str) -> str:
    """Replace HTML tags with spaces while preserving newline count/positions."""

    def _repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        nl_count = raw.count("\n")
        return ("\n" * nl_count) if nl_count else " "

    return HTML_TAG_RE.sub(_repl, text)


def _format_decimal_with_commas(dec_str: str) -> str:
    sign = ""
    body = dec_str
    if body.startswith(("-", "+")):
        sign, body = body[0], body[1:]
    if "." in body:
        int_part, frac_part = body.split(".", 1)
        if not int_part.isdigit() or len(int_part) < 4:
            return dec_str
        return f"{sign}{int(int_part):,}.{frac_part}"
    if not body.isdigit() or len(body) < 4:
        return dec_str
    return f"{sign}{int(body):,}"


def _numeric_variants(raw_val: Any) -> set[str]:
    """Generate exact raw + trailing-zero-stripped + comma-grouped numeric tokens."""
    if raw_val is None or isinstance(raw_val, bool):
        return set()
    raw_str = str(raw_val).strip().replace(",", "")
    if not raw_str:
        return set()
    try:
        dec = Decimal(raw_str)
    except InvalidOperation:
        return set()
    if dec <= 0:
        return set()

    candidates: set[str] = set()
    # Keep raw representation if purely numeric
    if re.fullmatch(r"\d+(?:\.\d+)?", raw_str):
        candidates.add(raw_str)

    # Strip insignificant trailing zeros without scientific notation
    normalized = format(dec.normalize(), "f")
    if "." in normalized:
        normalized = normalized.rstrip("0").rstrip(".")
    if normalized:
        candidates.add(normalized)

    # If original value had fractional part or was a float, also cover 2dp when exact
    if isinstance(raw_val, float) and dec == dec.quantize(Decimal("0.01")):
        candidates.add(f"{dec:.2f}")

    # Add comma-formatted equivalents for >= 1000 values
    expanded: set[str] = set()
    for token in candidates:
        if len(token.replace(".", "")) < 2:
            continue
        expanded.add(token)
        with_commas = _format_decimal_with_commas(token)
        if with_commas != token:
            expanded.add(with_commas)
    return expanded


def _extract_account_digit_tokens(raw_val: Any) -> set[str]:
    if raw_val is None or isinstance(raw_val, bool):
        return set()
    text = str(raw_val).strip()
    if not text:
        return set()
    return {m.group(0) for m in re.finditer(r"\d{6,}", text)}


def load_dynamic_fingerprint(
    db_path: Path | str | None = None,
    *,
    enabled: bool = True,
) -> DynamicFingerprint:
    """Load latest observed snapshot fingerprint from portfolio-sync SQLite (read-only)."""
    if not enabled:
        return DynamicFingerprint(checked=False, reason="disabled_by_flag")

    resolved_db = Path(
        db_path or os.environ.get("PORTFOLIO_DB") or DEFAULT_PORTFOLIO_DB
    ).expanduser()
    if not resolved_db.is_file():
        return DynamicFingerprint(checked=False, reason="db_not_found")

    try:
        with sqlite3.connect(f"file:{resolved_db}?mode=ro", uri=True) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT account, payload FROM observed_snapshots "
                "ORDER BY date DESC, run_id DESC LIMIT 1"
            ).fetchone()
    except sqlite3.Error as exc:
        return DynamicFingerprint(
            checked=False,
            reason=f"db_error:{type(exc).__name__}",
        )

    if not row or not row["payload"]:
        return DynamicFingerprint(checked=False, reason="no_observed_snapshot")

    try:
        payload = json.loads(row["payload"])
    except (TypeError, json.JSONDecodeError):
        return DynamicFingerprint(checked=False, reason="invalid_snapshot_payload")

    if not isinstance(payload, dict):
        return DynamicFingerprint(checked=False, reason="invalid_snapshot_payload")

    account_ids: set[str] = set()
    account_ids.update(_extract_account_digit_tokens(row["account"]))
    account_ids.update(_extract_account_digit_tokens(payload.get("account_id")))
    account_ids.update(_extract_account_digit_tokens(payload.get("account")))

    holdings: list[HoldingFingerprint] = []
    raw_positions = payload.get("positions")
    if isinstance(raw_positions, list):
        for pos in raw_positions:
            if not isinstance(pos, dict):
                continue
            code_match = re.search(r"\d{6}", str(pos.get("code") or ""))
            code = code_match.group(0) if code_match else ""
            name = str(pos.get("name") or "").strip()
            if len(name) < 2:
                name = ""
            if not code and not name:
                continue
            variants: set[str] = set()
            for field_name in ("quantity", "cost", "value"):
                variants.update(_numeric_variants(pos.get(field_name)))
            holdings.append(
                HoldingFingerprint(
                    code=code,
                    name=name,
                    metric_variants=frozenset(variants),
                )
            )

    if not account_ids and not holdings:
        return DynamicFingerprint(checked=False, reason="empty_snapshot_fingerprint")

    return DynamicFingerprint(
        checked=True,
        reason=None,
        account_ids=frozenset(account_ids),
        holdings=tuple(holdings),
    )


def scan_text_static(text: str, *, file_label: str = "<memory>") -> list[Finding]:
    """Run static structure & forbidden-marker privacy checks on text."""
    findings: list[Finding] = []
    seen: set[tuple[str, int]] = set()
    for rule_name, pattern in STATIC_RULES:
        for match in pattern.finditer(text):
            line = _line_number_at(text, match.start())
            key = (rule_name, line)
            if key not in seen:
                seen.add(key)
                findings.append(
                    Finding(file=file_label, layer="static", rule=rule_name, line=line)
                )
    return findings


def _compile_holding_anchor_pattern(holding: HoldingFingerprint) -> re.Pattern[str] | None:
    parts: list[str] = []
    if holding.name:
        parts.append(re.escape(holding.name))
    if holding.code:
        parts.append(rf"(?<!\d){re.escape(holding.code)}(?!\d)")
    if not parts:
        return None
    return re.compile("|".join(parts))


def _compile_metric_patterns(
    variants: frozenset[str],
) -> tuple[re.Pattern[str] | None, re.Pattern[str] | None]:
    """Split holding numeric fingerprints into strong tokens vs short 1-3 digit integers.

    Strong tokens (>=4 digits or decimals) trigger anywhere within ±WINDOW_CHARS
    of a holding anchor. Short 1-3 digit plain integers (e.g. 200/300/600) require
    a portfolio-context word within ±SHORT_INT_CONTEXT_WINDOW chars to avoid false
    positives on public market prose such as `沪深300`, `200亿`, or `300只`.
    """
    if not variants:
        return None, None
    strong: list[str] = []
    short_ints: list[str] = []
    for token in sorted(variants, key=len, reverse=True):
        if SHORT_INT_TOKEN_RE.fullmatch(token):
            short_ints.append(token)
        else:
            strong.append(token)
    strong_re = (
        re.compile(rf"(?<![0-9.,])(?:{'|'.join(re.escape(v) for v in strong)})(?![0-9])")
        if strong
        else None
    )
    short_re = (
        re.compile(rf"(?<![0-9.,])(?:{'|'.join(re.escape(v) for v in short_ints)})(?![0-9])")
        if short_ints
        else None
    )
    return strong_re, short_re


def _has_contextual_short_int(window: str, short_re: re.Pattern[str]) -> bool:
    wlen = len(window)
    for m in short_re.finditer(window):
        if SHORT_INT_UNIT_AFTER_RE.match(window[m.end() : min(wlen, m.end() + 4)]):
            return True
        c_start = max(0, m.start() - SHORT_INT_CONTEXT_WINDOW)
        c_end = min(wlen, m.end() + SHORT_INT_CONTEXT_WINDOW)
        if SHORT_INT_CONTEXT_RE.search(window[c_start:c_end]):
            return True
    return False


def scan_text_dynamic(
    text: str,
    fingerprint: DynamicFingerprint,
    *,
    file_label: str = "<memory>",
) -> list[Finding]:
    """Run dynamic portfolio fingerprint checks on text (never leaks matched values)."""
    if not fingerprint.checked:
        return []

    findings: list[Finding] = []
    seen: set[tuple[str, int]] = set()

    def _add(rule: str, line: int) -> None:
        key = (rule, line)
        if key not in seen:
            seen.add(key)
            findings.append(
                Finding(file=file_label, layer="dynamic", rule=rule, line=line)
            )

    # 1. Account ID check (6+ digit broker/account number)
    for acc_id in fingerprint.account_ids:
        pat = re.compile(rf"(?<!\d){re.escape(acc_id)}(?!\d)")
        for match in pat.finditer(text):
            _add("dynamic_account_id", _line_number_at(text, match.start()))

    # 2. Holding co-occurrence check on both raw text and HTML-tag-stripped text
    #    (tag-stripping keeps exact line numbers while collapsing verbose HTML
    #    attributes between adjacent table cells).
    views = (text, _strip_html_preserving_lines(text))

    for holding in fingerprint.holdings:
        anchor_re = _compile_holding_anchor_pattern(holding)
        if anchor_re is None:
            continue
        strong_metric_re, short_int_re = _compile_metric_patterns(holding.metric_variants)

        for view in views:
            vlen = len(view)
            for anchor_match in anchor_re.finditer(view):
                w_start = max(0, anchor_match.start() - WINDOW_CHARS)
                w_end = min(vlen, anchor_match.end() + WINDOW_CHARS)
                window = view[w_start:w_end]
                line = _line_number_at(view, anchor_match.start())

                if strong_metric_re is not None and strong_metric_re.search(window):
                    _add("dynamic_holding_metric_cooccurrence", line)
                elif short_int_re is not None and _has_contextual_short_int(window, short_int_re):
                    _add("dynamic_holding_metric_cooccurrence", line)
                if HOLDING_EXPOSURE_KEYWORD_RE.search(window):
                    _add("dynamic_holding_keyword_cooccurrence", line)

    return findings


def check_files(
    files: list[Path],
    *,
    portfolio_db: Path | str | None = None,
    no_dynamic: bool = False,
) -> dict[str, Any]:
    """Check one or more files and return a sanitized structured result dict."""
    fp = load_dynamic_fingerprint(portfolio_db, enabled=not no_dynamic)
    all_findings: list[Finding] = []
    checked_files: list[str] = []

    for path in files:
        file_str = str(path)
        checked_files.append(file_str)
        if not path.is_file():
            all_findings.append(
                Finding(file=file_str, layer="static", rule="file_not_found", line=0)
            )
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            all_findings.append(
                Finding(file=file_str, layer="static", rule="file_read_error", line=0)
            )
            continue
        all_findings.extend(scan_text_static(content, file_label=file_str))
        all_findings.extend(scan_text_dynamic(content, fp, file_label=file_str))

    all_findings.sort(key=lambda f: (f.file, f.line, f.layer, f.rule))
    result: dict[str, Any] = {
        "ok": len(all_findings) == 0,
        "checked_files": checked_files,
        "dynamic_checked": fp.checked,
        "findings": [f.to_dict() for f in all_findings],
    }
    if not fp.checked and fp.reason:
        result["reason"] = fp.reason
    return result


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Unified public-sharing privacy gate for self-contained HTML/JSON "
            "reports before publishing to share.orca.dev."
        )
    )
    parser.add_argument(
        "files",
        nargs="+",
        type=Path,
        help="Target HTML/JSON files to audit before public sharing",
    )
    parser.add_argument(
        "--portfolio-db",
        type=Path,
        default=None,
        help="Path to read-only portfolio.sqlite (default: ~/.local/share/investrag-portfolio/portfolio.sqlite)",
    )
    parser.add_argument(
        "--no-dynamic",
        action="store_true",
        help="Skip dynamic SQLite fingerprint check (static rules only)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON summary (never contains matched source text or fingerprint values)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    result = check_files(
        args.files,
        portfolio_db=args.portfolio_db,
        no_dynamic=args.no_dynamic,
    )

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2), file=sys.stdout)
        if not result["ok"]:
            for item in result["findings"]:
                print(
                    f"[{item['layer']}] {item['file']}:L{item['line']} rule={item['rule']}",
                    file=sys.stderr,
                )
    elif result["ok"]:
        dyn_note = (
            "dynamic=checked"
            if result["dynamic_checked"]
            else f"dynamic=skipped({result.get('reason', 'unknown')})"
        )
        print(
            f"✅ public_privacy_gate passed ({len(result['checked_files'])} file(s), {dyn_note})"
        )
    else:
        print(
            f"❌ public_privacy_gate blocked ({len(result['findings'])} finding(s)):",
            file=sys.stderr,
        )
        for item in result["findings"]:
            print(
                f"  - [{item['layer']}] {item['file']}:L{item['line']} rule={item['rule']}",
                file=sys.stderr,
            )

    return EXIT_OK if result["ok"] else EXIT_VIOLATION


if __name__ == "__main__":
    raise SystemExit(main())
