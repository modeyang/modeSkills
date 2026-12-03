#!/usr/bin/env python3
"""T+1 裁决和补推。默认干跑，--apply 写入，--apply --repush 可重试补推。"""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import nullcontext
from datetime import date, datetime, timedelta
from pathlib import Path

from feishu_signal_pusher import send_signal
from market_data import (
    ARCHIVE_TIME,
    SHANGHAI,
    MarketDataProvider,
    closed_bars,
    closed_snapshot,
    market_time,
)
from push_gate import (
    STATUS_VERDICT,
    DecisionLogger,
    GateDecision,
    PipelineResult,
    SignalContext,
    build_signal_context,
    evaluate_push_gates,
    is_shadow_run,
    load_gate_config,
    pending_path,
    rollout_bucket,
    signal_lock,
    strongest,
    target_metrics,
    update_frontmatter,
)


def _workday_age(signal_date: str, now: datetime) -> int:
    # 只排除周末的保守兜底：数信号日之后、截至最近已收盘日的工作日。
    # 长假无法离线识别；有行情时以实际已收盘交易日数为准，此兜底仅用于无行情场景。
    start = date.fromisoformat(signal_date)
    last = now.date() if now.time() >= ARCHIVE_TIME else now.date() - timedelta(days=1)
    return sum(1 for offset in range(1, max((last - start).days, 0) + 1)
               if (start + timedelta(days=offset)).weekday() < 5)


def adjudicate(ctx: SignalContext, provider: MarketDataProvider, thresholds: dict,
               reference_bars: list | None = None) -> tuple[str, str, list[dict]]:
    now = ctx.eval_time
    signal_date = ctx.signal_date
    if signal_date is None:
        modified = datetime.fromtimestamp(ctx.signal_path.stat().st_mtime, SHANGHAI)
        signal_date = modified.date().isoformat()
    if signal_date >= now.date().isoformat():
        return "gray", "await_next_closed_session", []
    index_bars = closed_bars(reference_bars if reference_bars is not None else
                             provider.get_kline("000001", "SH", signal_date, now) or [], now)
    histories = [(target, closed_bars(provider.get_kline(target.code, target.suffix, signal_date, now) or [], now))
                 for target in ctx.targets]
    # 缺指数时，以可用的标的日 K 提供交易日证据。有数据但当天尚未归档时继续等待。
    calendar = index_bars or [row for _, history in histories for row in history]
    sessions = sorted({row[0] for row in calendar if row[0] > signal_date})
    age = len(sessions) if calendar else _workday_age(signal_date, now)
    expired = age >= thresholds["max_wait_trading_days"]
    metrics = []
    for target, bars in histories:
        snapshot = None
        if ctx.signal_date and sessions:
            index = next((i for i, row in enumerate(bars) if row[0] == sessions[0]), -1)
            snapshot = closed_snapshot(target.code, target.suffix, bars, index)
        if snapshot is not None:
            quiet = (snapshot.vol_ratio < thresholds["unreacted_vr_lt"]
                     and snapshot.chg_pct < thresholds["unreacted_chg_lt"])
            status, rule = ("unreacted", "t1_quiet") if quiet else ("reacting", "t1_reacting")
        elif expired:
            status, rule = "reacting", "max_wait_trading_days"
        else:
            status, rule = "gray", "await_complete_t1_bar"
        metrics.append(target_metrics(target, snapshot, status, rule))
    if not metrics:
        return ("reacting", "max_wait_trading_days", []) if expired else ("gray", "await_targets", [])
    verdict = strongest(STATUS_VERDICT[row["target_verdict"]] for row in metrics)
    status = {"veto": "reacting", "defer": "gray", "allow": "unreacted"}[verdict]
    reason = next(row["rule"] for row in metrics if row["target_verdict"] == status)
    return status, reason, metrics


def _is_pending(ctx: SignalContext) -> bool:
    return not ctx.pushed and (ctx.existing_price_status == "gray" or ctx.repush_pending
                               or ctx.existing_price_status is None and pending_path(ctx.signal_path).exists())


