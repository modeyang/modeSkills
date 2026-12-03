#!/usr/bin/env python3
"""
INVESTRAG Signal Feishu pusher adapter.

Reads step5_signal.json from the run directory. If a new Signal was created
with rating B+ or A-, it sends a formatted message to the configured Feishu
chat and patches the Signal's 'pushed' field to 'true'.

Usage
-----
    python3 feishu_signal_pusher.py

Environment variables required (set by the harness):
    INVESTRAG_RUN_DIR   - path to the run exports directory
    INVESTRAG_KB_ROOT   - path to the INVESTRAG root (e.g. ~/INVESTRAG)
    INVESTRAG_FEISHU_TARGET - Feishu chat ID or alias (default: oc_2dacf1e9a6b5e7d0263847d25123e27a)

Exit codes
    0  success (pushed or skipped)
    1  error
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path


KB_ROOT = Path(os.environ.get("INVESTRAG_KB_ROOT", "")).resolve()
RUN_DIR = Path(os.environ.get("INVESTRAG_RUN_DIR", "")).resolve()
FEISHU_TARGET = os.environ.get("INVESTRAG_FEISHU_TARGET", "oc_2dacf1e9a6b5e7d0263847d25123e27a")
INVESTRAG_RUN_ID = os.environ.get("INVESTRAG_RUN_ID", "")

_SIGNAL_STEP_FILE = "step5_signal.json"

# --- 推送闸 v1.2（framework_20261203_推文三层处理，master两轮实测定稿）---
# price_status 三态：reacting/overreacted/digested 否决自动推送（防追高/无意义推送）；gray 短跟踪 T+1 裁决；
# unreacted/缺失（非推文类来源或未评估）保持原行为。
_PUSH_VETO_STATUS = {"reacting", "overreacted", "digested"}
_PUSH_DEFER_STATUS = {"gray"}


def extract_price_status(content: str) -> str | None:
    """读 signal frontmatter 的 price_status（顶层字段）；缺失返回 None 不阻断。

    容忍引号与行尾注释（YAML 合法写法）；未知值不放行——返回原值由调用方判。
    """
    m = re.search(r"^\s*price_status:\s*['\"]?([a-z_]+)['\"]?", content, re.MULTILINE)
    return m.group(1) if m else None


def utc_now(fmt="%Y-%m-%d %H:%M") -> str:
    return datetime.now(timezone.utc).strftime(fmt)


def load_signal_step() -> dict | None:
    """Load step5_signal.json if it exists."""
    f = RUN_DIR / _SIGNAL_STEP_FILE
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return None


def extract_signal_info(step_data: dict) -> dict | None:
    """Extract signal file path and rating from step5 output."""
    artifacts = step_data.get("artifacts", [])
    if not artifacts:
        return None

    # The artifact may be absolute or KB-relative
    signal_path_str = artifacts[0] if isinstance(artifacts[0], str) else str(artifacts[0])
    signal_path = Path(signal_path_str)
    if not signal_path.is_absolute():
        # Resolve relative to KB_ROOT
        signal_path = KB_ROOT / signal_path_str

    if not signal_path.exists():
        print(f"Signal file not found: {signal_path}")
        return None

    content = signal_path.read_text(encoding="utf-8")

    # Extract rating / signal_tier from frontmatter
    tier_match = re.search(r"^signal_tier:\s*(B\+|A[+-]?)$", content, re.MULTILINE)
    rating_match = re.search(r"^rating:\s*(B\+|A[+-]?)$", content, re.MULTILINE)

    tier = tier_match.group(1) if tier_match else rating_match.group(1) if rating_match else None

    # Extract title
    title_match = re.search(r"^title:\s*(.+)$", content, re.MULTILINE)
    title = title_match.group(1).strip('" ') if title_match else signal_path.stem

    return {
        "path": str(signal_path),
        "tier": tier,
        "title": title,
        "content": content,
    }


def feishu_push_markdown(text: str) -> dict:
    """Send markdown message via Feishu Bot API (lark-oapi style) using requests.

    Uses the bot credentials from the gateway's configured app_id/app_secret.
    This is the same API layer that the gateway's FeishuAdapter uses internally,
    but callable from non-gateway contexts (cron/subagent).

    Flow: get tenant_access_token → send message with Bearer auth
    """
    import requests

    app_id = os.environ.get("FEISHU_APP_ID", "").strip()
    app_secret = os.environ.get("FEISHU_APP_SECRET", "").strip()
    target = FEISHU_TARGET.replace("feishu:", "").strip()

    if not app_id or not app_secret:
        return {"error": "FEISHU_APP_ID or FEISHU_APP_SECRET not set in environment"}

    # Step 1: get tenant access token
    token_url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    token_resp = requests.post(
        token_url,
        json={"app_id": app_id, "app_secret": app_secret},
        headers={"Content-Type": "application/json"},
        timeout=10,
    )
    token_data = token_resp.json()
    if token_data.get("code") != 0:
        return {"error": f"token fetch failed: {token_data}"}

    tenant_token = token_data.get("tenant_access_token")
    if not tenant_token:
        return {"error": "no tenant_access_token in response"}

    # Step 2: send message using text type (post format requires stricter schema)
    msg_url = f"https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id"
    # Use text type for reliability; Feishu post content format is strict
    # and varies by API version — text avoids 230001 content validation errors
    payload = {
        "receive_id": target,
        "msg_type": "text",
        "content": json.dumps({"text": text}),
    }

    send_resp = requests.post(
        msg_url,
        json=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {tenant_token}",
        },
        timeout=10,
    )
    return send_resp.json()


def build_signal_message(signal_info: dict, timestamp: str) -> str:
    """Build Feishu markdown message from signal info."""
    tier = signal_info["tier"]
    title = signal_info["title"]
    signal_path = signal_info["path"]

    # Extract KB-relative path for display
    try:
        rel_path = Path(signal_path).relative_to(KB_ROOT)
    except ValueError:
        rel_path = Path(signal_path).name

    lines = [
        f"【INVESTRAG Signal | {tier}级】",
        f"📌 {title}",
        f"",
        f"🔗 文件：{rel_path}",
        f"",
        f"⏰ {timestamp}",
    ]
    return "\n".join(lines)


def patch_pushed_true(signal_path: Path) -> None:
    """Patch 'pushed: false' → 'pushed: true' in the signal file."""
    content = signal_path.read_text(encoding="utf-8")
    # Only patch if pushed: false exists and pushed: true does not
    if re.search(r"^pushed:\s*false$", content, re.MULTILINE):
        if not re.search(r"^pushed:\s*true$", content, re.MULTILINE):
            content = re.sub(r"^pushed:\s*false$", "pushed: true", content, flags=re.MULTILINE)
            signal_path.write_text(content, encoding="utf-8")
            print(f"patched: {signal_path.name} → pushed: true")
        else:
            print(f"already pushed: true — {signal_path.name}")
    else:
        print(f"pushed field not found or already true: {signal_path.name}")


def write_step_output(success: bool, pushed: bool, message: str = "") -> None:
    """Write step8_signal_push.json for the harness ledger."""
    out = RUN_DIR / "step6_signal_push.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": "success" if success else "failed",
        "mode": "external_command",
        "pushed": pushed,
        "summary": message or ("signal pushed to Feishu" if pushed else "skipped — not B+/A-"),
    }
    out.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")


def _persist_fail_closed_gray(signal_path: Path) -> None:
    """失败态落盘：frontmatter 追加 price_status: gray + price_status_source: fail_closed。

    已有 price_status 不覆盖（裁决器改写优先）；无 frontmatter 的文件不碰（抛异常走旁路）。
    """
    text = signal_path.read_text(encoding="utf-8")
    if re.search(r"^\s*price_status:", text, re.MULTILINE):
        return
    if not text.startswith("---") or text.count("---") < 2:
        raise ValueError("signal has no frontmatter; use sidecar")
    parts = text.split("---", 2)
    new_text = "---" + parts[1].rstrip("\n") + "\nprice_status: gray\nprice_status_source: fail_closed\n---" + parts[2]
    signal_path.write_text(new_text, encoding="utf-8")


def main() -> int:
    timestamp = utc_now()

    step_data = load_signal_step()
    if not step_data:
        print("step5_signal.json not found — skipping push")
        write_step_output(True, False, "step5 not found, skipped")
        return 0

    signal_info = extract_signal_info(step_data)
    if not signal_info:
        print("No signal artifact found in step5 output — skipping push")
        write_step_output(True, False, "no signal artifact, skipped")
        return 0

    tier = signal_info.get("tier")
    if tier not in ("B+", "A", "A-"):
        print(f"Signal tier={tier} — skipping push (threshold is B+)")
        write_step_output(True, False, f"tier={tier}, below threshold")
        return 0

    # 推送闸 v1.2：市场已反应/已消化的不自动推送（防 KB 诱导追高）；
    # gray 短跟踪 T+1 由跟踪流程补推；字段缺失保持原行为（向后兼容）。
    # 推文类来源缺 price_status 时先计算写入（T+0 三态，腾讯日K），再进闸。
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from price_status_writer import ensure_price_status  # noqa: PLC0415
        written = ensure_price_status(Path(signal_info["path"]))
        if written:
            signal_info["content"] = Path(signal_info["path"]).read_text(encoding="utf-8")
            print(f"price_status writer: {written}")
    except Exception as exc:
        # fail-closed（master 两轮复审）：writer 异常不得放行推送，且失败态必须落盘——
        # 仅内存标记会让 15:45 裁决器扫不到→永久静默丢弃（孤儿信号）。
        # 落盘 price_status: gray + price_status_source: fail_closed，裁决器次日接管。
        print(f"price_status writer failed: {type(exc).__name__}: {exc}")
        tweet_sourced = True  # 模块损坏时无法判定来源，保守按推文处理
        try:
            from price_status_writer import is_tweet_sourced  # noqa: PLC0415
            tweet_sourced = is_tweet_sourced(signal_info["content"])
        except Exception:
            print("fail-closed: writer module unavailable, conservatively tweet-sourced")
        if tweet_sourced:
            signal_info["content"] += "\nprice_status: gray\n"  # 内存进闸
            try:
                _persist_fail_closed_gray(Path(signal_info["path"]))
                print("fail-closed: gray persisted for T+1 adjudicator")
            except Exception as persist_exc:
                # 落盘也失败（磁盘/权限级故障）：旁路标记文件兜底，裁决器扫描它
                try:
                    Path(str(signal_info["path"]) + ".pending-gray").write_text(
                        f"fail_closed {utc_now()} {type(exc).__name__}\n", encoding="utf-8")
                    print("fail-closed: pending-gray sidecar written")
                except Exception as sidecar_exc:
                    print(f"fail-closed PERSIST FAILED: {persist_exc}; sidecar: {sidecar_exc}")
    price_status = extract_price_status(signal_info["content"])
    if price_status in _PUSH_VETO_STATUS:
        print(f"price_status={price_status} — push vetoed (market already reacted/digested)")
        write_step_output(True, False, f"push_gate_veto: price_status={price_status}")
        return 0
    if price_status in _PUSH_DEFER_STATUS:
        print(f"price_status={price_status} — push deferred to T+1 watch adjudication")
        write_step_output(True, False, f"push_gate_defer: price_status={price_status}")
        return 0

    # Build and send Feishu message
    message = build_signal_message(signal_info, timestamp)
    print(f"[feishu_signal_pusher] message:\n{message}\n")

    try:
        result = feishu_push_markdown(message)
        code = result.get("code", -1)
        if code == 0:
            print(f"Feishu push SUCCESS: {signal_info['title']}")
            pushed = True
        else:
            # 19001 = token invalid; other codes = transient errors
            if code == 19001:
                print(f"Feishu webhook token invalid (code 19001) — set pushed=false for manual retry")
                pushed = False
            else:
                print(f"Feishu push FAILED (code={code}): {result}")
                pushed = False
                write_step_output(False, False, f"Feishu error code={code}")
                return 1
    except Exception as exc:
        print(f"Feishu push ERROR: {exc}")
        pushed = False
        write_step_output(False, False, str(exc))
        return 1

    # Patch the signal file's pushed field
    signal_path = Path(signal_info["path"])
    patch_pushed_true(signal_path)
    write_step_output(True, pushed, f"signal pushed to Feishu: {signal_info['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
