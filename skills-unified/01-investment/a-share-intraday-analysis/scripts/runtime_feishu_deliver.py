#!/usr/bin/env python3
"""Deterministic, idempotent Feishu Card 2.0 delivery for public intraday snapshots.

Consumes public market/card JSON only. Enforces:
  * Pre-send privacy gate covering PRIVATE_FIELDS, static forbidden tokens, and
    optional dynamic fingerprints from a read-only portfolio.sqlite (never printed)
  * Card 2.0 structural & 30 KB UTF-8 size validation
  * fcntl.flock exclusive lock + ~/.local/share/modebot-intraday/receipts.jsonl
    (overridable via INTRADAY_RECEIPT_DIR or MODEBOT_INTRADAY_DIR, never inside git)
  * Deterministic idempotency key intraday-YYYYMMDD-HHMM embedded in card footer
  * Pre-send local receipt + server-side message list deduplication, write-ahead
    pending receipt before send, and post-send server verification
  * --dry-run mode running privacy scan, card assembly, and local receipt dedup
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Iterator
from zoneinfo import ZoneInfo

from runtime_calendar import (
    ENV_RUNTIME_DIR,
    _is_inside_git_repo,
    ensure_private_dir,
    resolve_runtime_dir,
)

ENV_RECEIPT_DIR = "INTRADAY_RECEIPT_DIR"
ENV_CHAT_ID = "FEISHU_INTRADAY_CHAT_ID"
RECEIPT_FILE = "receipts.jsonl"
CLI = "lark-cli"
LIST_PAGE_SIZE = "50"
TIMEOUT = 20
MAX_TEXT_BYTES = 30 * 1024
MARKER = "投递幂等键："
SHANGHAI = ZoneInfo("Asia/Shanghai")

# Structured private JSON keys (exact key matching only; intentionally excludes `raw` / `raw_count`).
PRIVATE_FIELDS: tuple[str, ...] = (
    "account", "account_id", "quantity", "cost", "market_value", "pnl",
    "profit", "liability", "broker", "cash", "position_id",
    "hold_rate", "hold_profit", "t1_cost", "t1_cost_est_pnl", "t1_cost_est_pnl_pct",
    "available_cash", "total_asset", "total_assets",
    "position_market_value", "weight_pct", "unrealized_pnl", "unrealized_pnl_pct",
    "day_pnl", "portfolio_day_pct", "portfolio_day_pnl", "total_holdings_mv",
    "defense_levels", "top_draggers",
    "entry_zone", "invalidation_price", "max_weight_pct", "exit_price",
    "entry_contract", "cooldown_exit", "trade_lifecycle",
    "lifecycle_overlay", "contract_id", "contract_status", "cooldown_id",
    "cooldown_exit_price", "cooldown_until_trade_date", "t_trading_ban",
    "open_contract_ids", "active_cooldown",
    "cost_price", "peak_price", "peak_pnl_pct", "hard_stop_price", "t_plus_1_locked",
    "trailing_profit_stop", "profit_take_partial", "time_stop_due",
)

# High-specificity technical private identifiers that never appear in public market prose.
STATIC_FORBIDDEN_TOKENS: tuple[str, ...] = (
    "#sec-6",
    "b-ledger",
    "portfolio-sync",
    'class="sensitive"',
    "data-privacy",
    "rzrqFundKey",
    "fund_key",
    "account_id",
    "position_id",
    "hold_profit",
    "hold_rate",
    "t1_cost",
    "t1_cost_est_pnl",
    "t1_cost_est_pnl_pct",
    "available_cash",
    "total_asset",
    "total_assets",
    "position_market_value",
    "unrealized_pnl",
    "unrealized_pnl_pct",
    "day_pnl",
    "portfolio_day_pct",
    "portfolio_day_pnl",
    "total_holdings_mv",
    "defense_levels",
    "top_draggers",
    "entry_zone",
    "invalidation_price",
    "max_weight_pct",
    "exit_price",
    "entry_contract",
    "cooldown_exit",
    "trade_lifecycle",
    "lifecycle_overlay",
    "contract_id",
    "contract_status",
    "cooldown_id",
    "cooldown_exit_price",
    "cooldown_until_trade_date",
    "t_trading_ban",
    "open_contract_ids",
    "active_cooldown",
    "cost_price",
    "peak_price",
    "peak_pnl_pct",
    "hard_stop_price",
    "t_plus_1_locked",
    "trailing_profit_stop",
    "profit_take_partial",
    "time_stop_due",
)

# High-confidence Chinese private portfolio phrases.
CHINESE_PRIVATE_PHRASES: tuple[str, ...] = (
    "持仓成本",
    "可用现金",
    "总资产",
    "账户浮盈",
    "账户浮亏",
    "融资负债",
    "持仓市值",
    "可用资金",
    "持股数量",
    "账户余额",
    "资金账号",
    "券商账号",
    "持仓明细",
    "个股浮盈",
    "当日盈亏",
    "浮盈亏",
    "持仓行动卡片",
    "组合负 Alpha",
    "组合当日加权",
    "持仓防守位",
    "反抽减仓区",
    "破位失效位",
    "契约状态",
    "开仓契约",
    "已破契约失效位",
    "冷静期提示",
    "上次退出价",
    "硬止损参考位",
    "跨日移动止盈",
    "分批止盈提示",
)

_PRIVATE_KEY_SET = frozenset(k.lower() for k in PRIVATE_FIELDS) | frozenset({
    "positions", "holdings", "rzrqfundkey", "fund_key",
})
_PRIVATE_CONTEXT_RE = re.compile(
    r"(?:持仓|成本|股数|仓位|浮盈|浮亏|买入均价|卖出均价|持股|账户|负债|市值占比)"
)


class DeliveryError(Exception):
    """Delivery failed or refused before/after sending."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def resolve_receipt_dir(override: str | Path | None = None) -> Path:
    if override is not None:
        target = Path(override).expanduser().resolve()
    elif os.environ.get(ENV_RECEIPT_DIR):
        target = Path(os.environ[ENV_RECEIPT_DIR]).expanduser().resolve()
    else:
        target = resolve_runtime_dir(env_var=ENV_RUNTIME_DIR)
    if _is_inside_git_repo(target):
        raise ValueError(f"receipt directory must be outside any git repository: {target}")
    return target


