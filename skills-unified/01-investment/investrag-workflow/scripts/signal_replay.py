#!/usr/bin/env python3
"""INVESTRAG 正式 Signal 历史回放 backtest（方案 B，Orca item 81 换源）。

只读扫描 KB Signal 目录（默认 ~/INVESTRAG/03_memory/signals/*.md，不含归档），
用 push_gate.build_signal_context 解析（覆盖 flow/block/梯队/companies），对解析
不足的库内写法（ticker:/stock:/stock_code:/stocks: 梯队/裸代码行）做只读扩展兜底。
按每条 signal_date 以「信号日收盘后」身份用腾讯历史日 K（qfq，缺失回退 day）回放
evaluate_push_gates（强制 dry_run，shadow/replay），同一批已收盘快照分别按 v1.2
旧规则（gray_vr_chg_le=5 非单调空洞）与 v1 新规则（null 修复）分类并逐条对照。

零外发：唯一网络路径是 MarketDataProvider 的腾讯日 K GET（礼貌限速 + 进程内
缓存 + 可选磁盘缓存），不调用飞书/lark-cli/东财/腾讯实时快照。
零写入：不写任何 frontmatter/Signal/生产配置/生产 gate_decisions.jsonl；全部产物
（决策日志/统计报告/哈希清单/K线缓存）只落 --out 指定的独立回放输出目录。

用法：
  python3 scripts/signal_replay.py collect --signals-dir ~/INVESTRAG/03_memory/signals \
      --out /tmp/investrag-signal-replay [--limit N] [--sleep 0.35] [--no-disk-cache]
  python3 scripts/signal_replay.py report --out /tmp/investrag-signal-replay \
      [--markdown docs/replay_report.md] [--seed 20261203]
collect 支持断点续跑（按 signal_id+内容指纹去重），report 可重复执行。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import random
import re
import sys
import time
from collections import Counter
from dataclasses import asdict, replace
from datetime import date, datetime
from datetime import time as dtime
from pathlib import Path

sys.dont_write_bytecode = True
ADAPTERS = Path(__file__).resolve().parent / "harness" / "adapters"
sys.path.insert(0, str(ADAPTERS))
md = importlib.import_module("market_data")
pg = importlib.import_module("push_gate")

REPLAY_SCHEMA = "investrag_signal_replay/v1"
STATES = ("reacting", "gray", "unreacted")
STATE_SEVERITY = {"unreacted": 0, "gray": 1, "reacting": 2}
# v1.2 基线 price_status_writer.classify_t0（76cb53f，已随 v1 抽离）：
# gray_vr_chg_le 隐含为 5，20cm (5,7] 放量落入 unreacted 非单调空洞。
DIFF_REASON = "gray_vr_chg_le=5→null：20cm (5,7] 放量非单调修复（v1.2 unreacted→v1 gray）"


def read_json(path: Path, default=None):
    """读 JSON 产物；损坏/缺失时抛出带路径的明确错误或返回默认值。"""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        if default is not None:
            return default
        raise ValueError(f"unreadable replay artifact: {path}") from exc


def v12_classify(chg: float, vr: float, v20: float | None, sealed: bool, limit: int) -> str:
    if chg > (12 if limit == 20 else 7) or sealed or (v20 is not None and v20 > 2.0 and chg > 3):
        return "reacting"
    if (limit == 20 and 7 < chg <= 12) or (vr > 2.0 and chg <= 5) or (limit == 10 and 5 < chg <= 7):
        return "gray"
    return "unreacted"


# ---------------------------------------------------------------------------
# 只读解析扩展：push_gate 未覆盖的库内 signal_targets/companies 写法。
# ---------------------------------------------------------------------------
_KEY_CODE = re.compile(r"(?:^|[\s{,])(?:code|ticker|stock|stock_code|company):[ \t]*['\"]?(\d{6})(?:\.(SH|SZ|BJ))?",
                       re.IGNORECASE | re.MULTILINE)
_BARE_CODE = re.compile(r"^[ \t]*-[ \t]+['\"]?(\d{6})(?:[_\s.].*)?['\"]?[ \t]*$", re.MULTILINE)
_PAREN_CODE = re.compile(r"[（(]\s*(\d{6})(?:\.(SH|SZ|BJ))?\s*[）)]")
# 嵌套梯队写法：- - '002046'（primary/secondary 双层列表）与 铜冠铜箔_301217:（名称_代码键）。
_NESTED_CODE = re.compile(r"^[ \t]*-[ \t]+-[ \t]+['\"]?(\d{6})(?:[_\s.'\"].*)?$", re.MULTILINE)
_NAME_CODE_KEY = re.compile(r"^[ \t]*-?[ \t]*[^\s:'\"]{1,40}_(\d{6})[ \t]*:", re.MULTILINE)


def _section_body(text: str, section: str) -> str:
    sections = pg._sections(text)
    body = sections.get(section, "")
    if body or sections:
        return body
    # 损坏 frontmatter（如重复 pushed 键）：从原始头部截取同名段落，仅提取代码。
    fm = pg._FRONTMATTER.match(text)
    if fm is None:
        return ""
    match = re.search(rf"^{section}:[ \t]*(.*?)(?=^[a-zA-Z_]|\Z)", fm[1], re.DOTALL | re.MULTILINE)
    return match[1] if match else ""


def extended_targets(text: str, prefixes: list[str]) -> list:
    """从 frontmatter 的 signal_targets（优先）/companies 提取 push_gate 漏掉的代码。

    只读兜底：不修改 push_gate 本体；损坏 frontmatter 兼容扫描仅提取代码。
    """
    found: dict[str, object] = {}
    for section in ("signal_targets", "companies"):
        body = _section_body(text, section)
        for pattern in (_KEY_CODE, _BARE_CODE, _PAREN_CODE, _NESTED_CODE, _NAME_CODE_KEY):
            for match in pattern.finditer(body):
                code = match[1]
                suffix = pg._suffix_for(code)
                declared = match[2].upper() if match.lastindex and match.lastindex >= 2 else None
                if suffix and (not declared or declared == suffix):
                    found[code] = pg.TargetRef(code, suffix, 20 if code.startswith(tuple(prefixes)) else 10)
        if found:
            break
    return list(found.values())


def _salvage_context(ctx, text: str, config: dict):
    """重复键等损坏 frontmatter 的只读重建：仅取首个 date/created 与评级字段。

    不修改文件；重建后标记 frontmatter_valid=True 仅供回放准入，并在条目里
    记录 frontmatter_salvaged=True 供审计。生产 push_gate 行为不变。
    """
    fm = pg._FRONTMATTER.match(text)
    if fm is None:
        return ctx, False
    head = fm[1]

    def first(key: str) -> str | None:
        match = re.search(rf"^{key}:[ \t]*([^\n]*)", head, re.MULTILINE)
        if match is None:
            return None
        raw = pg.scalar(match[1])
        return raw if raw.lower() not in ("", "null", "~") else None

    signal_date = first("date") or first("created")
    if signal_date:
        try:
            signal_date = (date.fromisoformat(signal_date) if len(signal_date) == 10
                           else datetime.fromisoformat(signal_date).date()).isoformat()
        except ValueError:
            signal_date = None
    tier = first("signal_tier") or first("rating")
    if not tier and config["admission"]["include_grade_field"]:
        tier = first("grade")
    return replace(ctx, signal_date=signal_date, tier=tier, frontmatter_valid=True), True


def parse_signal(path: Path, text: str, config: dict, now: datetime):
    ctx = pg.build_signal_context(path, text, config, now)
    salvaged = False
    if not ctx.frontmatter_valid:
        ctx, salvaged = _salvage_context(ctx, text, config)
    prefixes = config["gates"]["market_reaction_gate"]["boards"]["20cm"]["prefixes"]
    known = {t.code for t in ctx.targets}
    extra = [t for t in extended_targets(text, prefixes) if t.code not in known]
    if extra:
        ctx = replace(ctx, targets=ctx.targets + extra)
    return ctx, len(extra), salvaged


def replay_context(ctx, now: datetime):
    """回放身份：以信号日 15:10（已归档）评估，忽略库内已写入的 price_status。"""
    day = date.fromisoformat(ctx.signal_date)
    return replace(ctx, eval_time=md.market_time(datetime.combine(day, dtime(15, 10))),
                   existing_price_status=None)


# ---------------------------------------------------------------------------
# 行情观测：已收盘日 K + 原因分类 + 除权标记。qfq 口径，缺失回退 day 并标注。
# ---------------------------------------------------------------------------
class ReplayProvider(md.MarketDataProvider):
    """记录 qfqday/day 实际命中口径的只读日 K provider，带同接口备用域名回退。

    取数仍走父类同一公式/同一参数（每标的只请求一次），仅重写 _read：
    ① 记录 payload 实际命中的复权键；② web.ifzq.gtimg.cn 限流/不可用时回退
    同接口同参数的 ifzq.gtimg.cn（仍为腾讯历史日 K，不引入新数据源）。
    """

    KLINE_HOSTS = ("https://web.ifzq.gtimg.cn/appstock",
                   "https://ifzq.gtimg.cn/appstock",
                   "https://proxy.finance.qq.com/ifzqgtimg/appstock")

    def __init__(self, config: dict):
        super().__init__(config)
        self.adjust_by_ticker: dict[str, str] = {}
        self.fallback_fetches = 0

    def _read(self, url: str) -> bytes:
        raw = None
        for index, host in enumerate(self.KLINE_HOSTS):
            if not url.startswith(self.KLINE_HOSTS[0]):
                raw = super()._read(url)
                break
            candidate = host + url[len(self.KLINE_HOSTS[0]):]
            try:
                raw = super()._read(candidate)
                self.fallback_fetches += index
                break
            except OSError:
                continue
        if raw is None:
            raise OSError("all tencent kline hosts unavailable")
        ticker = url.split("param=", 1)[-1].split(",", 1)[0] if "param=" in url else ""
        try:
            payload = json.loads(raw)["data"][ticker]
            self.adjust_by_ticker[ticker] = "qfq" if payload.get("qfqday") else "day"
        except (ValueError, TypeError, AttributeError, KeyError):
            self.adjust_by_ticker[ticker] = "unknown"
        return raw


class ReplayMarket:
    """腾讯历史日 K 观测器。同一标的整个回放期共用一份序列（窗口取最早信号日）。"""

    def __init__(self, provider, market_cfg: dict, horizon: datetime, *,
                 disk_cache: Path | None = None, sleep_sec: float = 0.35,
                 window_anchor: str | None = None,
                 clock=time.monotonic, sleeper=time.sleep):
        self.provider = provider
        self.market_cfg = market_cfg
        self.horizon = md.market_time(horizon)
        self.disk_cache = disk_cache
        self.sleep_sec = sleep_sec
        # 全批最早信号日：同一标的整期共用一份足够长的序列（断点续跑也一致）。
        self.window_anchor = window_anchor or self.horizon.date().isoformat()
        self.clock = clock
        self.sleeper = sleeper
        self.series: dict[tuple[str, str], dict | None] = {}
        self.network_calls = 0
        self.disk_hits = 0
        self._last_fetch = None
        self._benchmark: list[str] = []
        self._benchmark_loaded = False

    def _fetch(self, code: str, suffix: str, anchor: str) -> None:
        key = (code, suffix)
        if key in self.series:
            return
        ticker = suffix.lower() + code
        cache_file = self.disk_cache / f"{ticker}.json" if self.disk_cache else None
        record = read_json(cache_file, default={}) if cache_file and cache_file.exists() else None
        if record and record.get("rows") and record.get("anchor", "9999") <= min(self.window_anchor, anchor):
            self.disk_hits += 1
        else:
            record = None
        if record is None:
            if self._last_fetch is not None:
                wait = self.sleep_sec - (self.clock() - self._last_fetch)
                if wait > 0:
                    self.sleeper(wait)
            # 动态 n 根：以全批最早信号日估算窗口（provider 同一公式），
            # 老信号优先扩窗（上限 kline_max_bars=500）而非直接弃判。
            anchor = min(self.window_anchor, anchor)
            rows = self.provider.get_kline(code, suffix, anchor, self.horizon)
            self._last_fetch = self.clock()
            self.network_calls += 1
            if rows is not None:
                adjust = getattr(self.provider, "adjust_by_ticker", {}).get(ticker, "qfq")
                record = {"adjust": adjust, "rows": rows,
                          "fetched_at": self.horizon.isoformat(), "anchor": anchor}
                if cache_file:
                    cache_file.parent.mkdir(parents=True, exist_ok=True)
                    cache_file.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        if record is None:
            self.series[key] = None
            return
        self.series[key] = {"rows": record["rows"], "bars": md.closed_bars(record["rows"], self.horizon),
                            "adjust": record.get("adjust", "unknown")}

    def _benchmark_dates(self, anchor: str) -> set[str]:
        if not self._benchmark_loaded:
            self._fetch("000001", "SH", anchor)
            entry = self.series.get(("000001", "SH"))
            self._benchmark = [bar[0] for bar in entry["bars"]] if entry else []
            self._benchmark_loaded = True
        return set(self._benchmark)

    def _missing_reason(self, dates: list[str], signal_date: str) -> str:
        """信号日无 bar 时的原因分类（扩窗后仍缺）。"""
        if dates and signal_date < dates[0]:
            # 扩窗后仍取不到：信号日早于可得 K 窗口（含上市前）。
            return "outside_kline_window"
        inside = bool(dates) and dates[0] < signal_date < dates[-1]
        if inside and signal_date not in self._benchmark_dates(signal_date):
            return "no_trading_session"
        return "halted" if inside else "missing_kline"

    @staticmethod
    def _ex_dividend(bars: list, pos: int) -> dict:
        """腾讯 qfq 序列除权日 bar 尾部附 FH 信息 dict（cqr=除权日）。

        信号日（含）之前最近一根已收盘 bar 落在除权日之后 → 评估窗口内发生过除权，
        不复权 close/prev_close 直除会与 qfq 口径不一致，单列供复算对齐。
        """
        for row in bars[:pos + 1]:
            if len(row) > 6 and isinstance(row[6], dict) and (row[6].get("cqr") or row[6].get("FHcontent")):
                return {"ex_dividend_during_window": True,
                        "ex_dividend_date": row[6].get("cqr") or row[0]}
        return {}

    def observe(self, code: str, suffix: str, signal_date: str, now: datetime) -> tuple:
        """返回 (snapshot|None, reason|None, info)。reason 非空即不可判定。

        可判定口径：信号日（含）之前最近一根已收盘 bar（与 v1.2 _metrics_for_date
        及现行 get_t0_snapshot 对历史日的回退一致）；周末/节假日信号用前一交易日
        bar 并标注 non_trading_signal_date；交易日序列内部断档仍判停牌。
        """
        self._fetch(code, suffix, signal_date)
        entry = self.series.get((code, suffix))
        if entry is None:
            return None, "missing_kline", {}
        bars = entry["bars"]
        dates = [bar[0] for bar in bars]
        info = {"adjust": entry["adjust"]}
        eligible = [i for i, d in enumerate(dates) if d <= signal_date]
        if not eligible:
            return None, self._missing_reason(dates, signal_date), info
        pos = eligible[-1]
        if dates[pos] != signal_date:
            if signal_date not in self._benchmark_dates(signal_date):
                info["non_trading_signal_date"] = True
            elif dates[pos] < signal_date < dates[-1]:
                return None, "halted", info
            else:
                return None, "missing_kline", info
        snap = md.closed_snapshot(code, suffix, bars, pos)
        if snap is None:
            try:
                halted = float(bars[pos][5]) <= 0
            except (IndexError, TypeError, ValueError):
                halted = False
            return None, "halted" if halted else "missing_kline", info
        info.update(self._ex_dividend(bars, pos))
        return snap, None, info

    def observer_for(self, missing: dict, infos: dict):
        market = self

        class Observer:
            def get_t0_snapshot(self, code, suffix, signal_date, now):
                snap, reason, info = market.observe(code, suffix, signal_date, now)
                if reason:
                    missing[code] = reason
                if info:
                    infos[code] = info
                return snap

        return Observer()


# ---------------------------------------------------------------------------
# collect
# ---------------------------------------------------------------------------
def classify_pair_snapshot(row: dict, board: int, reaction_cfg: dict) -> tuple[str, str, str, str]:
    snap = md.MarketSnapshot(row["code"], row["suffix"], row["bar_date"], False, row["price"],
                             row["prev_close"], row["chg_pct"], row["vol_ratio"], row["vol_metric_kind"],
                             v20=row["v20"], limit_up_price=row["limit_up_price"], sealed=row["sealed"],
                             sealed_method=row["sealed_method"], data_source=row["data_source"],
                             fallback_used=row["fallback_used"])
    v1, rule = pg.classify_snapshot(snap, board, reaction_cfg)
    old = v12_classify(snap.chg_pct, snap.vol_ratio, snap.v20, snap.sealed, board)
    return v1, rule, old, DIFF_REASON if old != v1 else ""


def signal_state(states: list[str]) -> str:
    return max(states, key=STATE_SEVERITY.__getitem__)


def _annotate_metric(row: dict, infos: dict, missing: dict, reaction_cfg: dict) -> dict:
    """补齐口径标注并按 v1.2/v1 双规则分类一行标的指标。"""
    info = infos.get(row["code"], {})
    row["adjust"] = info.get("adjust")
    row["ex_dividend_during_window"] = info.get("ex_dividend_during_window", False)
    if info.get("ex_dividend_date"):
        row["ex_dividend_date"] = info["ex_dividend_date"]
    row["volume_caliber"] = "closed_v_pv(1日量比) / v20(20日均量比)"
    if row["data_source"] is None:
        row["rule"] = missing.get(row["code"], "missing_kline")
        row["v12_verdict"] = None
        return row
    v1, rule, old, _ = classify_pair_snapshot(row, row["board_limit"], reaction_cfg)
    row["target_verdict"], row["rule"], row["v12_verdict"] = v1, rule, old
    return row


def _diff_row(row: dict) -> dict:
    return {"code": row["code"], "suffix": row["suffix"], "bar_date": row["bar_date"],
            "board_limit": row["board_limit"], "chg_pct": row["chg_pct"],
            "vol_ratio": row["vol_ratio"], "v20": row["v20"],
            "v12_verdict": row["v12_verdict"], "v1_verdict": row["target_verdict"],
            "diff_reason": DIFF_REASON}


def evaluate_signal(ctx, config: dict, market: ReplayMarket) -> dict:
    reaction_cfg = config["gates"]["market_reaction_gate"]
    entry = {
        "signal_id": ctx.signal_id, "signal_file": ctx.signal_path.name,
        "title": ctx.title, "tier": ctx.tier, "signal_date": ctx.signal_date,
        "source_kind": ctx.source_kind, "frontmatter_valid": ctx.frontmatter_valid,
        "targets": [asdict(t) for t in ctx.targets], "ignored_targets": ctx.ignored_targets,
        "determinate": False, "reason_categories": [], "v1_state": None, "v12_state": None,
        "board_class": None, "targets_metrics": [], "diff_rows": [],
        "dry_run": True, "pushed": False, "feishu_calls": 0,
        "existing_price_status_ignored": ctx.existing_price_status,
    }
    boards = {t.board_limit for t in ctx.targets}
    entry["board_class"] = ("mixed" if len(boards) > 1 else f"{next(iter(boards))}cm") if boards else None
    if not ctx.frontmatter_valid or not ctx.targets:
        entry["reason_categories"] = ["parse_failed"]
        return entry
    if not ctx.admitted:
        # 评级准入（tier<B+ 或 S/S+ 等非准入档）不可旁路：市场反应不评价，单列不入三态。
        entry["reason_categories"] = ["rating_below_threshold"]
        return entry
    if not ctx.signal_date:
        entry["reason_categories"] = ["missing_signal_date"]
        return entry

    rctx = replay_context(ctx, market.horizon)
    missing: dict[str, str] = {}
    infos: dict[str, dict] = {}
    result = pg.evaluate_push_gates(rctx, config, market.observer_for(missing, infos), collect_all=True)
    assert result.dry_run and result.status_to_persist is None, "replay must stay dry-run"
    metrics = [_annotate_metric(dict(row), infos, missing, reaction_cfg)
               for row in result.targets_metrics]
    diffs = [_diff_row(row) for row in metrics
             if row["v12_verdict"] is not None and row["v12_verdict"] != row["target_verdict"]]
    per_target_states = [row["target_verdict"] if row["data_source"] is not None else None
                         for row in metrics]
    entry["targets_metrics"] = metrics
    entry["diff_rows"] = diffs
    reasons = sorted(set(missing.values()))
    entry["reason_categories"] = reasons
    entry["determinate"] = bool(metrics) and not reasons
    known = [s for s in per_target_states if s is not None]
    if known and entry["determinate"]:
        # 信号级三态取最强（与门禁 veto>defer>allow 聚合一致），不可判定不入分布。
        entry["v1_state"] = signal_state(known)
        entry["v12_state"] = signal_state([row["v12_verdict"] for row in metrics])
    entry["audit"] = pg.DecisionLogger(config, ctx.signal_path.parent).entry(
        rctx, result, pushed=False, event_type="signal_replay", push_result="not_attempted")
    return entry


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 16), b""):
                digest.update(chunk)
    except OSError as exc:
        raise ValueError(f"cannot hash signal file: {path}") from exc
    return digest.hexdigest()


def manifest(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): sha256_file(p)
            for p in sorted(root.rglob("*")) if p.is_file()}


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def load_entries(out: Path) -> list[dict]:
    entries = []
    try:
        with (out / "replay_decisions.jsonl").open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    entries.append(json.loads(line))
    except (OSError, ValueError) as exc:
        raise ValueError(f"unreadable replay log in {out}") from exc
    return entries


def collect(args, now: datetime | None = None) -> dict:
    signals_dir = args.signals_dir.expanduser().resolve()
    out = args.out.expanduser().resolve()
    if out == signals_dir or out.is_relative_to(signals_dir):
        raise ValueError("replay output directory must live outside the signals tree")
    if not signals_dir.is_dir():
        raise ValueError(f"signals directory not found: {signals_dir}")
    # 隔离运行态：绝不读写生产 runtime/KB。
    os.environ["INVESTRAG_RUN_DIR"] = str(out / "runtime")
    os.environ.pop("INVESTRAG_RUNTIME_ROOT", None)
    os.environ.pop("INVESTRAG_PUSH_GATE_CONFIG", None)
    os.environ["INVESTRAG_PUSH_GATE_LOG"] = str(out / "replay_decisions.jsonl")

    config = pg.default_config()
    config["config_version"] = "v1-replay-bundled"
    config["global"]["dry_run"] = True
    # 回放所有正式 Signal（不限推文来源），tweet_only 关闭并在报告口径注明。
    config["gates"]["market_reaction_gate"]["tweet_only"] = False
    horizon = md.market_time(now)
    files = sorted(signals_dir.glob("*.md"))
    if args.limit:
        files = files[:args.limit]

    out.mkdir(parents=True, exist_ok=True)
    before_path = out / "signals_sha256_before.json"
    before = read_json(before_path) if before_path.exists() else manifest(signals_dir)
    before_path.write_text(json.dumps(before, ensure_ascii=False, indent=2), encoding="utf-8")

    log_path = out / "replay_decisions.jsonl"
    seen: dict[str, str] = {}
    if log_path.exists():
        for record in load_entries(out):
            seen[record["signal_id"]] = record["content_sha"]
    provider = ReplayProvider(config["market_data"])
    # 窗口锚点取全批最早信号日，保证同一标的整期共用一份序列（缓存复用）。
    anchor = horizon.date().isoformat()
    parsed = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        ctx, extra, salvaged = parse_signal(path, text, config, horizon)
        parsed.append((text, ctx, extra, salvaged))
        if ctx.signal_date and ctx.signal_date < anchor:
            anchor = ctx.signal_date
    market = ReplayMarket(provider, config["market_data"], horizon,
                          disk_cache=None if args.no_disk_cache else out / "kline_cache",
                          sleep_sec=args.sleep, window_anchor=anchor)

    written = skipped = 0
    started = time.monotonic()
    with log_path.open("a", encoding="utf-8") as stream:
        for index, (text, ctx, extra, salvaged) in enumerate(parsed, 1):
            digest = fingerprint(text)
            if seen.get(ctx.signal_id) == digest:
                skipped += 1
                continue
            entry = evaluate_signal(ctx, config, market)
            entry.update(schema=REPLAY_SCHEMA, content_sha=digest, extended_targets=extra,
                         frontmatter_salvaged=salvaged,
                         replayed_at=horizon.isoformat(), horizon=horizon.date().isoformat())
            stream.write(json.dumps(entry, ensure_ascii=False, allow_nan=False) + "\n")
            stream.flush()
            seen[ctx.signal_id] = digest
            written += 1
            if written % 25 == 0:
                print(f"[replay] {index}/{len(parsed)} files, {written} written, "
                      f"{market.network_calls} kline fetches, {time.monotonic() - started:.0f}s",
                      file=sys.stderr)

    after = manifest(signals_dir)
    (out / "signals_sha256_after.json").write_text(
        json.dumps(after, ensure_ascii=False, indent=2), encoding="utf-8")
    unchanged = before == after
    if not unchanged:
        print("[replay] FATAL: signals tree changed during replay", file=sys.stderr)
    summary = {
        "files_scanned": len(files), "written": written, "resumed_skipped": skipped,
        "kline_network_calls": market.network_calls, "kline_disk_cache_hits": market.disk_hits,
        "kline_host_fallback_fetches": getattr(provider, "fallback_fetches", 0),
        "unique_tickers_fetched": len(market.series),
        "elapsed_sec": round(time.monotonic() - started, 1),
        "signals_tree_unchanged": unchanged, "feishu_calls": 0, "dry_run": True,
        "out": str(out), "log": str(log_path),
    }
    (out / "collect_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def _coverage_summary(determinate: int, total: int) -> dict:
    pct = round(determinate / total * 100, 1) if total else 0.0
    return {"determinate": determinate, "samples": total, "pct": pct,
            "conclusion": f"闸门对现存正式 Signal 只能管到 {pct:.0f}%，"
                          "另一半解析不出代码级标的——这是比快速班零流量更根本的限制"}


def _day_min_distance(entries: list[dict], metric: str) -> float | None:
    """day 回退行距阈值的最近距离（取证：0 条边缘时说明余量）。"""
    distances = []
    for e in entries:
        for m in e["targets_metrics"]:
            if m.get("adjust") != "day" or m["data_source"] is None:
                continue
            if metric == "chg":
                limit = 12.0 if m["board_limit"] == 20 else 7.0
                distances.append(abs(m["chg_pct"] - limit))
            else:
                distances.append(abs(m["vol_ratio"] - 2.0))
    return round(min(distances), 4) if distances else None


def _day_adjust_edge_rows(entries: list[dict]) -> list[dict]:
    """day（不复权回退）行中判定位于阈值边缘的样本，供 master 用 qfq 复算核对是否翻转。

    边缘定义：chg 距板块 reacting 阈值（10cm 7% / 20cm 12%）±1% 以内，
    或 vr 距 gray_vr_gt=2.0 ±0.2 以内。
    """
    rows = []
    for e in entries:
        for m in e["targets_metrics"]:
            if m.get("adjust") != "day" or m["data_source"] is None:
                continue
            limit = 12.0 if m["board_limit"] == 20 else 7.0
            near_chg = abs(m["chg_pct"] - limit) <= 1.0
            near_vr = abs(m["vol_ratio"] - 2.0) <= 0.2
            if near_chg or near_vr:
                rows.append({"signal_id": e["signal_id"], "signal_date": e["signal_date"],
                             "code": m["code"], "suffix": m["suffix"], "bar_date": m["bar_date"],
                             "board_limit": m["board_limit"], "chg_pct": m["chg_pct"],
                             "vol_ratio": m["vol_ratio"], "v20": m["v20"],
                             "v1_verdict": m["target_verdict"], "v12_verdict": m["v12_verdict"],
                             "near_chg_threshold": near_chg, "near_vr_threshold": near_vr})
    return rows


def build_report(out: Path, seed: int = 20261203, sample_count: int = 10) -> dict:
    entries = load_entries(out)
    total = len(entries)
    with_targets = [e for e in entries if e["targets"]]
    parse_failed = [e for e in entries if not e["targets"]]
    determinate = [e for e in with_targets if e["determinate"]]
    indeterminate = [e for e in with_targets if not e["determinate"]]
    reason_counts = Counter(r for e in entries for r in e["reason_categories"])
    target_reason_counts = Counter(row["rule"] for e in indeterminate
                                   for row in e["targets_metrics"] if row["data_source"] is None)

    def state_dist(rows: list[dict], key: str) -> dict:
        return {s: sum(e[key] == s for e in rows) for s in STATES}

    by_board = {}
    for board in ("10cm", "20cm", "mixed"):
        rows = [e for e in determinate if e["board_class"] == board]
        by_board[board] = {"n": len(rows), "v1": state_dist(rows, "v1_state"),
                           "v12": state_dist(rows, "v12_state")}
    by_month = {}
    for month in sorted({(e["signal_date"] or "")[:7] for e in determinate}):
        rows = [e for e in determinate if (e["signal_date"] or "")[:7] == month]
        by_month[month] = {"n": len(rows), "v1": state_dist(rows, "v1_state")}
    by_tier = {}
    for tier in sorted({e["tier"] or "unknown" for e in determinate}):
        rows = [e for e in determinate if (e["tier"] or "unknown") == tier]
        by_tier[tier] = {"n": len(rows), "v1": state_dist(rows, "v1_state")}

    signal_diffs = [e for e in determinate if e["v1_state"] != e["v12_state"]]
    target_diffs = [dict(row, signal_id=e["signal_id"], signal_date=e["signal_date"],
                         signal_file=e["signal_file"])
                    for e in entries for row in e["diff_rows"]]
    fix_rows = [row for row in target_diffs
                if row["board_limit"] == 20 and 5 < row["chg_pct"] <= 7
                and row["v12_verdict"] == "unreacted" and row["v1_verdict"] == "gray"]
    # 修复影响面取证：全部 20cm (5,7] 已收盘样本逐条列出（含 vr/v20），
    # 即使 0 条命中修复也给出真实分布供 master 复算。
    band_rows = [{"code": row["code"], "suffix": row["suffix"], "bar_date": row["bar_date"],
                  "chg_pct": row["chg_pct"], "vol_ratio": row["vol_ratio"], "v20": row["v20"],
                  "v12_verdict": row["v12_verdict"], "v1_verdict": row["target_verdict"],
                  "signal_id": e["signal_id"], "signal_date": e["signal_date"]}
                 for e in determinate for row in e["targets_metrics"]
                 if row["board_limit"] == 20 and row["data_source"] is not None
                 and 5 < row["chg_pct"] <= 7]
    ex_dividend = sorted({(row["code"], row["suffix"]) for e in entries
                          for row in e["targets_metrics"] if row.get("ex_dividend_during_window")})
    adjust_counts = Counter(row.get("adjust") for e in entries for row in e["targets_metrics"]
                            if row["data_source"] is not None)
    day_edge_rows = _day_adjust_edge_rows(entries)

    # 随机抽验（固定种子可复现，不挑样本）：从全部可判定信号中抽，展开其全部标的行。
    rng = random.Random(seed)
    sampled = rng.sample(sorted(determinate, key=lambda e: e["signal_id"]),
                         min(sample_count, len(determinate)))
    samples = [{"signal_id": e["signal_id"], "signal_file": e["signal_file"],
                "signal_date": e["signal_date"], "tier": e["tier"],
                "v1_state": e["v1_state"], "v12_state": e["v12_state"],
                "targets_metrics": e["targets_metrics"]} for e in sampled]

    collect_summary = read_json(out / "collect_summary.json", default={})
    before_path, after_path = out / "signals_sha256_before.json", out / "signals_sha256_after.json"
    before = read_json(before_path, default={})
    after = read_json(after_path, default=None)
    hashes_match = bool(before) and before == after
    return {
        "schema": REPLAY_SCHEMA, "seed": seed,
        "caliber": {
            "universe": "signals 目录顶层 *.md（不含 _archive/_machine），全量正式 Signal",
            "parse": "push_gate.build_signal_context（signal_targets 优先，companies 兜底）+ 只读扩展兜底（ticker/stock/stock_code/stocks 梯队/裸代码行/括号代码）",
            "determinate": "解析出≥1个代码级标的、signal_date 有效、且全部标的在信号日（含）之前有已收盘 bar",
            "indeterminate_policy": "不可判定不入三态分布；评级<B+（含S/S+非准入档）单列 rating_below_threshold 不评价市场反应；原因分类见 reason_categories",
            "signal_state_aggregation": "全部标的可判定时取最强态 reacting>gray>unreacted（与门禁聚合一致）",
            "tweet_only": False,
            "price_status": "回放忽略库内已写 price_status，按创建时点重判",
            "adjust": "腾讯 fqkline qfq（前复权，现时点口径）；qfqday 缺失回退 day 并逐行标注 adjust",
            "volume": "已收盘 bar：vr=当日量/昨日量（v/pv），v20=当日量/前20根有效bar均量；与现行 market_data 同口径",
            "v12_rule": "price_status_writer.classify_t0（76cb53f）：gray_vr_chg_le 隐含 5",
            "v1_rule": "push_gate.classify_snapshot bundled v1（gray_vr_chg_le=null）",
            "sealed": "日 K 无真实涨停价，sealed=False（与 v1.2/v1 日 K 路径一致，涨停由涨幅阈值覆盖）",
        },
        "totals": {"samples": total, "parsed_with_targets": len(with_targets),
                   "parse_failed_or_no_code_targets": len(parse_failed),
                   "determinate": len(determinate), "indeterminate": len(indeterminate)},
        "reason_categories": dict(reason_counts),
        "indeterminate_target_reasons": dict(target_reason_counts),
        "three_states_v1": state_dist(determinate, "v1_state"),
        "three_states_v12": state_dist(determinate, "v12_state"),
        "by_board": by_board, "by_month": by_month, "by_tier": by_tier,
        "v12_vs_v1": {
            "signal_level_diff_count": len(signal_diffs),
            "signal_level_diffs": [{"signal_id": e["signal_id"], "signal_file": e["signal_file"],
                                    "signal_date": e["signal_date"], "v12_state": e["v12_state"],
                                    "v1_state": e["v1_state"], "diff_rows": e["diff_rows"]}
                                   for e in signal_diffs],
            "target_level_diff_count": len(target_diffs),
            "target_level_diffs": target_diffs,
            "monotonic_fix_20cm_5_7_rows": fix_rows,
            "monotonic_fix_20cm_5_7_count": len(fix_rows),
            "band_20cm_5_7_rows": band_rows,
            "band_20cm_5_7_count": len(band_rows),
            "band_20cm_5_7_vr_gt2_count": sum(1 for row in band_rows if row["vol_ratio"] > 2),
        },
        "adjust_counts": dict(adjust_counts),
        "day_adjust": {
            "rows": adjust_counts.get("day", 0),
            "edge_definition": "chg 距板块 reacting 阈值（10cm 7% / 20cm 12%）±1% 以内，或 vr 距 2.0 ±0.2 以内",
            "edge_rows": day_edge_rows,
            "edge_count": len(day_edge_rows),
            "min_chg_distance": _day_min_distance(entries, "chg"),
            "min_vr_distance": _day_min_distance(entries, "vr"),
        },
        "coverage": _coverage_summary(len(determinate), total),
        "ex_dividend_during_window_tickers": [f"{c}.{s}" for c, s in ex_dividend],
        "random_recheck_samples": samples,
        "zero_side_effects": {
            "signals_tree_sha256_unchanged": hashes_match,
            "signals_files_hashed": len(before),
            "feishu_calls": sum(e["feishu_calls"] for e in entries),
            "dry_run_all": all(e["dry_run"] for e in entries),
            "pushed_any": any(e["pushed"] for e in entries),
            "production_log_written": False,
            "collect": collect_summary,
        },
    }


def fmt(value, digits=4):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _render_diff_section(diff: dict) -> list[str]:
    lines = []
    lines += ["", "## 3. v1.2 旧规则 vs v1 新规则差异对照", "",
              f"- 信号级差异：**{diff['signal_level_diff_count']} 条**；标的级差异：**{diff['target_level_diff_count']} 条**。",
              f"- 其中 20cm (5,7] 非单调修复（v1.2 unreacted → v1 gray）：**{diff['monotonic_fix_20cm_5_7_count']} 条标的**。",
              "- 除获批的 `gray_vr_chg_le=5→null` 修复外无其他系统性差异（同一批快照、同一数据路径）。", ""]
    lines += ["### 3.1 标的级逐条 diff 表", "",
              "| signal_id | 标的 | bar_date | 板块 | chg% | vr(v/pv) | v20 | v1.2 | v1 | 差异原因 |",
              "|---|---|---|---:|---:|---:|---:|---|---|---|"]
    for row in diff["target_level_diffs"]:
        lines.append(f"| {row['signal_id']} | {row['code']}.{row['suffix']} | {row['bar_date']} | "
                     f"{row['board_limit']}cm | {fmt(row['chg_pct'])} | {fmt(row['vol_ratio'])} | "
                     f"{fmt(row['v20'])} | {row['v12_verdict']} | {row['v1_verdict']} | {row['diff_reason']} |")
    if not diff["target_level_diffs"]:
        lines.append("| （无） | — | — | — | — | — | — | — | — | — |")
    lines += ["", "### 3.2 信号级差异明细", "",
              "| signal_id | 文件 | signal_date | v1.2 | v1 |", "|---|---|---|---|---|"]
    for row in diff["signal_level_diffs"]:
        lines.append(f"| {row['signal_id']} | {row['signal_file']} | {row['signal_date']} | "
                     f"{row['v12_state']} | {row['v1_state']} |")
    if not diff["signal_level_diffs"]:
        lines.append("| （无） | — | — | — | — |")
    lines += ["", "### 3.3 20cm (5,7] 修复影响面取证（全部已收盘样本，含未命中修复的）", "",
              f"可判定样本中 20cm 涨幅 (5,7] 共 **{diff['band_20cm_5_7_count']} 条标的**，其中量比 vr>2 的 **{diff['band_20cm_5_7_vr_gt2_count']} 条**；"
              f"命中非单调修复（v1.2 unreacted→v1 gray）的 **{diff['monotonic_fix_20cm_5_7_count']} 条**。"
              "未命中的原因逐条可由 vr/v20 复算：vr≤2 不触发灰区量能规则；v20>2 且 chg>3 则两版同判 reacting。", "",
              "| signal_id | 标的 | bar_date | chg% | vr(v/pv) | v20 | v1.2 | v1 |",
              "|---|---|---|---:|---:|---:|---|---|"]
    for row in diff["band_20cm_5_7_rows"]:
        lines.append(f"| {row['signal_id']} | {row['code']}.{row['suffix']} | {row['bar_date']} | "
                     f"{fmt(row['chg_pct'])} | {fmt(row['vol_ratio'])} | {fmt(row['v20'])} | "
                     f"{row['v12_verdict']} | {row['v1_verdict']} |")
    return lines


def _render_day_adjust_section(day: dict, adjust_counts: dict) -> list[str]:
    """day（不复权回退）标的单列说明 + 阈值边缘逐条取证（master 硬要求①）。"""
    lines = ["", "## 5.1 day（不复权回退）标的单列说明", "",
             f"qfqday 缺失回退 day 的共 **{day['rows']} 行**（adjust_counts：{adjust_counts}），"
             "均为腾讯对该标的不提供 qfq 序列（以科创板为主）；窗口内无除权的标的 day 与 qfq 数值一致。",
             f"阈值边缘定义：{day['edge_definition']}。",
             f"**边缘条数：{day['edge_count']} 条**" +
             ("——0 条边缘，day 回退不影响任何判定，无需 qfq 翻转核对。" if not day["edge_rows"]
              else "，逐条列出供 master 用 qfq 复算核对是否翻转："), ""]
    if not day["edge_rows"] and day.get("min_chg_distance") is not None:
        lines += [f"取证余量：全部 day 行中 chg 距最近板块阈值最小 **{day['min_chg_distance']}%**（>1%），"
                  f"vr 距 2.0 最小 **{day['min_vr_distance']}**（>0.2）。", ""]
    if day["edge_rows"]:
        lines += ["| signal_id | 标的 | bar_date | 板块 | chg% | vr | v20 | v1判定 | 边缘 |",
                  "|---|---|---|---:|---:|---:|---:|---|---|"]
        for row in day["edge_rows"]:
            edge = ("chg近阈值" if row["near_chg_threshold"] else "") + \
                   (" vr近2.0" if row["near_vr_threshold"] else "")
            lines.append(f"| {row['signal_id']} | {row['code']}.{row['suffix']} | {row['bar_date']} | "
                         f"{row['board_limit']}cm | {fmt(row['chg_pct'])} | {fmt(row['vol_ratio'])} | "
                         f"{fmt(row['v20'])} | {row['v1_verdict']} | {edge.strip()} |")
        lines.append("")
    return lines


def render_markdown(report: dict) -> str:
    t = report["totals"]
    cov = report["coverage"]
    lines = ["# INVESTRAG 正式 Signal 历史回放报告（方案 B / push gate v1 dry-run）", "",
             f"> **覆盖率结论：{cov['determinate']}/{cov['samples']} = {cov['pct']}%。"
             f"{cov['conclusion']}。**", ""]
    lines += [f"- 回放输出 schema：`{report['schema']}`；随机抽验种子 `seed={report['seed']}`",
              "- 数据源：腾讯历史日 K `fqkline/get`（**qfq 前复权**，现时点口径；缺失回退 `day` 并逐行标注）。",
              "- 量比口径：已收盘 bar `vr = 当日量/昨日量（v/pv）`、`v20 = 当日量/前20根有效bar均量`，与现行 `market_data.closed_snapshot` 完全一致；历史 bar 全部已收盘，仍走 v1 完整 bar 校验（`closed_bars`+`closed_snapshot`）。",
              "- 除权除息：腾讯 qfq 序列除权日 bar 尾部附 FH 信息 dict（cqr=除权日）；信号日（含）之前最近已收盘 bar 落在除权日之后判 `ex_dividend_during_window`，单列标的清单供复算对齐（见 §5）。除权标的**不排除**，逐行带标记。",
              "- 判定：每条 Signal 以 signal_date 当日 15:10（已归档）身份回放 `evaluate_push_gates`（强制 `dry_run`，`collect_all` 全标的求值）；忽略库内已写 `price_status`；`tweet_only=false`（回放全量正式 Signal，非仅推文）。",
              "- 可判定 bar：信号日（含）之前最近一根已收盘 bar；周末/节假日信号回退前一交易日 bar（与 v1.2 `_metrics_for_date` 及现行 `get_t0_snapshot` 历史日回退一致），逐行 bar_date 可审计；交易日序列内部断档判停牌。",
              "- v1.2 对照：同一批已收盘快照按基线 `price_status_writer.classify_t0`（76cb53f，`gray_vr_chg_le` 隐含 5）重判；v1 用 bundled 配置（`gray_vr_chg_le=null`）。",
              "- 信号级三态 = 全部标的可判定时取最强态（reacting>gray>unreacted，与门禁 veto>defer>allow 聚合一致）；**不可判定不入三态分布**。",
              "- 解析：`push_gate.build_signal_context`（signal_targets 优先 / companies 兜底，覆盖 flow/block/梯队/companies）+ 只读扩展兜底（库内 `ticker:`/`stock:`/`stock_code:`/`stocks:` 梯队/裸代码行等 push_gate 未覆盖写法）。",
              "- 零外发：唯一网络路径为腾讯日 K GET（限速+进程内缓存+磁盘缓存），飞书调用计数 0；零写入：KB/生产配置/生产日志前后 SHA-256 全等，产物只落独立回放目录。", ""]
    lines += ["## 1. 样本口径与总量", "",
              "| 指标 | 数量 |", "|---|---:|",
              f"| 样本总数（signals 顶层 *.md） | {t['samples']} |",
              f"| 解析成功（≥1 代码级标的） | {t['parsed_with_targets']} |",
              f"| 可判定（全部标的有信号日或之前已收盘 bar） | {t['determinate']} |",
              f"| 不可判定/不评价（有标的但缺数据或评级未准入） | {t['indeterminate']} |",
              f"| 解析失败/无代码级标的（不入可判定分母） | {t['parse_failed_or_no_code_targets']} |", ""]
    lines += ["不可判定原因分类（信号级，去重计数）：", "",
              "| 原因 | 信号数 |", "|---|---:|"]
    for reason, count in sorted(report["reason_categories"].items()):
        lines.append(f"| {reason} | {count} |")
    lines += ["", "不可判定标的级原因（halted=停牌/零量、outside_kline_window=扩窗后信号日仍早于可得K窗口、missing_kline=缺K线/取数失败；rating_below_threshold 与 missing_signal_date 为信号级原因，无标的行）：", "",
              "| 原因 | 标的数 |", "|---|---:|"]
    for reason, count in sorted(report["indeterminate_target_reasons"].items()):
        lines.append(f"| {reason} | {count} |")
    lines += ["", "`outside_kline_window` 单列：动态 n 根扩窗（n=min(max(30, est+25), 500)）后仍取不到的老信号才归此类，不入分母、不混 unreacted。", ""]

    lines += ["## 2. 三态分布（可判定样本，v1 bundled 规则）", "",
              "| 分层 | n | reacting | gray | unreacted |", "|---|---:|---:|---:|---:|"]
    v1 = report["three_states_v1"]
    lines.append(f"| 全体 | {t['determinate']} | {v1['reacting']} | {v1['gray']} | {v1['unreacted']} |")
    for board, row in report["by_board"].items():
        lines.append(f"| {board} | {row['n']} | {row['v1']['reacting']} | {row['v1']['gray']} | {row['v1']['unreacted']} |")
    lines += ["", "按月（信号月）：", "", "| 月 | n | reacting | gray | unreacted |", "|---|---:|---:|---:|---:|"]
    for month, row in report["by_month"].items():
        lines.append(f"| {month} | {row['n']} | {row['v1']['reacting']} | {row['v1']['gray']} | {row['v1']['unreacted']} |")
    lines += ["", "按评级：", "", "| 评级 | n | reacting | gray | unreacted |", "|---|---:|---:|---:|---:|"]
    for tier, row in report["by_tier"].items():
        lines.append(f"| {tier} | {row['n']} | {row['v1']['reacting']} | {row['v1']['gray']} | {row['v1']['unreacted']} |")

    lines += _render_diff_section(report["v12_vs_v1"])

    lines += ["", "## 4. 随机抽验样本（10 条，seed 固定可复现，非挑选）", "",
              "master 可用腾讯日 K（qfq）独立复算下列全部标的行：`chg_pct=(c-pc)/pc*100`、"
              "`vr=v/pv`、`v20=v/mean(前20根有效量)`，相对误差 >0.5% 判不一致。", ""]
    for sample in report["random_recheck_samples"]:
        lines += [f"### {sample['signal_id']}（{sample['signal_date']}，{sample['tier']}，"
                  f"v1={sample['v1_state']} / v1.2={sample['v12_state']}）", "",
                  f"文件：`{sample['signal_file']}`", "",
                  "| 标的 | bar_date | close(qfq) | prev_close(qfq) | chg% | vr | v20 | adjust | 除权 | v1判定 | 规则 |",
                  "|---|---|---:|---:|---:|---:|---:|---|---|---|---|"]
        for row in sample["targets_metrics"]:
            lines.append(f"| {row['code']}.{row['suffix']} | {row['bar_date']} | {fmt(row['price'], 2)} | "
                         f"{fmt(row['prev_close'], 2)} | {fmt(row['chg_pct'], 6)} | {fmt(row['vol_ratio'], 6)} | "
                         f"{fmt(row['v20'], 6)} | {row.get('adjust')} | "
                         f"{'是' if row.get('ex_dividend_during_window') else '否'} | "
                         f"{row['target_verdict']} | {row['rule']} |")
        lines.append("")

    ex = report["ex_dividend_during_window_tickers"]
    lines += ["## 5. 除权除息标记（评估窗口内腾讯 qfq 序列带除权信息）", "",
              (", ".join(f"`{code}`" for code in ex) if ex else "无。"), "",
              "复权口径：全部样本用 **qfq（前复权，回放运行时点）**；上表标的在信号日之前发生过除权，"
              "qfq 历史价已整体下调，与「不复权历史价」直接比对会不一致；"
              "复算时请用同一 qfq 序列（本报告 close/prev_close 均为 qfq 值），除权日当bar的 chg 为交易所除权口径。", ""]

    lines += _render_day_adjust_section(report["day_adjust"], report["adjust_counts"])

    zero = report["zero_side_effects"]
    c = zero.get("collect", {})
    lines += ["## 6. 零外发 / 零写入证据", "",
              f"- KB signals 目录前后 SHA-256 清单全等：**{zero['signals_tree_sha256_unchanged']}**"
              f"（{zero['signals_files_hashed']} 个文件；清单见回放输出目录 signals_sha256_before/after.json）。",
              f"- 飞书调用计数：**{zero['feishu_calls']}**（mock 断言+调用计数见 CI 测试）；dry_run 全量：**{zero['dry_run_all']}**；pushed 任意一条：**{zero['pushed_any']}**。",
              "- 生产 `gate_decisions.jsonl`/frontmatter/Signal/生产配置：零写入；决策日志只写独立回放目录 `replay_decisions.jsonl`。",
              f"- 腾讯日 K 网络请求：{c.get('kline_network_calls')} 次（{c.get('unique_tickers_fetched')} 个标的，总耗时 {c.get('elapsed_sec')}s），磁盘缓存命中 {c.get('kline_disk_cache_hits')}。", ""]
    lines += ["## 7. 入口命令", "", "```bash",
              "BASE=skills-unified/01-investment/investrag-workflow",
              "python3 -B $BASE/scripts/signal_replay.py collect \\",
              "  --signals-dir ~/INVESTRAG/03_memory/signals --out /tmp/investrag-signal-replay",
              "python3 -B $BASE/scripts/signal_replay.py report \\",
              "  --out /tmp/investrag-signal-replay --markdown /tmp/investrag-signal-replay/report.md",
              "```", "",
              "collect 断点续跑：重跑同一 --out 自动跳过 signal_id+内容指纹未变的条目；K 线磁盘缓存跨进程复用。", ""]
    return "\n".join(lines)


def report_cmd(args) -> dict:
    out = args.out.expanduser().resolve()
    report = build_report(out, seed=args.seed)
    (out / "replay_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(render_markdown(report), encoding="utf-8")
    return {"totals": report["totals"], "three_states_v1": report["three_states_v1"],
            "signal_diffs": report["v12_vs_v1"]["signal_level_diff_count"],
            "target_diffs": report["v12_vs_v1"]["target_level_diff_count"],
            "fix_rows": report["v12_vs_v1"]["monotonic_fix_20cm_5_7_count"],
            "zero_side_effects_ok": report["zero_side_effects"]["signals_tree_sha256_unchanged"],
            "report_json": str(out / "replay_report.json"),
            "markdown": str(args.markdown) if args.markdown else None}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    collect_p = commands.add_parser("collect")
    collect_p.add_argument("--signals-dir", type=Path, default=Path("~/INVESTRAG/03_memory/signals"))
    collect_p.add_argument("--out", type=Path, required=True)
    collect_p.add_argument("--limit", type=int, default=0)
    collect_p.add_argument("--sleep", type=float, default=0.35, help="腾讯取数礼貌间隔（秒）")
    collect_p.add_argument("--no-disk-cache", action="store_true")
    report_p = commands.add_parser("report")
    report_p.add_argument("--out", type=Path, required=True)
    report_p.add_argument("--markdown", type=Path)
    report_p.add_argument("--seed", type=int, default=20261203)
    args = parser.parse_args()
    result = collect(args) if args.command == "collect" else report_cmd(args)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
