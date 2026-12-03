#!/usr/bin/env python3
"""price_status T+0 写入器（framework_20261203 v1.2 三态，master 指出的缺失写入方）。

触发链路：feishu_signal_pusher.main() 在推送闸判定前调用 ensure_price_status()——
仅对推文类来源（frontmatter sources 含 x.com/twitter.com）且缺失 price_status 的
Signal 计算并写入；非推文来源不写字段（保持向后兼容）。

数据：腾讯日K（与 gray_adjudicator/阈值实证同口径）。多标的任一 reacting 即整体
reacting、任一 gray 即 gray（保守）。取不到当日K线 → gray（交 T+1 裁决器），
绝不因缺数据放行推送。

v1.2 阈值（23标的两轮实测定稿）：
  reacting: 涨幅 主板>7% / 创业科创>12%；或封板；或 当日量>20日均量×2 且涨幅>3%
  gray:     20cm 7%<chg≤12%；或 量比>2.0 且 chg≤5%；或 主板 5%<chg≤7%
  unreacted: 其余
"""
from __future__ import annotations

import re
from datetime import date as _date
from pathlib import Path

from gray_adjudicator import fetch_kline, tencent_code

# 进程内 K 线缓存（master：72s 耗时问题）：同一标的同一天只取一次。
# key=(tcode, 今日)；进程短命（每次 pusher 调用），无需淘汰。
_KLINE_CACHE: dict[tuple[str, str], list | None] = {}


def _cached_fetch(tcode: str) -> list | None:
    from datetime import date as _d
    key = (tcode, _d.today().isoformat())
    if key not in _KLINE_CACHE:
        _KLINE_CACHE[key] = fetch_kline(tcode)
    return _KLINE_CACHE[key]

_TARGET_RE = re.compile(r"\{code:\s*(\d{6})\.(SH|SZ|BJ),", re.IGNORECASE)
_CODE_NAME_RE = re.compile(r"\b(\d{6})[_\s]")  # 兜底："002851_麦格米特" / "300054 某公司"
_CODE_PAREN_RE = re.compile(r"[（(](\d{6})[）)]")  # 兜底："鼎龙股份 (300054)"
_DATE_RE = re.compile(r"^date:\s*['\"]?(\d{4}-\d{2}-\d{2})", re.MULTILINE)
_PRICE_RE = re.compile(r"^\s*price_status:\s*['\"]?[a-z_]+", re.MULTILINE)
_TWEET_SOURCE_RE = re.compile(r"(x\.com|twitter\.com)/", re.IGNORECASE)


def board_limit(code: str) -> int:
    """涨跌停幅度档位：创业板30/科创板68（及北交所，保守用同档）→20cm；其余主板10cm。"""
    return 20 if code.startswith(("30", "68", "83", "87", "92")) else 10


def classify_t0(chg: float, vr: float, v20: float, sealed: bool, limit: int) -> str:
    """framework v1.2 三态判定（单标的、T+0）。"""
    if chg > (12 if limit == 20 else 7) or sealed or (v20 > 2.0 and chg > 3):
        return "reacting"
    if (limit == 20 and 7 < chg <= 12) or (vr > 2.0 and chg <= 5) or (limit == 10 and 5 < chg <= 7):
        return "gray"
    return "unreacted"


def _metrics_for_date(kline: list, signal_date: str, *, today: str | None = None,
                      now_hm: tuple[int, int] | None = None) -> tuple[float, float, float, bool] | None:
    """取信号日（含）之前最近一根**已收盘**K线的 chg/量比/vs20日均量/封板近似。

    方案A：当日未收盘 bar 直接跳过（部分量不可信），回退到上一已收盘交易日。
    today/now_hm 缺省时视为历史回测（全部 bar 已收盘）。
    """
    from datetime import date as _d, datetime as _dt
    today = today or _d.today().isoformat()
    now_hm = now_hm or (_dt.now().hour, _dt.now().minute)
    idx = None
    for i, r in enumerate(kline):
        if r[0] <= signal_date and _is_closed_bar(r[0], today, now_hm):
            idx = i
        elif r[0] > signal_date:
            break
    if idx is None or idx == 0:
        return None
    try:
        c, pc = float(kline[idx][2]), float(kline[idx - 1][2])
        v, pv = float(kline[idx][5]), float(kline[idx - 1][5])
    except (ValueError, TypeError, IndexError):
        return None
    if not pc or not pv:
        return None
    chg = (c / pc - 1) * 100
    vr = v / pv
    prior = []
    for r in kline[max(0, idx - 20):idx]:
        try:
            prior.append(float(r[5]))
        except (ValueError, TypeError, IndexError):
            continue  # 脏数据行跳过，不让均量计算崩溃
    v20 = v / (sum(prior) / len(prior)) if prior else 0.0
    return chg, vr, v20, False  # 封板由涨幅阈值近似覆盖（>12/>7 已拦涨停）


def _suffix_for(code: str) -> str:
    if code.startswith(("60", "68")):
        return "SH"
    if code.startswith(("00", "30")):
        return "SZ"
    return "BJ"


