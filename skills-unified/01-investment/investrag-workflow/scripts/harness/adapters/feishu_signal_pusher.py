#!/usr/bin/env python3
"""读取 step5_signal.json，对 B+ 及以上 Signal 执行门禁和飞书推送。

`--dry-run` 是强制影子开关：只影响本次执行，不读取也不改写配置文件；配置损坏时仍按
fail-closed 报错（rc=1），但只写审计，不落 frontmatter、sidecar 和 step6。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from market_data import MarketDataProvider
from push_gate import (
    DecisionLogger,
    GateDecision,
    PipelineResult,
    SignalContext,
    build_signal_context,
    default_config,
    evaluate_push_gates,
    is_shadow_run,
    load_gate_config,
    pending_path,
    persist_status,
    rollout_bucket,
    signal_lock,
    update_frontmatter,
)

DEFAULT_FEISHU_TARGET = "oc_2dacf1e9a6b5e7d0263847d25123e27a"


def utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M")


def feishu_target() -> str:
    return os.environ.get("INVESTRAG_FEISHU_TARGET", DEFAULT_FEISHU_TARGET).removeprefix("feishu:").strip()


def feishu_push_markdown(text: str) -> dict:
    """沿用飞书机器人 API 的文本消息格式。"""
    import requests

    app_id = os.environ.get("FEISHU_APP_ID", "").strip()
    app_secret = os.environ.get("FEISHU_APP_SECRET", "").strip()
    token_url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    token_data = requests.post(token_url, json={"app_id": app_id, "app_secret": app_secret}, timeout=10).json()
    tenant_token = token_data.get("tenant_access_token")
    if token_data.get("code") != 0 or not tenant_token:
        return {"code": token_data.get("code") or -1, "error": "tenant token unavailable"}
    msg_url = "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id"
    payload = {"receive_id": feishu_target(), "msg_type": "text", "content": json.dumps({"text": text})}
    return requests.post(msg_url, json=payload, headers={"Authorization": f"Bearer {tenant_token}"}, timeout=10).json()


def push_via_available_channel(text: str) -> dict:
    """有环境凭证用 API，否则复用 #191 已验证的本机 lark-cli 通道。"""
    if all(os.environ.get(key, "").strip() for key in ("FEISHU_APP_ID", "FEISHU_APP_SECRET")):
        try:
            return {**feishu_push_markdown(text), "channel": "api"}
        except Exception as exc:
            return {"code": -1, "channel": "api", "error": type(exc).__name__}
    try:
        proc = subprocess.run(
            ["lark-cli", "im", "+messages-send", "--chat-id", feishu_target(),
             "--content", json.dumps({"text": text}, ensure_ascii=False)],
            capture_output=True, text=True, timeout=30, check=False,
        )
        out = json.loads(proc.stdout) if proc.returncode == 0 else {}
        ok = isinstance(out, dict) and out.get("ok") is True
        return {"code": 0 if ok else -1, "channel": "lark-cli",
                "error": None if ok else (proc.stderr or proc.stdout)[:200]}
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"code": -1, "channel": "lark-cli", "error": type(exc).__name__}


def build_signal_message(ctx: SignalContext, kb_root: Path, timestamp: str) -> str:
    try:
        relative_path = ctx.signal_path.relative_to(kb_root)
    except ValueError:
        relative_path = ctx.signal_path.name
    return "\n".join([f"【INVESTRAG Signal | {ctx.tier}级】", f"📌 {ctx.title}", "",
                      f"🔗 文件：{relative_path}", "", f"⏰ {timestamp}"])


def send_signal(ctx: SignalContext, kb_root: Path, *, repush: bool = False) -> tuple[bool, str]:
    stamp = utc_now() + ("（gray T+1 裁决补推）" if repush else "")
    response = push_via_available_channel(build_signal_message(ctx, kb_root, stamp))
    channel, code = response.get("channel", "unknown"), response.get("code", -1)
    if code != 0:
        return False, f"send_failed:{channel}:{code}"
    # 仅在飞书确认后完成持久化。失败时记录已发送，区分通道失败。
    try:
        update_frontmatter(ctx.signal_path, {"pushed": "true", "price_status_repush_pending": None})
    except (OSError, ValueError) as exc:
        print(f"Feishu accepted the message but pushed flag could not be saved: {exc}", file=sys.stderr)
        return True, f"pushed_flag_write_failed:{channel}"
    return True, f"sent:{channel}"


def _signal_path(run_dir: Path, kb_root: Path) -> Path | None:
    try:
        step = json.loads((run_dir / "step5_signal.json").read_text(encoding="utf-8"))
        artifact = step["artifacts"][0]
        path = (kb_root / artifact).resolve()
        return path if path.is_file() else None
    except (OSError, ValueError, TypeError, IndexError, KeyError):
        return None


def _output(run_dir: Path, rc: int, pushed: bool, summary: str, *, dry_run: bool = False,
            verdict: str = "unknown", reason: str = "", decision_id: str | None = None,
            skipped: bool = False, push_result: str = "not_attempted") -> int:
    payload = {"status": "failed" if rc else "success", "mode": "external_command",
               "pushed": pushed, "summary": summary, "verdict": verdict,
               "reason": reason or summary, "decision_id": decision_id, "dry_run": dry_run,
               "skipped": skipped, "push_result": push_result}
    out = json.dumps(payload, ensure_ascii=False)
    if not dry_run:
        # dry-run 不落盘 step6_signal_push.json：harness 对该文件无独立消费者（external 模式由 stdout 覆写），且干跑不应留下本步骤产物。
        (run_dir / "step6_signal_push.json").write_text(out + "\n", encoding="utf-8")
    print(out)
    return rc


