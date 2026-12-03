#!/usr/bin/env python3
"""隔离副本真实腾讯日 K 复核（只读行情，禁用一切外发）。

用法：
  python3 scripts/real_kline_recheck.py [--code 600519] [--suffix SH] [--date YYYY-MM-DD]

在临时目录构造一条合成 Signal，走真实 MarketDataProvider（腾讯日 K），
输出标的、交易日、涨跌幅、1 日量比 v/pv、20 日均量比 v20 与 v1 判定。
不写任何生产目录、不调用飞书/lark-cli。网络不可达时如实报告并退出 1。
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "harness" / "adapters"))
md = importlib.import_module("market_data")
pg = importlib.import_module("push_gate")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--code", default="600519")
    ap.add_argument("--suffix", default="SH")
    ap.add_argument("--date", default=None, help="信号日，默认取最近已收盘交易日")
    args = ap.parse_args()

    # 隔离运行态：临时目录，绝不指向生产 ~/.hermes 或 ~/INVESTRAG。
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["INVESTRAG_RUN_DIR"] = tmp
        os.environ.pop("INVESTRAG_RUNTIME_ROOT", None)
        os.environ.pop("INVESTRAG_PUSH_GATE_CONFIG", None)
        config = pg.default_config()
        provider = md.MarketDataProvider(config["market_data"])
        now = md.market_time(datetime.now())
        signal_date = args.date or now.date().isoformat()
        bars = provider.get_kline(args.code, args.suffix, signal_date, now)
        closed = [r for r in md.closed_bars(bars or [], now) if r[0] <= signal_date]
        if len(closed) < 2:
            print(json.dumps({"status": "unavailable", "code": args.code,
                              "reason": "no closed bars (network down or holiday)"}, ensure_ascii=False))
            return 1
        snap = md.closed_snapshot(args.code, args.suffix, closed, len(closed) - 1)
        board = 20 if args.code.startswith(("30", "68", "43", "83", "87", "88", "92")) else 10
        cfg = config["gates"]["market_reaction_gate"]
        status, rule = pg.classify_snapshot(snap, board, cfg)
        report = {
            "status": "ok", "code": args.code, "suffix": args.suffix,
            "bar_date": snap.bar_date, "signal_date": signal_date,
            "chg_pct": round(snap.chg_pct, 4), "vol_ratio_v_pv": round(snap.vol_ratio, 4),
            "v20": round(snap.v20, 4) if snap.v20 is not None else None,
            "vol_metric_kind": snap.vol_metric_kind, "board_limit": board,
            "sealed": snap.sealed, "data_source": snap.data_source,
            "verdict": status, "rule": rule, "external_send": "disabled",
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