def make_idempotency_key(trade_date: str, slot: str) -> str:
    """Build deterministic idempotency key intraday-YYYYMMDD-HHMM."""
    clean_date = trade_date.strip().replace("-", "")
    if not re.fullmatch(r"\d{8}", clean_date):
        raise ValueError(f"invalid trade_date for idempotency key: {trade_date!r}")
    slot_clean = slot.strip().lower()
    if slot_clean == "close":
        hhmm = "1500"
    else:
        time_match = re.match(r"^(\d{1,2}):(\d{2})", slot_clean)
        if time_match:
            hhmm = f"{int(time_match.group(1)):02d}{int(time_match.group(2)):02d}"
        else:
            digits = re.sub(r"[^0-9]", "", slot_clean)
            if len(digits) < 4:
                raise ValueError(f"invalid slot for idempotency key: {slot!r}")
            hhmm = digits[:4]
    return f"intraday-{clean_date}-{hhmm}"


def card_json(card: dict[str, Any]) -> str:
    return json.dumps(card, ensure_ascii=False, separators=(",", ":"))


def payload_digest(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def iter_card_texts(node: Any) -> Iterator[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("content", "text") and isinstance(value, str):
                yield value
            else:
                yield from iter_card_texts(value)
    elif isinstance(node, list):
        for child in node:
            yield from iter_card_texts(child)


def _iter_all_keys_and_strings(node: Any) -> Iterator[tuple[str, str]]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield ("key", str(key))
            yield from _iter_all_keys_and_strings(value)
    elif isinstance(node, list):
        for child in node:
            yield from _iter_all_keys_and_strings(child)
    elif isinstance(node, str):
        yield ("str", node)


def _is_high_entropy_value_fp(val: str) -> bool:
    if len(val) < 6 or not any(ch.isdigit() for ch in val):
        return False
    # Avoid matching round public numbers like "100000" or "500000" without decimals.
    digits_only = val.replace(",", "")
    if digits_only.isdigit() and digits_only.endswith("000"):
        return False
    return True


def extract_dynamic_fingerprints(portfolio_db: str | Path) -> list[str]:
    """Read high-specificity private identifiers from portfolio.sqlite in read-only mode.

    Fingerprints are kept strictly in memory and never logged or printed.
    Returns:
      * Account IDs and high-precision value strings as direct fingerprints
      * Holding code/6-digit base/name entries prefixed with `holding:` for context-window matching
    """
    db_path = Path(portfolio_db).expanduser()
    if not db_path.is_file():
        return []
    fingerprints: set[str] = set()
    try:
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
            tables = {
                row[0]
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if "observed_snapshots" in tables:
                rows = conn.execute(
                    """
                    SELECT s.account, s.payload
                    FROM observed_snapshots s
                    INNER JOIN (
                        SELECT account, MAX(date || '#' || printf('%012d', run_id)) AS latest_key
                        FROM observed_snapshots
                        GROUP BY account
                    ) latest
                    ON s.account = latest.account
                    AND (s.date || '#' || printf('%012d', s.run_id)) = latest.latest_key
                    """
                ).fetchall()
                for account, payload_raw in rows:
                    if isinstance(account, str) and len(account.strip()) >= 5:
                        fingerprints.add(account.strip())
                    try:
                        payload = json.loads(payload_raw)
                    except (TypeError, json.JSONDecodeError):
                        continue
                    if isinstance(payload, dict):
                        acct = payload.get("account_id")
                        if isinstance(acct, str) and len(acct.strip()) >= 5:
                            fingerprints.add(acct.strip())
                        for pos in payload.get("positions") or []:
                            if not isinstance(pos, dict):
                                continue
                            val = str(pos.get("value") or "").strip()
                            if _is_high_entropy_value_fp(val):
                                fingerprints.add(val)
                            thscode = str(pos.get("thscode") or "").strip()
                            if len(thscode) >= 6:
                                fingerprints.add(f"holding:{thscode}")
                                base6 = thscode.split(".", 1)[0]
                                if len(base6) == 6 and base6.isdigit():
                                    fingerprints.add(f"holding:{base6}")
                            code = str(pos.get("code") or "").strip()
                            if len(code) >= 6:
                                fingerprints.add(f"holding:{code}")
                            name = str(pos.get("name") or "").strip()
                            if len(name) >= 2:
                                fingerprints.add(f"holding:{name}")
    except sqlite3.Error:
        return []
    return sorted(fingerprints, key=len, reverse=True)


def _holding_matches_with_context(text: str, holding_tok: str, window: int = 40) -> bool:
    lower_text = text.lower()
    lower_tok = holding_tok.lower()
    start = 0
    while True:
        idx = lower_text.find(lower_tok, start)
        if idx < 0:
            return False
        left = max(0, idx - window)
        right = min(len(text), idx + len(holding_tok) + window)
        if _PRIVATE_CONTEXT_RE.search(text[left:right]):
            return True
        start = idx + len(holding_tok)


def scan_privacy(
    payload: Any,
    *,
    dynamic_fingerprints: list[str] | None = None,
) -> list[str]:
    """Scan payload or card using structured JSON keys, high-confidence Chinese phrases, and dynamic fingerprints.

    Intentionally avoids bare English word matches like `raw`, `cost`, `profit`, `cash`, or `broker`
    inside free-form text so public fields such as `raw_count` or `01_sources/raw/` are never false-blocked.
    """
    hits: list[str] = []
    for kind, text in _iter_all_keys_and_strings(payload):
        if kind == "key":
            if text.lower() in _PRIVATE_KEY_SET:
                hits.append(f"private-key:{text}")
            continue
        lower_text = text.lower()
        for token in STATIC_FORBIDDEN_TOKENS:
            if token.lower() in lower_text:
                hits.append(f"static-token:{token}")
        for phrase in CHINESE_PRIVATE_PHRASES:
            if phrase in text:
                hits.append(f"private-phrase:{phrase}")
        if dynamic_fingerprints:
            for fp in dynamic_fingerprints:
                if not fp:
                    continue
                if fp.startswith("holding:"):
                    holding_tok = fp[len("holding:"):]
                    if holding_tok and _holding_matches_with_context(text, holding_tok):
                        # Never include the fingerprint value in any error message or log.
                        hits.append("dynamic-holding-fingerprint-hit")
                        break
                elif fp.lower() in lower_text:
                    # Never include the fingerprint value in any error message or log.
                    hits.append("dynamic-fingerprint-hit")
                    break
    return sorted(set(hits))


def card_defect(card: Any) -> str | None:
    """Validate Card 2.0 structure (mirrors a-share-auction-analysis/scripts/deliver.py)."""
    if not isinstance(card, dict):
        return "卡片不是 JSON 对象"
    for name in ("config", "header", "elements"):
        if name not in card:
            return f"卡片缺少 {name}"
    title = (card.get("header") or {}).get("title") if isinstance(card.get("header"), dict) else None
    if (
        not isinstance(title, dict)
        or title.get("tag") != "plain_text"
        or not isinstance(title.get("content"), str)
        or not title["content"].strip()
    ):
        return "卡片 header.title 必须是非空 plain_text"
    elements = card["elements"]
    if not isinstance(elements, list) or not elements:
        return "卡片 elements 必须是非空数组"
    for element in elements:
        if not isinstance(element, dict) or element.get("tag") not in ("div", "hr"):
            return "卡片元素只能是 div 或 hr"
        if element["tag"] == "hr":
            continue
        text = element.get("text")
        if not isinstance(text, dict) or text.get("tag") != "lark_md":
            return "卡片文本元素只能是 lark_md"
        if not isinstance(text.get("content"), str) or not text["content"].strip():
            return "卡片文本元素 content 必须是非空字符串"
    return None


def build_public_card(snapshot: dict[str, Any], key: str) -> dict[str, Any]:
    """Build a Card 2.0 object from a public market snapshot (or reuse a supplied card)."""
    if isinstance(snapshot.get("card"), dict):
        card = json.loads(json.dumps(snapshot["card"], ensure_ascii=False))
        footer_text = f"{MARKER}{key}"
        if not any(key in t for t in iter_card_texts(card)):
            card.setdefault("elements", []).append({"tag": "hr"})
            card["elements"].append({
                "tag": "div",
                "text": {"tag": "lark_md", "content": footer_text},
            })
        return card

    trade_date = snapshot.get("trade_date", "unknown")
    slot = snapshot.get("slot", "00:00")
    mode = snapshot.get("mode", "breadth")
    breadth = snapshot.get("breadth") or {}
    pools = snapshot.get("pools") or {}
    flags = snapshot.get("flags") or {}
    indices = snapshot.get("indices") or []
    gaps = snapshot.get("gaps") or []

    title = f"A股盘中公共盘面 | {trade_date} {slot} ({mode})"
    idx_lines = []
    for row in indices[:6]:
        if isinstance(row, dict) and row.get("name"):
            pct = row.get("change_pct")
            pct_str = f"{pct:+.2f}%" if isinstance(pct, (int, float)) else "N/A"
            idx_lines.append(f"{row['name']} {pct_str}")

    breadth_line = (
        f"涨 {breadth.get('up', 'N/A')} / 跌 {breadth.get('down', 'N/A')} / "
        f"平 {breadth.get('flat', 'N/A')} | 中位数 {breadth.get('median_pct', 'N/A')}% | "
        f"有效样本 {breadth.get('valid_count', 'N/A')}"
    )
    pool_line = (
        f"涨停 {pools.get('limit_up_count', 'N/A')} | 跌停 {pools.get('limit_down_count', 'N/A')} | "
        f"炸板 {pools.get('limit_break_count', 'N/A')} | 炸板率 {pools.get('break_rate', 'N/A')}"
    )
    p2_display = (
        f"{flags['promotion_2plus_rate']}"
        if flags.get("promotion_2plus_rate") is not None
        else flags.get("promotion_2plus_status", "unverified")
    )
    if flags.get("promotion_2plus_provisional"):
        p2_display = f"{p2_display}(盘中暂定)"
    flag_line = (
        f"宽度红灯={flags.get('red_breadth_hit')} | 接力红灯={flags.get('red_relay_hit', False)} | "
        f"2+晋级率={p2_display}"
    )

    elements: list[dict[str, Any]] = [
        {"tag": "div", "text": {"tag": "lark_md", "content": "**核心指数**\n" + (" | ".join(idx_lines) or "暂无指数数据")}},
        {"tag": "hr"},
        {"tag": "div", "text": {"tag": "lark_md", "content": f"**市场宽度与池子**\n{breadth_line}\n{pool_line}\n{flag_line}"}},
    ]
    if gaps:
        elements.append({"tag": "hr"})
        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": "**数据缺口**\n" + "\n".join(f"- {g}" for g in gaps[:6])},
        })
    elements.append({"tag": "hr"})
    elements.append({
        "tag": "div",
        "text": {
            "tag": "lark_md",
            "content": f"仅供理论学习和理论练习使用，不构成投资建议\n{MARKER}{key}",
        },
    })
    template = "red" if flags.get("any_red_light_hit") else "blue"
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": title},
            "template": template,
        },
        "elements": elements,
    }