def parse_targets(text: str) -> list[tuple[str, str]]:
    """解析 signal_targets → [(code, suffix)]。

    master 真机验证缺陷①：仓库实际三种写法——flow 风格 {code: 688072.SH,...}、
    block 风格 list[dict]（code: '301308'）、dict 梯队映射（'002851_麦格米特'）。
    主路径 yaml.safe_load（两种 YAML 风格天然支持）；正则仅兜底（yaml 损坏时）。
    """
    codes: list[str] = []
    try:
        import yaml
        fm = yaml.safe_load(text.split("---", 2)[1]) if text.startswith("---") else None
        st = fm.get("signal_targets") if isinstance(fm, dict) else None
        def _collect(obj):
            if isinstance(obj, dict):
                c = str(obj.get("code") or "").strip()
                m = re.match(r"^(\d{6})", c)
                if m:
                    codes.append(m.group(1))
                else:
                    for v in obj.values():
                        _collect(v)
            elif isinstance(obj, list):
                for v in obj:
                    _collect(v)
            elif isinstance(obj, str):
                for rx in (_CODE_NAME_RE, _CODE_PAREN_RE):
                    codes.extend(rx.findall(obj))
        _collect(st)
    except Exception:
        pass
    if not codes:
        # 兜底：yaml 损坏/非标准结构时全文正则（flow + 两种文本写法）
        codes = [m[0] for m in _TARGET_RE.findall(text)]
        codes += _CODE_NAME_RE.findall(text) + _CODE_PAREN_RE.findall(text)
    seen, out = set(), []
    for c in codes:
        if c not in seen and re.fullmatch(r"\d{6}", c):
            seen.add(c)
            out.append((c, _suffix_for(c)))
    return out


def _is_closed_bar(bar_date: str, today: str, now_hm: tuple[int, int]) -> bool:
    """master 缺陷②（方案A）：只用已收盘 bar。

    当日 bar 在 15:00（收盘）前是部分量，v/pv 系统性偏低→误判 unreacted 放行，
    方向与防追高相反。当日未收盘 → 不用当日 bar（用上一已收盘交易日，
    信号日==今天时由 classify_signal 直接判 gray 等 T+1）。
    """
    if bar_date < today:
        return True
    return bar_date == today and now_hm >= (15, 0)


def classify_signal(text: str, *, fetch=None, now=None) -> str:
    """整份 Signal 的 T+0 三态；缺 date/targets/K线/取数异常 → gray（保守延迟）。

    信号日==今天且未收盘 → gray（当日量能不可信，等 T+1 裁决）。
    默认用进程内缓存的 _cached_fetch；多标的任一 reacting 短路早退。
    """
    from datetime import datetime as _dt
    fetch = fetch or _cached_fetch
    now = now or _dt.now()
    today = now.date().isoformat()
    dm = _DATE_RE.search(text)
    targets = parse_targets(text)
    if not dm or not targets:
        return "gray"
    signal_date = dm.group(1)
    if signal_date >= today and (now.hour, now.minute) < (15, 0):
        return "gray"  # 当日未收盘：不用部分量判 unreacted，交 T+1
    verdicts = []
    for code, suffix in targets:
        try:
            ks = fetch(tencent_code(code, suffix))
        except Exception:
            ks = None
        m = _metrics_for_date(ks, signal_date, today=today, now_hm=(now.hour, now.minute)) if ks else None
        if m is None:
            verdicts.append("gray")
            continue
        chg, vr, v20, sealed = m
        verdict = classify_t0(chg, vr, v20, sealed, board_limit(code))
        if verdict == "reacting":
            return "reacting"
        verdicts.append(verdict)
    if "gray" in verdicts:
        return "gray"
    return "unreacted"


def is_tweet_sourced(text: str) -> bool:
    """frontmatter 的 sources 段含 x.com/twitter.com 链接才算推文类来源。"""
    head = text.split("---", 2)[1] if text.startswith("---") and text.count("---") >= 2 else text
    return bool(_TWEET_SOURCE_RE.search(head))


def ensure_price_status(signal_path: Path, *, fetch=None) -> str | None:
    """推送闸判定前调用：推文类且缺字段 → 计算写入 price_status + fact_status。

    返回写入/已有的 price_status；非推文来源返回 None（不写字段，保持原行为）。
    幂等：已有 price_status 不覆盖（T+1 裁决器的改写优先）。
    """
    text = signal_path.read_text(encoding="utf-8")
    if not is_tweet_sourced(text):
        return None
    existing = re.search(r"^\s*price_status:\s*['\"]?([a-z_]+)", text, re.MULTILINE)
    if existing:
        return existing.group(1)
    verdict = classify_signal(text, fetch=fetch)
    if not text.startswith("---"):
        return None
    insert = f"price_status: {verdict}\nfact_status: unverified\n"
    if "fact_status:" in text.split("---", 2)[1]:
        insert = f"price_status: {verdict}\n"
    parts = text.split("---", 2)
    new_text = "---" + parts[1].rstrip("\n") + "\n" + insert + "---" + parts[2]
    signal_path.write_text(new_text, encoding="utf-8")
    return verdict