"""腾讯日 K 与两路盘中快照。两种量比口径在输出处显式区分。"""

from __future__ import annotations

import json
import math
import urllib.request
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from statistics import mean
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
ARCHIVE_TIME = time(15, 5)


def market_time(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(SHANGHAI)
    if now.tzinfo is None:
        return now.replace(tzinfo=SHANGHAI)
    return now.astimezone(SHANGHAI)


@dataclass(frozen=True)
class MarketSnapshot:
    code: str
    suffix: str
    bar_date: str
    is_intraday: bool
    price: float
    prev_close: float
    chg_pct: float
    vol_ratio: float
    vol_metric_kind: str
    v20: float | None = None
    limit_up_price: float | None = None
    sealed: bool = False
    sealed_method: str = "approx_none"
    data_source: str = "tencent_kline"
    fallback_used: bool = False


def closed_bars(rows: list, now: datetime) -> list:
    """排除未来 bar 和当天尚未归档的 bar，拒绝日期乱序或重复。"""
    now = market_time(now)
    try:
        dates = [date.fromisoformat(row[0]) for row in rows]
    except (IndexError, TypeError, ValueError):
        return []
    if dates != sorted(set(dates)):
        return []
    return [row for day, row in zip(dates, rows, strict=True)
            if day < now.date() or (day == now.date() and now.time() >= ARCHIVE_TIME)]


def _number(value: object) -> float:
    if not isinstance(value, (int, float, str)) or isinstance(value, bool):
        raise ValueError("invalid quote field")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError("non-finite quote field")
    return num


def closed_snapshot(code: str, suffix: str, bars: list, index: int) -> MarketSnapshot | None:
    if index < 1:
        return None
    try:
        bar, prev = bars[index], bars[index - 1]
        price, previous = _number(bar[2]), _number(prev[2])
        volume, prev_volume = _number(bar[5]), _number(prev[5])
        if min(price, previous, volume, prev_volume) <= 0:
            return None
        for row in (bar, prev):
            opening, high, low = (_number(row[i]) for i in (1, 3, 4))
            if min(opening, high, low) <= 0:
                return None
    except (IndexError, TypeError, ValueError):
        return None
    # v1.2 用最多 20 根有效前序量计算均量。日 K 不含真实涨停价。
    volumes = []
    for row in bars[max(0, index - 20):index]:
        try:
            prior_volume = _number(row[5])
        except (IndexError, TypeError, ValueError):
            continue
        if prior_volume > 0:
            volumes.append(prior_volume)
    return MarketSnapshot(code, suffix, bar[0], False, price, previous,
                          round((price - previous) / previous * 100, 10), volume / prev_volume,
                          "closed_v_pv", v20=volume / mean(volumes))


class MarketDataProvider:
    def __init__(self, config: dict):
        self.config = config
        self._klines: dict[tuple, list | None] = {}

    def _read(self, url: str) -> bytes:
        if not url.startswith("https://"):
            raise ValueError("quote URL must use HTTPS")
        with urllib.request.urlopen(url, timeout=self.config["request_timeout_sec"]) as response:  # noqa: S310
            return response.read()

    def get_kline(self, code: str, suffix: str, signal_date: str, now: datetime) -> list | None:
        now = market_time(now)
        # 估算只用于请求长度。交易日判定使用实际已归档 bar。
        days = max((now.date() - date.fromisoformat(signal_date)).days, 0)
        count = min(max(self.config["kline_min_bars"], (days * 5 + 6) // 7 + 25),
                    self.config["kline_max_bars"])
        ticker = suffix.lower() + code
        key = (ticker, now.date(), count)
        if key not in self._klines:
            url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={ticker},day,,,{count},qfq"
            try:
                data = json.loads(self._read(url))["data"][ticker]
                self._klines[key] = data.get("qfqday") or data.get("day")
            except (OSError, ValueError, TypeError, AttributeError, KeyError):
                self._klines[key] = None
        return self._klines[key]

    def _tencent_quote(self, code: str, suffix: str) -> tuple:
        url = f"https://qt.gtimg.cn/q={suffix.lower()}{code}"
        fields = self._read(url).decode("gbk").split("~")
        stamp = datetime.strptime(fields[30], "%Y%m%d%H%M%S").replace(tzinfo=SHANGHAI)
        return stamp, fields[3], fields[4], fields[32], fields[49], fields[47]

    def _eastmoney_quote(self, code: str, suffix: str) -> tuple:
        market = 1 if suffix == "SH" else 0
        url = (f"https://push2.eastmoney.com/api/qt/stock/get?secid={market}.{code}"
               "&fltt=2&fields=f43,f50,f51,f59,f60,f86,f170")
        try:
            data = json.loads(self._read(url))["data"]
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError("invalid Eastmoney quote payload") from exc
        price, prev, change, ratio, limit_up = (data[k] for k in ("f43", "f60", "f170", "f50", "f51"))
        prices = (price, prev, limit_up)
        if all(type(value) is int for value in (*prices, change, ratio)):
            digits = int(data["f59"])
            if not 0 <= digits <= 6:
                raise ValueError("invalid Eastmoney price precision")
            price, prev, limit_up = (value / (10 ** digits) for value in prices)
            change, ratio = change / 100, ratio / 100
        stamp = datetime.fromtimestamp(_number(data["f86"]), SHANGHAI)
        return stamp, price, prev, change, ratio, limit_up

    def get_t0_snapshot(self, code: str, suffix: str, signal_date: str,
                        now: datetime) -> MarketSnapshot | None:
        now = market_time(now)
        day = date.fromisoformat(signal_date)
        today = now.date()
        if day > today or (day == today and (today.weekday() >= 5 or now.time() < time(9, 30))):
            return None
        if day < today or now.time() >= ARCHIVE_TIME:
            rows = self.get_kline(code, suffix, signal_date, now)
            bars = [row for row in closed_bars(rows or [], now) if row[0] <= signal_date]
            if bars and (day < today or bars[-1][0] == signal_date):
                daily = closed_snapshot(code, suffix, bars, len(bars) - 1)
                if daily is not None:
                    return daily
        if day < today or self.config["volume_source"] != "intraday_snapshot":
            return None
        guard = self.config["early_session_guard"]
        if guard["enabled"] and time.fromisoformat(guard["start"]) <= now.time() < time.fromisoformat(guard["end"]):
            return None
        providers = {"tencent_qt": self._tencent_quote, "eastmoney_f50": self._eastmoney_quote}
        for index, name in enumerate(self.config["providers"]):
            try:
                stamp, *fields = providers[name](code, suffix)
                price, prev, change, ratio, limit_up = map(_number, fields)
                if (stamp.date() != today or stamp > now or stamp.time() < time(9, 30)
                        or min(price, prev, ratio) <= 0 or limit_up < 0):
                    continue
            except (OSError, ValueError, TypeError, IndexError, KeyError, OverflowError):
                continue
            snapshot = MarketSnapshot(code, suffix, signal_date, True, price, prev, change, ratio,
                                      "intraday_5d_vr", limit_up_price=limit_up or None,
                                      sealed=limit_up > 0 and price >= limit_up * 0.995,
                                      sealed_method="exact_limit_up" if limit_up else "approx_none",
                                      data_source=name)
            return replace(snapshot, fallback_used=index > 0 or now.time() >= ARCHIVE_TIME)
        return None