def guard_public_payload(
    raw_payload: dict[str, Any],
    card: dict[str, Any],
    *,
    dynamic_fingerprints: list[str] | None = None,
) -> None:
    """Validate structure, privacy (raw + card text), and byte size before sending."""
    raw_hits = scan_privacy(raw_payload, dynamic_fingerprints=dynamic_fingerprints)
    if raw_hits:
        raise DeliveryError("privacy-refused", f"输入载荷命中隐私门禁({','.join(raw_hits[:4])})，拒绝发送")
    defect = card_defect(card)
    if defect:
        raise DeliveryError("privacy-refused", f"卡片预发送校验未通过：{defect}，拒绝发送")
    for text in iter_card_texts(card):
        text_hits = scan_privacy(text, dynamic_fingerprints=dynamic_fingerprints)
        if text_hits:
            raise DeliveryError("privacy-refused", f"卡片文本命中隐私门禁({','.join(text_hits[:4])})，拒绝发送")
    size = len(card_json(card).encode("utf-8"))
    if size > MAX_TEXT_BYTES:
        raise DeliveryError("message-too-long", f"卡片 {size} 字节超过飞书 {MAX_TEXT_BYTES} 字节上限，拒绝发送")


# ---------------------------------------------------------------------- Receipts & Lock

@contextlib.contextmanager
def _delivery_lock(directory: Path) -> Iterator[None]:
    ensure_private_dir(directory)
    lock_path = directory / ".delivery.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _append_receipt_line(directory: Path, record: dict[str, Any]) -> None:
    ensure_private_dir(directory)
    path = directory / RECEIPT_FILE
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_APPEND, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    except OSError as exc:
        raise DeliveryError("receipt-unwritten", f"回执写入失败：{exc}") from exc


