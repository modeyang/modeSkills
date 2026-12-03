#!/usr/bin/env python3
"""gray 态 T+1 裁决器（framework_20261203 v1.2，master 阻塞项1的方案A）。

扫描 KB signals 中 price_status: gray 的文件，取裁决日量价（腾讯日K）：
  次日量比<1 且涨幅<3% → price_status: unreacted（补推送由调用方重跑 pusher 或
  本脚本 --repush 直接调 feishu_push_markdown）
  否则 → price_status: reacting（否决集，不再推送）
超过 T+1 仍未裁决（如停牌无新K线）→ 保持 gray，最多再等 1 天；T+2 强制转 reacting
（诚实保守：宁可漏推不可诱导追高）。

用法：
  python3 gray_adjudicator.py --kb-root ~/INVESTRAG            # 干跑
  python3 gray_adjudicator.py --kb-root ~/INVESTRAG --apply    # 改字段
  python3 gray_adjudicator.py --kb-root ~/INVESTRAG --apply --repush  # 改字段+补推

调度：finagent 快速班（10分钟）之后由 launchd 日班调用一次（见 PR 说明）；
在调度接线前，本脚本可手动/cron 调用，PR body 已如实说明。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

_PRICE_RE = re.compile(r"^(\s*price_status:\s*['\"]?)([a-z_]+)(['\"]?)", re.MULTILINE)
_DATE_RE = re.compile(r"^date:\s*['\"]?(\d{4}-\d{2}-\d{2})", re.MULTILINE)
_TARGET_RE = re.compile(r"\{code:\s*(\d{6})\.(SH|SZ|BJ),", re.IGNORECASE)


def tencent_code(code: str, suffix: str) -> str:
    return {"SH": "sh", "SZ": "sz", "BJ": "bj"}[suffix.upper()] + code


def fetch_kline(tcode: str, n: int = 30) -> list | None:
    url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={tcode},day,,,{n},qfq"
    try:
        d = json.loads(urllib.request.urlopen(url, timeout=12).read())
        return d["data"][tcode].get("qfqday") or d["data"][tcode].get("day")
    except Exception:
        return None


def adjudicate(signal_date: str, kline: list, today: date) -> str:
    """返回 unreacted / reacting / gray（数据不足继续等，T+2 强制 reacting）。

    K线字段非数字时视为数据不足（不崩溃，按缺数据处理）。
    """
    idx = next((i for i, r in enumerate(kline) if r[0] > signal_date), None)
    if idx is None or idx == 0:
        age = (today - date.fromisoformat(signal_date)).days
        return "reacting" if age >= 2 else "gray"
    try:
        c, pc = float(kline[idx][2]), float(kline[idx - 1][2])
        v, pv = float(kline[idx][5]), float(kline[idx - 1][5])
    except (ValueError, TypeError, IndexError):
        age = (today - date.fromisoformat(signal_date)).days
        return "reacting" if age >= 2 else "gray"
    chg = (c / pc - 1) * 100 if pc else 0.0
    vr = v / pv if pv else 0.0
    return "unreacted" if (vr < 1 and chg < 3) else "reacting"


def _push_via_available_channel(msg: str) -> dict:
    """补推通道：环境变量有凭证走 pusher API；否则降级 lark-cli（keychain 凭证，本机已登录）。

    2026-12-03 接线实测：launchd 环境无 FEISHU_APP_ID/SECRET（lark-cli 凭证在 keychain，
    非明文），直调 API 会失败；lark-cli 是 INVESTRAG 推送规则文档的同源通道。
    """
    import subprocess

    if os.environ.get("FEISHU_APP_ID") and os.environ.get("FEISHU_APP_SECRET"):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import feishu_signal_pusher as pusher  # noqa: PLC0415
        r = pusher.feishu_push_markdown(msg)
        return {**r, "channel": "api"}
    target = os.environ.get("INVESTRAG_FEISHU_TARGET", "oc_2dacf1e9a6b5e7d0263847d25123e27a")
    try:
        proc = subprocess.run(
            ["lark-cli", "im", "+messages-send", "--chat-id", target,
             "--content", json.dumps({"text": msg}, ensure_ascii=False)],
            capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            return {"code": -1, "error": (proc.stderr or proc.stdout)[:200], "channel": "lark-cli"}
        out = json.loads(proc.stdout) if proc.stdout.strip().startswith("{") else {}
        return {"code": 0 if out.get("ok") else -1, "channel": "lark-cli",
                "error": None if out.get("ok") else proc.stdout[:200]}
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"code": -1, "error": f"{type(exc).__name__}: {exc}", "channel": "lark-cli"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kb-root", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--repush", action="store_true", help="转 unreacted 后直接补推飞书")
    args = ap.parse_args()
    kb = Path(args.kb_root).expanduser()
    today = datetime.now().date()
    results = []
    # 旁路标记回收：pusher 落盘也失败时写的 .pending-gray → 补写 frontmatter gray 后接管
    for sidecar in sorted((kb / "03_memory" / "signals").glob("*.md.pending-gray")):
        sig_path = Path(str(sidecar)[: -len(".pending-gray")])
        try:
            text = sig_path.read_text(encoding="utf-8")
            if not re.search(r"^\s*price_status:", text, re.MULTILINE) and text.startswith("---"):
                parts = text.split("---", 2)
                sig_path.write_text("---" + parts[1].rstrip("\n") +
                                    "\nprice_status: gray\nprice_status_source: fail_closed\n---" + parts[2],
                                    encoding="utf-8")
            sidecar.unlink()
            results.append({"file": sig_path.name, "recovered_from": "pending-gray"})
        except OSError as exc:
            results.append({"file": sig_path.name, "sidecar_error": str(exc)[:120]})
    for sig in sorted((kb / "03_memory" / "signals").glob("*.md")):
        text = sig.read_text(encoding="utf-8")
        m = _PRICE_RE.search(text)
        if not m or m.group(2) != "gray":
            continue
        dm = _DATE_RE.search(text)
        targets = _TARGET_RE.findall(text)
        if not dm or not targets:
            results.append({"file": sig.name, "verdict": "gray", "reason": "缺date或targets，保持"})
            continue
        # 多标的：任一 reacting 即整体 reacting（保守）
        verdicts = []
        for code, suffix in targets:
            ks = fetch_kline(tencent_code(code, suffix))
            if not ks:
                verdicts.append("gray")
                continue
            verdicts.append(adjudicate(dm.group(1), ks, today))
        verdict = ("reacting" if "reacting" in verdicts
                   else "gray" if "gray" in verdicts else "unreacted")
        entry = {"file": sig.name, "verdict": verdict, "targets": verdicts}
        if args.apply and verdict != "gray":
            new_text = _PRICE_RE.sub(lambda mm: mm.group(1) + verdict + mm.group(3), text, count=1)
            sig.write_text(new_text, encoding="utf-8")
            entry["applied"] = True
            if verdict == "unreacted" and args.repush:
                sys.path.insert(0, str(Path(__file__).resolve().parent))
                import feishu_signal_pusher as pusher  # noqa: PLC0415
                title_m = re.search(r"^title:\s*(.+)$", new_text, re.MULTILINE)
                tier_m = re.search(r"^rating:\s*(B\+|A[+-]?)$", new_text, re.MULTILINE)
                msg = pusher.build_signal_message(
                    {"path": str(sig), "tier": tier_m.group(1) if tier_m else "B+",
                     "title": title_m.group(1).strip() if title_m else sig.stem,
                     "content": new_text},
                    pusher.utc_now() + "（gray T+1 裁决补推）")
                r = _push_via_available_channel(msg)
                entry["repushed"] = r.get("code") == 0
                entry["push_channel"] = r.get("channel")
                if entry["repushed"]:
                    pusher.patch_pushed_true(sig)
                else:
                    entry["push_error"] = str(r.get("error"))[:200]
        results.append(entry)
    print(json.dumps({"adjudicated": results, "apply": args.apply}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())