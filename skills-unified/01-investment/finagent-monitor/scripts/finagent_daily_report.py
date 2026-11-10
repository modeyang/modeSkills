#!/usr/bin/env python3
"""
FinAgent 每日投资日报
每天 07:00 自动生成最近 24 小时高质量信号，映射持仓题材，推送到 #investrag

持仓从 $HOME/.finagent/portfolio.json（或 FINAGENT_PORTFOLIO_PATH）读取；
未提供私有持仓文件时只按题材归类。
题材：
  光通信/CPO、半导体材料、铜箔、存储模组、石英/光学晶体
"""

import argparse
import json
import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

DB = Path(os.getenv("FINAGENT_DB_PATH", str(Path.home() / ".finagent" / "finagent_monitor_v3.db"))).expanduser()
POOL_FILE = Path(
    os.getenv(
        "FINAGENT_TIERED_POOL_FILE",
        str(Path.home() / ".finagent" / "exports" / "tiered_pool.txt"),
    )
).expanduser()
PORTFOLIO_PATH = Path(
    os.getenv("FINAGENT_PORTFOLIO_PATH", str(Path.home() / ".finagent" / "portfolio.json"))
).expanduser()


def _load_portfolio_tickers() -> list[str]:
    try:
        portfolio = json.loads(PORTFOLIO_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    tickers: set[str] = set()
    for position in portfolio.get("positions") or []:
        if not isinstance(position, dict):
            continue
        for key in ("name", "ticker"):
            value = str(position.get(key) or "").strip()
            if value:
                tickers.add(value)
        for alias in position.get("aliases") or []:
            value = str(alias or "").strip()
            if value:
                tickers.add(value)
    return sorted(tickers)


PORTFOLIO_TICKERS = _load_portfolio_tickers()
PORTFOLIO_TICKERS_LOWER = [ticker.lower() for ticker in PORTFOLIO_TICKERS]

SECTOR_TAGS = {
    "光通信/CPO": ["光通信", "cpo", "光模块", "光器件", "光纤", "光缆", "optical", " transceiver"],
    "半导体材料": ["半导体", "芯片", "材料", "硅片", "晶圆", "封装", " substrate", " laminate"],
    "铜箔": ["铜箔", "锂电铜箔", "覆铜板", "ccs", "copper foil"],
    "存储模组": ["存储", "模组", "dram", "nand", "ssd", "storage"],
    "石英/光学晶体": ["石英", "晶体", "光学", "quartz", "crystal", "fenghuang"],
}

RELEVANCE_SCORE_MIN = 0.3


def get_signals_from_pool(limit: int = 300) -> list[dict]:
    """从快讯池文件读取归档信号（来自 tiered-push 三层分发）"""
    if not POOL_FILE.exists():
        return []
    signals = []
    seen_ids = set()
    try:
        with open(POOL_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                parts = line.split("|")
                if len(parts) < 6:
                    continue
                sid, score, sentiment, author_name, text, url = parts[0], parts[1], parts[2], parts[3], parts[4], parts[5]
                if sid in seen_ids:
                    continue
                seen_ids.add(sid)
                signals.append({
                    "id": int(sid),
                    "score": float(score),
                    "sentiment": sentiment,
                    "author_name": author_name,
                    "text": text[:300],
                    "source_url": url,
                    "source_post_id": url.split("/")[-1] if url else "",
                    "author_username": "",
                    "categories_json": "[]",
                    "signal_type": "pool",
                    "from_pool": True,
                })
                if len(signals) >= limit:
                    break
    except OSError:
        return []
    return signals


def get_signals_24h(threshold: float = 60.0, limit: int = 200) -> list[dict]:
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT
            fs.id,
            fs.score,
            fs.signal_type,
            fs.sentiment,
            fs.categories_json,
            fs.evidence_json,
            re.author_name,
            re.author_username,
            re.source_post_id,
            substr(np.canonical_text, 1, 300) AS text,
            fs.generated_at
        FROM fact_signals fs
        JOIN raw_events re ON fs.raw_event_id = re.id
        LEFT JOIN normalized_posts np ON np.raw_event_id = re.id
        WHERE fs.generated_at > datetime('now', '-24 hours')
          AND fs.score >= ?
        ORDER BY fs.score DESC
        LIMIT ?
    """, (threshold, limit))
    rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_signal_relevance(text: str, categories: list[str]) -> float:
    """计算信号与持仓题材的相关度"""
    text_lower = text.lower()
    score = 0.0
    for keywords in SECTOR_TAGS.values():
        for kw in keywords:
            if kw.lower() in text_lower:
                score += 0.25
    for ticker in PORTFOLIO_TICKERS_LOWER:
        if ticker in text_lower:
            score += 0.3
    if any(c in categories for c in ("sectors", "earnings", "us_equity", "a_share")):
        score += 0.1
    return min(1.0, score)


def classify_sector(text: str) -> list[str]:
    """识别信号所属题材"""
    text_lower = text.lower()
    hits = []
    for sector, keywords in SECTOR_TAGS.items():
        if any(kw.lower() in text_lower for kw in keywords):
            hits.append(sector)
    return hits


def build_report(signals: list[dict], pool_signals: list[dict] | None = None) -> str:
    if not signals and not pool_signals:
        return "## 📊 投资日报\n\n过去24小时暂无高质量信号入库，请检查数据管道。"

    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    # 三层信号合并（主推+快讯层+全量池）
    all_signals = (signals or []) + (pool_signals or [])
    total = len(all_signals)
    main_count = len(signals or [])
    pool_count = len(pool_signals or [])

    # 按题材聚类
    by_sector: dict[str, list[dict]] = {}
    for s in all_signals:
        sectors = classify_sector(s["text"])
        if sectors:
            for sec in sectors:
                by_sector.setdefault(sec, []).append(s)
        else:
            by_sector.setdefault("其他投资信号", []).append(s)

    # Top 机会信号（高 score + 高相关度）
    scored = [(s, get_signal_relevance(s["text"], json.loads(s.get("categories_json", "[]"))))
              for s in all_signals]
    scored.sort(key=lambda x: (x[1], x[0]["score"]), reverse=True)
    top_opportunities = [s for s, rel in scored if rel >= RELEVANCE_SCORE_MIN][:10]

    # 构建 Markdown
    lines = [
        "## 📊 投资日报（过去24小时）",
        "",
        f"**生成时间**: {now}",
        f"**信号总量**: {total} 条（主推送≥80分: {main_count} | 快讯层/全量池: {pool_count}）",
        "",
    ]

    # 持仓机会
    if top_opportunities:
        lines.append("### 🟢 持仓机会")
        lines.append("")
        for s in top_opportunities:
            cats = json.loads(s.get("categories_json", "[]") or "[]")
            rel = get_signal_relevance(s["text"], cats)
            emoji = "🟢" if s["sentiment"] == "bullish" else "🔴" if s["sentiment"] == "bearish" else "⚪"
            text_preview = s["text"][:120].replace("\n", " ") + ("..." if len(s["text"]) > 120 else "")
            post_url = s.get("source_url") or (f"https://x.com/{s.get('author_username','')}/status/{s.get('source_post_id','')}" if s.get("author_username") else "")
            lines.append(
                f"{emoji} **{s['score']:.0f}分** | {s['author_name']} | "
                f"{', '.join(cats[:3]) or '综合'} | 相关度 {rel:.0%}\n"
                f"📌 {text_preview}\n"
                f"{'🔗 ' + post_url if post_url else ''}"
            )
            lines.append("")
    else:
        lines.append("### 🟢 持仓机会")
        lines.append("_无直接关联持仓的高质量信号_")
        lines.append("")

    # 题材聚类
    lines.append("### 📡 信号题材分布")
    lines.append("")
    for sector, items in sorted(by_sector.items(), key=lambda x: -len(x[1])):
        avg_score = sum(i["score"] for i in items) / len(items)
        lines.append(f"- **{sector}**：{len(items)} 条，平均 {avg_score:.0f} 分")
    lines.append("")

    # 高分总览
    lines.append("### 📈 高分信号 TOP10")
    lines.append("")
    lines.append("| 分数 | 作者 | 类别 | 要点 |")
    lines.append("|------|------|------|------|")
    for s in signals[:10]:
        cats = json.loads(s.get("categories_json", "[]") or "[]")
        cat_str = "/".join(cats[:3]) if cats else ("快讯池" if s.get("from_pool") else "综合")
        text_preview = s["text"][:60].replace("\n", " ")
        lines.append(f"| {s['score']:.0f} | {s['author_name']} | {cat_str} | {text_preview}... |")
    lines.append("")

    lines.append("_自动生成：FinAgent Monitor v3 | 每交易日 07:00 推送_")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="FinAgent 每日投资日报")
    parser.add_argument("--threshold", type=float, default=60.0, help="信号最低分数阈值")
    parser.add_argument("--limit", type=int, default=200, help="最多读取信号条数")
    parser.add_argument("--output", "-", dest="output", action="store_true", help="输出到 stdout")
    args = parser.parse_args()

    signals = get_signals_24h(threshold=args.threshold, limit=args.limit)
    pool_signals = get_signals_from_pool(limit=300) if args.threshold <= 70 else []
    report = build_report(signals, pool_signals)
    print(report)


if __name__ == "__main__":
    sys.exit(main())