def _config_error_result(ctx: SignalContext, config: dict, *, dry_run: bool = False) -> PipelineResult:
    name = "config_invalid_fail_closed" if ctx.admitted else "tier_gate"
    verdict = "defer" if ctx.admitted else "veto"
    effective = "allow" if dry_run else verdict
    return PipelineResult(effective, verdict, [name], [GateDecision(name, "enforce", verdict, effective, name)],
                          [], rollout_bucket(ctx, config), dry_run=dry_run, fail_closed_triggered=True)


def main(argv: list[str] | None = None) -> int:
    args = list(argv or [])
    unknown = [arg for arg in args if arg != "--dry-run"]
    if unknown:
        print(f"unsupported arguments: {' '.join(unknown)}", file=sys.stderr)
        return 2
    force_dry_run = "--dry-run" in args
    run_dir = Path(os.environ["INVESTRAG_RUN_DIR"]).expanduser().resolve()
    kb_root = Path(os.environ["INVESTRAG_KB_ROOT"]).expanduser().resolve()
    sig = _signal_path(run_dir, kb_root)
    if sig is None:
        return _output(run_dir, 0, False, "no signal artifact, skipped")
    config_error = False
    try:
        config = load_gate_config()
    except (OSError, ValueError, OverflowError, RecursionError) as exc:
        print(f"push gate config invalid: {exc}", file=sys.stderr)
        config = default_config()
        config["config_version"] = "invalid"
        config_error = True
    ctx = build_signal_context(sig, sig.read_text(encoding="utf-8"), config)
    lock = (signal_lock(sig) if ctx.admitted and not force_dry_run and not is_shadow_run(ctx, config)
            else nullcontext())
    try:
        with lock:
            return _run_signal(sig, run_dir, kb_root, config, config_error, force_dry_run)
    except (OSError, ValueError) as exc:
        print(f"signal push failed: {exc}", file=sys.stderr)
        return _output(run_dir, 1, False, "signal_state_unavailable",
                       dry_run=force_dry_run or is_shadow_run(ctx, config))


def _run_signal(sig: Path, run_dir: Path, kb_root: Path, config: dict, config_error: bool,
                force_dry_run: bool) -> int:
    ctx = build_signal_context(sig, sig.read_text(encoding="utf-8"), config)
    logger = DecisionLogger(config, kb_root)
    rc, pushed, push_result = 0, False, "not_attempted"
    verdict, reason, skipped = "unknown", "", False
    if config_error:
        result = _config_error_result(ctx, config, dry_run=force_dry_run)
        summary, rc = "config_invalid_fail_closed", 1
        verdict, reason, skipped = result.shadow_verdict, "config_invalid_fail_closed", True
        if (not force_dry_run and ctx.admitted and not ctx.pushed
                and ctx.source_kind == "tweet" and ctx.existing_price_status is None):
            try:
                persist_status(ctx, "gray", fail_closed=True)
            except OSError as exc:
                print(f"gray persistence failed: {exc}", file=sys.stderr)
    else:
        # 强制干跑只在配置已通过校验后换成影子配置；配置损坏仍走上一分支的 fail-closed，绝不会被覆盖。
        eval_config = ({**config, "global": {**config["global"], "dry_run": True}}
                       if force_dry_run else config)
        provider = MarketDataProvider(config["market_data"])
        if ctx.admitted and not ctx.pushed and pending_path(sig).exists() and ctx.existing_price_status is None:
            ctx = replace(ctx, existing_price_status="gray")
        result = evaluate_push_gates(ctx, eval_config, provider)
        if not ctx.admitted:
            summary = f"tier={ctx.tier}, below threshold"
            verdict, reason, skipped = "veto", "tier_gate", True
        elif result.dry_run:
            summary = f"push_gate_dry_run: {result.shadow_verdict}"
            verdict, reason, skipped = result.final_verdict, f"dry_run:{result.shadow_verdict}", True
        elif ctx.pushed:
            summary = "already pushed"
            verdict, reason, skipped = "allow", "already_pushed", True
        else:
            verdict = result.final_verdict
            try:
                if result.status_to_persist:
                    persist_status(ctx, result.status_to_persist, result.fail_closed_triggered)
            except (OSError, ValueError) as exc:
                print(f"gate status persistence failed: {exc}", file=sys.stderr)
                reason = "price_status_persistence_failed"
                verdict, rc = "veto" if verdict == "veto" else "defer", 1
                decision = GateDecision(reason, "enforce", verdict, verdict, reason)
                result = replace(result, final_verdict=verdict, decisions=[*result.decisions, decision],
                                 triggering_gates=[reason], fail_closed_triggered=True)
            if verdict in ("veto", "defer"):
                summary = f"push_gate_{verdict}: " + ", ".join(d.reason for d in result.decisions)
                reason = ", ".join(d.reason for d in result.decisions)
            else:
                pushed, push_result = send_signal(ctx, kb_root)
                rc = 0 if pushed or push_result.endswith(":19001") else 1
                summary = f"signal pushed to Feishu: {ctx.title}" if not rc and pushed else push_result
                reason = push_result
    if not logger.append(ctx, result, pushed=pushed, push_result=push_result):
        summary += " (decision_log_write_failed)"
        reason = f"{reason} (decision_log_write_failed)" if reason else "decision_log_write_failed"
    return _output(run_dir, rc, pushed, summary, dry_run=result.dry_run, verdict=verdict,
                   reason=reason, skipped=skipped, push_result=push_result)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
