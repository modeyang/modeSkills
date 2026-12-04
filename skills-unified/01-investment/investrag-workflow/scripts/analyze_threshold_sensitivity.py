#!/usr/bin/env python3
"""分析②：阈值敏感性离线复算（复用 push_gate.classify_snapshot）。

读回放 replay_decisions.jsonl 的 185 条可判定样本 targets_metrics（不重新取网），
对照当前阈值在历史 chg/vr/v20 分布上的分位位置，并做单维敏感性扫描
（20cm chg / 10cm chg / v20 / vr），每档重算信号级三态分布与相对当前档翻转条数。
判定逻辑复用 push_gate.classify_snapshot，与生产 v1 bundled 规则一致。

用法:
  python3 scripts/analyze_threshold_sensitivity.py \
    --decisions /path/to/replay_decisions.jsonl \
    --out-md docs/replay/THRESHOLD_SENSITIVITY_20261204.md
"""

from __future__ import annotations

import argparse
import copy
import importlib
import json
import sys
from pathlib import Path
from statistics import quantiles

sys.path.insert(0, str(Path(__file__).resolve().parent / "harness" / "adapters"))
pg = importlib.import_module("push_gate")
md = importlib.import_module("market_data")

STATE_RANK = {"unreacted": 0, "gray": 1, "reacting": 2}

SWEEPS = {
    "reacting_chg_gt_20cm": (["boards", "20cm", "reacting_chg_gt"], [10.0, 11.0, 12.0, 13.0, 14.0]),
    "reacting_chg_gt_10cm": (["boards", "10cm", "reacting_chg_gt"], [5.0, 6.0, 7.0, 8.0]),
    "reacting_v20_gt": (["common_thresholds", "reacting_v20_gt"], [1.5, 2.0, 2.5, 3.0]),
    "gray_vr_gt": (["common_thresholds", "gray_vr_gt"], [1.5, 2.0, 2.5]),
}


def snapshot_fields() -> list[str]:
    return [f.name for f in md.MarketSnapshot.__dataclass_fields__.values()]


def load_determinate(decisions: list[dict]) -> list[dict]:
    return [e for e in decisions if e.get("determinate")]


def target_snapshots(entry: dict) -> list[dict]:
    """targets_metrics -> (MarketSnapshot, board_limit) 行；data_source 为空的行剔除。"""
    fields = set(snapshot_fields())
    rows = []
    for m in entry.get("targets_metrics", []):
        if m.get("data_source") is None:
            continue
        snap = md.MarketSnapshot(**{k: m[k] for k in fields})
        rows.append({"snapshot": snap, "board_limit": m["board_limit"], "code": m["code"]})
    return rows


def signal_state(rows: list[dict], reaction_cfg: dict) -> str:
    verdicts = [pg.classify_snapshot(r["snapshot"], r["board_limit"], reaction_cfg)[0] for r in rows]
    return max(verdicts, key=lambda v: STATE_RANK[v])


def signal_board(rows: list[dict]) -> str:
    boards = {r["board_limit"] for r in rows}
    return "mixed" if len(boards) > 1 else f"{next(iter(boards))}cm"


def three_state(states: list[str]) -> dict[str, int]:
    out = dict.fromkeys(STATE_RANK, 0)
    for s in states:
        out[s] += 1
    return out


def dist_stats(values: list[float], marks: list[float]) -> dict[str, float]:
    """分位对照：给每个阈值标记返回其落在样本分布的分位（percentage of values <= mark）。"""
    if not values:
        return {}
    qs = quantiles(values, n=20)
    out = {"p50": qs[9], "p75": qs[14], "p90": qs[17], "p95": qs[18]}
    for mark in marks:
        out[f"pct_le_{mark:g}"] = 100.0 * sum(1 for v in values if v <= mark) / len(values)
    return out


def sweep(entries: list[tuple[str, list[dict]]], reaction_cfg: dict,
          path: list[str], values: list[float]) -> list[dict]:
    base_state = {sid: signal_state(rows, reaction_cfg) for sid, rows in entries}
    base_counts = three_state(list(base_state.values()))
    table = []
    for value in values:
        cfg = copy.deepcopy(reaction_cfg)
        node = cfg
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
        states = {sid: signal_state(rows, cfg) for sid, rows in entries}
        counts = three_state(list(states.values()))
        flips = sum(1 for sid in base_state if states[sid] != base_state[sid])
        table.append({"value": value, "counts": counts,
                      "pct": {k: v / len(entries) for k, v in counts.items()},
                      "flips_vs_base": flips})
    table.append({"value": "current", "counts": base_counts,
                  "pct": {k: v / len(entries) for k, v in base_counts.items()},
                  "flips_vs_base": 0})
    return table