def receipt_status(key: str, directory: Path) -> str | None:
    path = directory / RECEIPT_FILE
    if not path.is_file():
        return None
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise DeliveryError("receipt-unwritten", f"回执读取失败：{exc}") from exc
    pending = False
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            rec = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise DeliveryError("receipt-unwritten", "回执损坏，无法确认历史送达，禁止重发") from exc
        if not isinstance(rec, dict):
            continue
        if rec.get("event") == "privacy_refused":
            continue
        if rec.get("idempotency_key") == key:
            if rec.get("verified") is True:
                return "verified"
            pending = True
    return "pending" if pending else None


# ---------------------------------------------------------------------- lark-cli calls

def _run_cli(argv: list[str], runner: Callable[[list[str]], subprocess.CompletedProcess[str]] | None = None) -> subprocess.CompletedProcess[str]:
    try:
        if runner is not None:
            return runner(argv)
        return subprocess.run(argv, text=True, capture_output=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        raise DeliveryError("cli-unavailable", f"lark-cli 调用失败：{exc}") from exc


def _call_cli(
    argv: list[str],
    code: str,
    runner: Callable[[list[str]], subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    completed = _run_cli(argv, runner)
    if completed.returncode != 0:
        raise DeliveryError(code, f"lark-cli {argv[2]} 退出码 {completed.returncode}，未能确认结果")
    try:
        envelope = json.loads(completed.stdout or "")
    except json.JSONDecodeError as exc:
        raise DeliveryError(code, f"lark-cli {argv[2]} 响应不是 JSON，未能确认结果") from exc
    if envelope.get("ok") is not True:
        raise DeliveryError(
            code,
            f"lark-cli {argv[2]} 返回 ok={envelope.get('ok')}: {envelope.get('msg') or envelope.get('error') or '无说明'}",
        )
    return envelope


def _message_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return content
        if isinstance(parsed, dict) and isinstance(parsed.get("text"), str):
            return parsed["text"]
        return content
    return json.dumps(content, ensure_ascii=False) if content is not None else ""


def _find_key(value: Any, wanted: str) -> str | None:
    if isinstance(value, dict):
        for k, child in value.items():
            if k == wanted and isinstance(child, str):
                return child
            found = _find_key(child, wanted)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_key(child, wanted)
            if found:
                return found
    return None


def fetch_messages(
    chat_id: str,
    runner: Callable[[list[str]], subprocess.CompletedProcess[str]] | None = None,
) -> list[dict[str, Any]]:
    envelope = _call_cli(
        [CLI, "im", "+chat-messages-list", "--chat-id", chat_id, "--sort", "desc", "--page-size", LIST_PAGE_SIZE, "--format", "json"],
        "list-unverifiable",
        runner,
    )
    messages = (envelope.get("data") or {}).get("messages")
    if not isinstance(messages, list):
        raise DeliveryError("list-unverifiable", "消息列表响应缺少 messages 数组")
    return messages


def deliver_public_snapshot(
    payload: dict[str, Any],
    *,
    chat_id: str | None = None,
    receipt_dir: str | Path | None = None,
    portfolio_db: str | Path | None = None,
    dry_run: bool = False,
    runner: Callable[[list[str]], subprocess.CompletedProcess[str]] | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Validate privacy, deduplicate via lock+receipt+server, and send Feishu card."""
    trade_date = str(payload.get("trade_date") or "")
    slot = str(payload.get("slot") or "")
    key = str(payload.get("idempotency_key") or make_idempotency_key(trade_date, slot))
    digest = payload_digest(payload)
    directory = resolve_receipt_dir(receipt_dir)
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)

    record: dict[str, Any] = {
        "status": "failed",
        "reason": None,
        "detail": None,
        "idempotency_key": key,
        "artifact_digest": digest,
        "verified": False,
        "dry_run": dry_run,
    }

    fingerprints = extract_dynamic_fingerprints(portfolio_db) if portfolio_db else []

    try:
        card = build_public_card(payload, key)
        guard_public_payload(payload, card, dynamic_fingerprints=fingerprints)
    except DeliveryError as exc:
        if exc.code == "privacy-refused":
            with _delivery_lock(directory):
                try:
                    _append_receipt_line(directory, {
                        "event": "privacy_refused",
                        "idempotency_key": key,
                        "trade_date": trade_date,
                        "reason": exc.code,
                        "recorded_at": current.isoformat(timespec="seconds"),
                    })
                except DeliveryError:
                    pass
        return {**record, "reason": exc.code, "detail": exc.message}

    serialized = card_json(card)

    try:
        with _delivery_lock(directory):
            local_status = receipt_status(key, directory)
            if local_status == "verified":
                return {
                    **record,
                    "status": "skipped",
                    "reason": "already-delivered",
                    "detail": "本地回执已确认该幂等键送达，跳过不重发",
                }
            if local_status == "pending":
                return {
                    **record,
                    "status": "failed",
                    "reason": "send-unverified",
                    "detail": "此前发送状态未知，禁止盲目重发",
                }

            if dry_run:
                return {
                    **record,
                    "status": "dry_run",
                    "reason": None,
                    "detail": "干跑通过：隐私校验、卡片组装与本地回执查重均通过，未调用 lark-cli",
                    "card_bytes": len(serialized.encode("utf-8")),
                }

            resolved_chat = chat_id or os.environ.get(ENV_CHAT_ID)
            if not resolved_chat:
                raise DeliveryError("missing-chat-id", "未提供 --chat-id 或 FEISHU_INTRADAY_CHAT_ID")

            if any(key in _message_text(msg) for msg in fetch_messages(resolved_chat, runner)):
                return {
                    **record,
                    "status": "skipped",
                    "reason": "already-delivered",
                    "detail": "服务端消息列表已存在同一幂等键，跳过不重发",
                }

            _append_receipt_line(directory, {
                "idempotency_key": key,
                "trade_date": trade_date,
                "verified": False,
                "recorded_at": current.isoformat(timespec="seconds"),
            })

            envelope = _call_cli(
                [
                    CLI, "im", "+messages-send",
                    "--as", "bot",
                    "--chat-id", resolved_chat,
                    "--msg-type", "interactive",
                    "--content", serialized,
                ],
                "send-failed",
                runner,
            )
            message_id = _find_key(envelope, "message_id")
            if not message_id:
                raise DeliveryError("send-unverified", "发送响应未返回 message_id，无法确认送达；不重试")

            server_ids = {msg.get("message_id") for msg in fetch_messages(resolved_chat, runner)}
            if message_id not in server_ids:
                raise DeliveryError("verify-failed", "消息列表未回读到刚发送的消息，按失败处理")

            _append_receipt_line(directory, {
                "idempotency_key": key,
                "artifact_digest": digest,
                "trade_date": trade_date,
                "message_id": message_id,
                "delivered_at": current.astimezone(dt.UTC).isoformat(timespec="seconds"),
                "verified": True,
            })
            return {**record, "status": "sent", "verified": True}
    except DeliveryError as exc:
        return {**record, "reason": exc.code, "detail": exc.message}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Idempotent Feishu Card 2.0 delivery for public intraday reports")
    parser.add_argument("--input", default=None, help="Path to public snapshot/card JSON (default stdin)")
    parser.add_argument("--chat-id", default=None, help=f"Target Feishu chat id (default ${ENV_CHAT_ID})")
    parser.add_argument("--receipt-dir", default=None, help=f"Override receipt dir (default ${ENV_RECEIPT_DIR} or ~/.local/share/modebot-intraday)")
    parser.add_argument("--portfolio-db", default=None, help="Optional read-only portfolio.sqlite for dynamic fingerprint blocking")
    parser.add_argument("--dry-run", action="store_true", help="Run privacy gate, card build, and local receipt dedup without sending")
    args = parser.parse_args(argv)

    try:
        payload = (
            json.loads(Path(args.input).read_text(encoding="utf-8"))
            if args.input
            else json.load(sys.stdin)
        )
        result = deliver_public_snapshot(
            payload,
            chat_id=args.chat_id,
            receipt_dir=args.receipt_dir,
            portfolio_db=args.portfolio_db,
            dry_run=args.dry_run,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] in ("sent", "skipped", "dry_run") else 1
    except Exception as exc:
        print(json.dumps({"status": "failed", "reason": "invalid-input", "detail": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