def _process_signal(ctx: SignalContext, kb_root: Path, config: dict, provider: MarketDataProvider,
                    logger: DecisionLogger, *, dry_run: bool, repush: bool) -> dict | None:
    if not _is_pending(ctx):
        return None
    sig, now = ctx.signal_path, ctx.eval_time
    sidecar = pending_path(sig)
    entry: dict = {"file": sig.name}
    shadow = None
    bucket = rollout_bucket(ctx, config)
    reaction = config["gates"]["market_reaction_gate"]
    metrics = []
    if not ctx.admitted:
        status, reason = "reacting", "tier_gate"
    elif ctx.repush_pending:
        if ctx.existing_price_status == "gray":
            status, reason, metrics = adjudicate(ctx, provider, reaction["t1_adjudication"])
        else:
            status = "unreacted" if ctx.existing_price_status == "unreacted" else "reacting"
            reason = "repush_retry" if status == "unreacted" else "repush_status_changed"
    else:
        status, reason, metrics = adjudicate(ctx, provider, reaction["t1_adjudication"])
    entry.update(verdict=status, reason=reason, targets=metrics)
    pushed, push_result = False, "not_attempted"
    try:
        if ctx.admitted and not dry_run:
            if sidecar.exists() and ctx.existing_price_status is None:
                update_frontmatter(sig, {"price_status": "gray", "price_status_source": "fail_closed",
                                         "fact_status": "unverified"}, missing_only=True)
                entry["recovered_from"] = "pending-gray"
            if sidecar.exists():
                sidecar.unlink()
            if status != "gray" and not ctx.repush_pending:
                update_frontmatter(sig, {"price_status": status,
                                         "price_status_repush_pending": "true" if status == "unreacted" and repush else None})
                entry["applied"] = True
            if status == "unreacted" and repush:
                current = build_signal_context(sig, sig.read_text(encoding="utf-8"), config, now)
                push_gate = evaluate_push_gates(current, config, provider)
                if current.admitted and not current.pushed and push_gate.final_verdict == "allow":
                    pushed, push_result = send_signal(current, kb_root, repush=True)
                    entry.update(repushed=pushed, push_result=push_result)
                if not pushed and push_gate.final_verdict != "allow":
                    push_result = f"repush_gate_{push_gate.final_verdict}"
                shadow = push_gate
    except (OSError, ValueError) as exc:
        entry["error"] = type(exc).__name__
        push_result = "state_update_failed"
        print(f"gray state update failed for {sig.name}: {exc}", file=sys.stderr)
    raw_verdict = STATUS_VERDICT[status]
    gate = "tier_gate" if not ctx.admitted else "t1_adjudication"
    verdict = strongest([raw_verdict, shadow.final_verdict] if shadow else [raw_verdict])
    details = [GateDecision(gate, "dry_run" if dry_run and ctx.admitted else "enforce", raw_verdict, raw_verdict, reason)]
    if shadow:
        details.extend(shadow.decisions)
    result = PipelineResult(verdict, verdict, [d.gate_name for d in details if d.effective_verdict == verdict],
                            details, metrics, bucket, dry_run)
    logger.append(ctx, result, pushed=pushed, event_type="t1_adjudication", push_result=push_result)
    return entry


def main(argv: list[str] | None = None, *, now: datetime | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kb-root", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--repush", action="store_true", help="裁决后补推或重试待补推信号")
    args = parser.parse_args(argv)
    kb_root = Path(args.kb_root).expanduser().resolve()
    try:
        config = load_gate_config()
    except (OSError, ValueError, OverflowError, RecursionError) as exc:
        print(f"push gate config invalid: {exc}", file=sys.stderr)
        # 既有 gray 和重试标记继续留存，待配置修复再处理。
        print(json.dumps({"status": "failed", "summary": "config_invalid_fail_closed"}))
        return 1
    provider = MarketDataProvider(config["market_data"])
    logger = DecisionLogger(config, kb_root)
    now = market_time(now)
    results = []
    for sig in sorted((kb_root / "03_memory" / "signals").glob("*.md")):
        try:
            ctx = build_signal_context(sig, sig.read_text(encoding="utf-8"), config, now)
            if not _is_pending(ctx):
                continue
            dry_run = (not args.apply or is_shadow_run(ctx, config)
                       or config["gates"]["market_reaction_gate"]["mode"] != "enforce")
            lock = signal_lock(sig) if ctx.admitted and not dry_run else nullcontext()
            with lock:
                if not dry_run:
                    ctx = build_signal_context(sig, sig.read_text(encoding="utf-8"), config, now)
                entry = _process_signal(ctx, kb_root, config, provider, logger, dry_run=dry_run, repush=args.repush)
            if entry is not None:
                results.append(entry)
        except (OSError, UnicodeError, ValueError) as exc:
            results.append({"file": sig.name, "error": type(exc).__name__})
    print(json.dumps({"adjudicated": results, "apply": args.apply}, ensure_ascii=False, indent=2))
    failures = any(entry.get("error") or "repushed" in entry and not entry["repushed"] for entry in results)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