def fmt_table(name: str, table: list[dict]) -> list[str]:
    order = ["reacting", "gray", "unreacted"]
    lines = [f"### {name}", "",
             "| 阈值 | reacting | gray | unreacted | 相对当前档翻转条数 |",
             "|---|---:|---:|---:|---:|"]
    rows = [t for t in table if t["value"] == "current"] + [t for t in table if t["value"] != "current"]
    for t in rows:
        label = f"**{t['value']}（当前）**" if t["value"] == "current" else f"{t['value']:g}"
        cells = " | ".join(f"{t['counts'][s]}（{t['pct'][s]:.1%}）" for s in order)
        lines.append(f"| {label} | {cells} | {t['flips_vs_base']} |")
    return lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--decisions", type=Path, required=True)
    ap.add_argument("--out-md", type=Path, default=Path("docs/replay/THRESHOLD_SENSITIVITY_20261204.md"))
    ap.add_argument("--out-json", type=Path, default=None)
    args = ap.parse_args()

    entries = []
    with args.decisions.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid jsonl line: {exc}") from exc

    config = pg.default_config()  # v1 bundled 规则，与回放一致
    reaction_cfg = config["gates"]["market_reaction_gate"]

    det = load_determinate(entries)
    rows_by_signal = [(e["signal_id"], target_snapshots(e)) for e in det if target_snapshots(e)]
    n = len(rows_by_signal)
    all_rows = [r for _, rows in rows_by_signal for r in rows]

    # 分位对照
    chg_10 = [r["snapshot"].chg_pct for r in all_rows if r["board_limit"] == 10]
    chg_20 = [r["snapshot"].chg_pct for r in all_rows if r["board_limit"] == 20]
    vrs = [r["snapshot"].vol_ratio for r in all_rows if r["snapshot"].vol_metric_kind != "intraday_5d_vr"]
    v20s = [r["snapshot"].v20 for r in all_rows if r["snapshot"].v20 is not None]

    t = reaction_cfg["common_thresholds"]
    qchg10 = dist_stats(chg_10, [reaction_cfg["boards"]["10cm"]["reacting_chg_gt"]])
    qchg20 = dist_stats(chg_20, [reaction_cfg["boards"]["20cm"]["reacting_chg_gt"]])
    qvr = dist_stats(vrs, [t["gray_vr_gt"]])
    qv20 = dist_stats(v20s, [t["reacting_v20_gt"], t["reacting_v20_chg_gt"]])

    tables = {name: sweep(rows_by_signal, reaction_cfg, path, values)
              for name, (path, values) in SWEEPS.items()}

    # 结论要点
    concl = []
    base = tables["reacting_chg_gt_20cm"][-1]["counts"]
    concl.append(f"- 当前 20cm reacting 阈值 12% 在 20cm 标的 chg 分布上位于 P{qchg20.get('pct_le_12', 0):.0f}（即 {100-qchg20.get('pct_le_12', 0):.0f}% 标的涨幅高于阈值）；10cm 阈值 7% 位于 P{qchg10.get('pct_le_7', 0):.0f}。")
    concl.append(f"- vr 阈值 2.0 位于标的 vr 分布 P{qvr.get('pct_le_2', 0):.0f}；v20 阈值 2.0 位于 P{qv20.get('pct_le_2', 0):.0f}。")
    concl.append(f"- 20cm chg 10→14：reacting 条数 {tables['reacting_chg_gt_20cm'][0]['counts']['reacting']}→{tables['reacting_chg_gt_20cm'][-2]['counts']['reacting']}（当前档 {base['reacting']}），最大翻转 {max(x['flips_vs_base'] for x in tables['reacting_chg_gt_20cm'])} 条。")
    concl.append(f"- 10cm chg 5→8：reacting 条数 {tables['reacting_chg_gt_10cm'][0]['counts']['reacting']}→{tables['reacting_chg_gt_10cm'][-2]['counts']['reacting']}（当前 {base['reacting']}），最大翻转 {max(x['flips_vs_base'] for x in tables['reacting_chg_gt_10cm'])} 条。")
    concl.append(f"- v20 1.5→3.0：最大翻转 {max(x['flips_vs_base'] for x in tables['reacting_v20_gt'])} 条；vr 1.5→2.5：最大翻转 {max(x['flips_vs_base'] for x in tables['gray_vr_gt'])} 条。")

    lines = [
        "# 分析②：阈值敏感性（离线复算，185 条可判定样本）",
        "",
        "> 判定逻辑：`push_gate.classify_snapshot`（v1 bundled 规则），全部离线复算自回放 JSON 的 targets_metrics，零网络。",
        f"> 样本：{n} 条可判定 Signal，{len(all_rows)} 条标的级 metric。信号级三态 = 最强态（reacting>gray>unreacted）。",
        "",
        "## 1. 当前阈值在历史分布上的分位位置",
        "",
        f"- 10cm 标的 chg（n={len(chg_10)}）：P50={qchg10['p50']:.2f}% P75={qchg10['p75']:.2f}% P90={qchg10['p90']:.2f}% P95={qchg10['p95']:.2f}%；当前阈值 7% 位于 P{qchg10['pct_le_7']:.1f}",
        f"- 20cm 标的 chg（n={len(chg_20)}）：P50={qchg20['p50']:.2f}% P75={qchg20['p75']:.2f}% P90={qchg20['p90']:.2f}% P95={qchg20['p95']:.2f}%；当前阈值 12% 位于 P{qchg20['pct_le_12']:.1f}",
        f"- vr（n={len(vrs)}）：P50={qvr['p50']:.2f} P75={qvr['p75']:.2f} P90={qvr['p90']:.2f} P95={qvr['p95']:.2f}；当前 vr 阈值 2.0 位于 P{qvr['pct_le_2']:.1f}",
        f"- v20（n={len(v20s)}）：P50={qv20['p50']:.2f} P75={qv20['p75']:.2f} P90={qv20['p90']:.2f} P95={qv20['p95']:.2f}；当前 v20 阈值 2.0 位于 P{qv20['pct_le_2']:.1f}",
        "",
        "## 2. 敏感性矩阵（单维扫描，其余阈值固定为当前值）",
        "",
    ]
    for name, table in tables.items():
        lines += fmt_table(name, table) + [""]
    lines += ["## 3. 结论", ""] + concl + [""]
    args.out_md.parent.mkdir(parents=True, exist_ok=True)
    args.out_md.write_text("\n".join(lines), encoding="utf-8")
    if args.out_json:
        args.out_json.write_text(json.dumps(
            {"quantiles": {"chg_10cm": qchg10, "chg_20cm": qchg20, "vr": qvr, "v20": qv20},
             "tables": tables}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print("\n".join(concl))
    print(f"report -> {args.out_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
