#!/usr/bin/env python3
"""Shared pure-stdlib constants and helpers for Event 4B counter-trend sector detection.

Zero imports from runtime_intraday_sentinel or runtime_counter_trend_radar so both
modules can import from here without cycles.
"""
from __future__ import annotations

import errno
import json
import math
import os
import re
import stat
import time
import unicodedata
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any, Callable

from runtime_regime_context import (
    DEFAULT_SECTOR_HEATMAP_URL,
    LOOPBACK_HOSTS,
    fetch_loopback_json,
    validate_loopback_base_url,
)

RED_LIGHT_GUARD_NOTE = "红灯防守期·仅作观察池锚定，禁追高开仓"

ENV_SECTOR_HEATMAP_BASE_URL = "SECTOR_HEATMAP_BASE_URL"
ENV_STOCK_BOARD_CACHE_DIR = "HEATMAP_STOCK_BOARD_CACHE_DIR"
BOARD_LEADERS_MAX_TIMEOUT_SEC = 1.5
BOARD_LEADERS_LIMIT = 3
BOARD_LEADERS_BATCH_SIZE = 50
BOARD_LEADERS_MAX_BATCHES = 3
BOARD_LEADERS_PER_BATCH_TIMEOUT_SEC = 0.8
MEMBERSHIP_INDEX_MAX_BYTES = 16 * 1024 * 1024
_BOARD_CODE_RE = re.compile(r"^[0-9]{6}\.(?:SH|SZ|BJ|TI)$")
_STD_ASHARE_CODE_RE = re.compile(r"^(\d{6})\.(SH|SZ|BJ)$")
_PREFIX_ASHARE_CODE_RE = re.compile(r"^(SH|SZ|BJ)(\d{6})$")
_BARE_ASHARE_CODE_RE = re.compile(r"^(\d{6})$")
_PURE_CODE_NAME_RE = re.compile(r"^(?:SH|SZ|BJ)?\d{6}(?:\.(?:SH|SZ|BJ))?$", re.IGNORECASE)
_TRAILING_CODE_PAREN_RE = re.compile(r"\s*[\(（]\s*(?:SH|SZ|BJ)?\d{6}(?:\.(?:SH|SZ|BJ))?\s*[\)）]\s*$", re.IGNORECASE)
_ST_PT_PREFIX_RE = re.compile(r"^(?:XD|XR|DR)?(?:S?\*?ST|PT)")
_SH_PREFIXES = ("60", "68", "90", "50", "51", "52", "56", "58")
_SZ_PREFIXES = ("00", "12", "15", "16", "18", "20", "30")
_BJ_PREFIXES = ("43", "83", "87", "92")
_WS_COLLAPSE_RE = re.compile(r"\s+")
_VALID_LEADER_STATUSES = frozenset({"valid", "ok"})
_FALLBACK_ROTATION_STATUSES = frozenset({404, 424, 503})

# Single source of truth reused by runtime_counter_trend_radar.DEFAULT_THEME_KEYWORDS
# and refined (broad generic tokens excluded) inside COUNTER_TREND_SYNONYM_MAP.
SHARED_THEME_KEYWORDS: dict[str, list[str]] = {
    "商业航天": ["商业航天", "卫星互联网", "火箭"],
    "机器人": ["机器人", "人形机器人", "减速器"],
    "创新药": ["创新药", "CXO"],
    "半导体": ["半导体", "芯片", "光刻"],
    "算力": ["算力", "CPO", "光模块"],
    "低空经济": ["低空经济", "eVTOL", "低空"],
    "网络安全": ["网络安全", "数据安全", "网络空间安全"],
    "信创": ["信创", "国产操作系统", "信息技术应用创新"],
    "后量子密码": ["后量子密码", "后量子", "抗量子"],
}

# Broad tokens stripped when deriving 4B synonym keywords or filtering 4B base sector names.
OVERBROAD_SHARED_TOKENS: frozenset[str] = frozenset({
    "芯片", "光刻", "算力", "火箭", "低空", "机器人", "半导体", "组件", "GPU", "UPS", "出口管制",
})
_OVERBROAD_SHARED_TOKENS = OVERBROAD_SHARED_TOKENS


def _narrow_shared(theme: str, *extras: str) -> tuple[str, ...]:
    items = [kw for kw in SHARED_THEME_KEYWORDS.get(theme, []) if kw not in _OVERBROAD_SHARED_TOKENS]
    items.extend(extras)
    out: list[str] = []
    seen: set[str] = set()
    for word in items:
        cleaned = str(word or "").strip()
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key not in seen:
            seen.add(key)
            out.append(cleaned)
    return tuple(out)


# Exact defensive/safe-haven industry names excluded from channel 4B.
# Never use substring matching (e.g. "电力" would falsely block growth track "电力设备").
COUNTER_TREND_DEFENSIVE_EXACT_NAMES: frozenset[str] = frozenset({
    # 银行类
    "银行", "国有大型银行", "股份制银行", "城商行", "农商行",
    # 保险 / 电信公用 / 基建交运避险类
    "保险", "通信服务", "电信运营商",
    "公路铁路运输", "铁路运输", "高速公路",
    "港口航运", "港口", "航运", "机场航运", "机场",
    "电力", "火电", "水电", "热力", "新能源发电", "电能综合服务", "水务", "水务及水治理", "燃气",
    # 航空运输 / 煤炭焦炭 / 油气油服 / 贵金属避险类
    "航空运输", "煤炭开采加工", "煤炭开采", "焦炭加工",
    "油气开采及服务", "油气开采", "油服工程", "石油加工贸易", "石油加工", "油品石化贸易",
    "贵金属", "黄金",
    # 必选消费 / 农林牧渔 / 白色家电避险类
    "种植业", "种植业与林业", "粮食种植", "其他种植业", "农业综合",
    "农产品加工", "果蔬加工", "粮油加工", "其他农产品加工",
    "养殖业", "生猪养殖", "肉鸡养殖", "水产养殖", "其他养殖",
    "白酒", "啤酒", "其他酒类", "餐饮",
    "食品加工", "食品加工制造", "肉制品", "调味发酵品", "预加工食品", "休闲食品", "其他食品",
    "饮料乳品", "饮料制造", "软饮料", "乳品",
    "白色家电", "冰洗", "空调",
})

# Precise industry-to-catalyst synonym map (no broad generic terms like 组件/芯片/GPU/UPS/出口管制).
COUNTER_TREND_SYNONYM_MAP: dict[str, tuple[str, ...]] = {
    # 电池 / 锂电
    "电池化学品": (
        "动力电池", "电解液", "碳酸锂", "六氟磷酸锂", "锂电", "锂电池",
        "新能源车补贴", "新能源汽车补贴", "新能源车国补", "正极材料", "负极材料", "隔膜", "固态电池",
    ),
    "电池": (
        "动力电池", "储能电池", "固态电池", "锂电池", "锂电", "电解液",
        "碳酸锂", "新能源车补贴", "新能源汽车补贴", "新能源车国补",
    ),
    "锂电池": (
        "动力电池", "锂电", "固态电池", "电解液", "碳酸锂",
        "新能源车补贴", "新能源汽车补贴", "新能源车国补",
    ),
    "锂电专用设备": ("锂电设备", "动力电池", "固态电池", "锂电池", "涂布机", "叠片机"),
    "能源金属": ("碳酸锂", "锂矿", "氢氧化锂", "盐湖提锂", "动力电池", "钴价", "镍价"),
    "锂": ("碳酸锂", "锂矿", "氢氧化锂", "盐湖提锂", "锂辉石"),
    # 半导体 / 芯片细分
    "半导体": _narrow_shared("半导体", "晶圆代工", "光刻机", "存储芯片", "HBM", "算力芯片", "先进封装", "半导体设备"),
    "半导体设备": ("光刻机", "刻蚀机", "薄膜沉积", "晶圆厂扩产", "国产芯片设备"),
    "半导体材料": ("光刻胶", "电子特气", "半导体硅片", "抛光液", "CMP", "掩膜版"),
    "数字芯片设计": ("算力芯片", "AI芯片", "ASIC", "SoC", "存储芯片", "国产芯片"),
    "模拟芯片设计": ("模拟芯片", "电源管理芯片", "车规芯片", "射频芯片"),
    "集成电路制造": ("晶圆代工", "晶圆厂", "先进制程", "光刻机", "芯片制造"),
    "集成电路封测": ("先进封装", "CoWoS", "HBM", "Chiplet", "封测"),
    # 通信设备 / 光模块 / 交换机 / PCB
    "通信设备": _narrow_shared("算力", "800G", "1.6T", "交换机", "光通信", "算力网络", "卫星通信"),
    "通信网络设备及器件": _narrow_shared("算力", "800G", "1.6T", "交换机", "路由器", "光通信", "光芯片"),
    "通信线缆及配套": ("高速铜缆", "铜连接", "光纤光缆", "海缆", "空芯光纤"),
    "印制电路板": ("PCB", "覆铜板", "CCL", "AI服务器板", "高频高速板", "IC载板"),
    # 网安 / 信创 / 软件
    "软件开发": _narrow_shared("信创", "鸿蒙", "网络安全", "AI应用", "大模型应用", "国产软件", "工业软件"),
    "IT服务": _narrow_shared("信创", "算力租赁", "政务云", "智算中心", "网络安全", "数据要素"),
    "计算机设备": _narrow_shared("信创", "AI服务器", "液冷服务器", "国产服务器", "算力服务器"),
    "垂直应用软件": _narrow_shared("信创", "工业软件", "EDA", "医疗IT", "金融IT", "AI应用"),
    "横向通用软件": _narrow_shared("信创", "数据库", "中间件", "办公软件", "网络安全"),
    "网络安全": _narrow_shared("网络安全", "信息安全", "信创", "密码安全"),
    # 光伏 / 储能
    "光伏设备": ("光伏组件", "光伏电池", "多晶硅", "光伏硅料", "光伏硅片", "光伏逆变器", "TOPCon", "BC电池", "钙钛矿", "储能"),
    "光伏电池组件": ("光伏组件", "光伏电池", "TOPCon", "BC电池", "HJT", "钙钛矿"),
    "逆变器": ("光伏逆变器", "储能逆变器", "户储", "大储", "微逆", "PCS"),
    "硅料硅片": ("多晶硅", "光伏硅料", "光伏硅片", "光伏涨价", "光伏限产"),
    "光伏辅材": ("光伏玻璃", "光伏胶膜", "光伏银浆", "光伏焊带", "金刚线"),
    "其他电源设备": ("储能", "HVDC", "柴发", "服务器电源", "AIDC电源"),
    # 风电
    "风电设备": ("海上风电", "海风", "陆风", "风电招标", "风机招标", "风电装机"),
    "风电整机": ("海上风电", "海风", "风电招标", "风机招标", "风电整机"),
    "风电零部件": ("风电轴承", "风电叶片", "风电铸件", "海上风电", "海缆", "塔筒"),
    # 电网 / 特高压
    "电网设备": ("特高压", "智能电网", "变压器", "电网投资", "配电网", "虚拟电厂", "电力设备出海"),
    "电力设备": ("特高压", "智能电网", "变压器", "电网投资", "动力电池", "储能电池", "光伏组件", "海上风电"),
    "输变电设备": ("特高压", "变压器", "开关设备", "换流阀", "电网投资"),
    "电气自控设备": ("电网自动化", "继电保护", "智能电表", "虚拟电厂", "工控设备"),
    # 稀土 / 永磁 / 小金属 / 工业金属
    "稀土": ("稀土永磁", "钕铁硼", "稀土配额", "稀土指标", "氧化镨钕", "稀土涨价", "稀土出口管制"),
    "磁性材料": ("稀土永磁", "钕铁硼", "磁材", "氧化镨钕", "人形机器人磁材"),
    "小金属": ("稀土配额", "钨价", "钼价", "锑价", "锗价", "小金属出口管制", "战略小金属"),
    "工业金属": ("铜价", "铝价", "电解铝", "铜矿", "氧化铝", "LME铜"),
    "铜": ("铜价", "铜矿", "电解铜", "LME铜"),
    "铝": ("铝价", "电解铝", "氧化铝"),
    "钨": ("钨价", "黑钨精矿", "仲钨酸铵"),
    "钼": ("钼价", "钼精矿"),
    "钴": ("钴价", "电解钴"),
    "镍": ("镍价", "红土镍矿"),
    # 机器人 / 减速器
    "机器人": _narrow_shared("机器人", "具身智能", "谐波减速器", "行星滚柱丝杠", "灵巧手", "伺服电机", "Optimus", "宇树"),
    "自动化设备": _narrow_shared("机器人", "丝杠", "伺服电机", "具身智能", "工控自动化"),
    "电机": ("空心杯电机", "无框力矩电机", "伺服电机", "人形机器人电机", "驱动电机"),
    "通用设备": ("谐波减速器", "行星滚柱丝杠", "人形机器人", "工业母机"),
    # 军工 / 商业航天 / 低空经济
    "军工装备": _narrow_shared("商业航天", "低空经济", "国防预算", "军贸", "军用无人机", "导弹", "航发"),
    "军工电子": _narrow_shared("商业航天", "军工信息化", "相控阵雷达", "红外探测", "北斗导航"),
    "航天装备": _narrow_shared("商业航天", "可回收火箭", "低轨卫星", "星网", "千帆星座", "航天发射"),
    "航空装备": _narrow_shared("低空经济", "C919", "大飞机", "航发", "军机"),
    "航海装备": ("造船订单", "船舶订单", "海工装备", "军舰"),
    # 医药 / 创新药
    "化学制药": _narrow_shared("创新药", "ADC", "GLP-1", "减肥药", "医保谈判", "出海授权", "BD交易", "集采优化"),
    "生物制品": _narrow_shared("创新药", "生物药", "ADC", "双抗", "细胞治疗", "CAR-T", "疫苗", "血制品"),
    "医疗研发外包": _narrow_shared("创新药", "CRO", "CDMO", "生物安全法案"),
    "医疗器械": ("医疗设备更新", "手术机器人", "脑机接口", "IVD", "高端医疗器械"),
    "中药": ("中成药", "中药创新药", "基药目录", "中药涨价"),
}

# Same-chain 881 L2 / 884 L3 / concept cooldown buckets (180m shared lock).
SECTOR_CHAIN_BUCKETS: dict[str, tuple[str, ...]] = {
    "battery_lithium": (
        "881281.TI", "884309.TI", "884310.TI", "884311.TI", "884312.TI", "881267.TI", "884286.TI",
        "电池", "锂电池", "电池化学品", "锂电专用设备", "其他电池", "能源金属", "锂", "固态电池",
    ),
    "semiconductor": (
        "881121.TI", "884229.TI", "884091.TI", "884287.TI", "884288.TI", "884227.TI", "884228.TI", "884090.TI",
        "半导体", "半导体设备", "半导体材料", "数字芯片设计", "模拟芯片设计", "集成电路制造", "集成电路封测", "分立器件",
    ),
    "optical_telecom": (
        "881129.TI", "884262.TI", "884263.TI", "884264.TI", "884265.TI", "884092.TI",
        "通信设备", "通信网络设备及器件", "通信线缆及配套", "通信终端及配件", "其他通信设备", "印制电路板",
        "共封装光学(CPO)", "共封装光学", "CPO",
    ),
    "photovoltaic": (
        "881279.TI", "884302.TI", "884303.TI", "884304.TI", "884305.TI", "884306.TI",
        "光伏设备", "硅料硅片", "光伏电池组件", "逆变器", "光伏辅材", "光伏加工设备",
    ),
    "wind_power": (
        "881280.TI", "884307.TI", "884308.TI",
        "风电设备", "风电整机", "风电零部件",
    ),
    "power_grid": (
        "881278.TI", "884088.TI", "884086.TI", "881282.TI",
        "电网设备", "输变电设备", "电气自控设备", "其他电源设备", "电力设备",
    ),
    "rare_earth_minor_metals": (
        "884215.TI", "884057.TI", "881170.TI", "884186.TI",
        "稀土", "稀土永磁", "磁性材料", "小金属", "其他小金属",
    ),
    "robotics_automation": (
        "884218.TI", "881171.TI", "884221.TI", "884219.TI", "881277.TI",
        "机器人", "自动化设备", "其他自动化设备", "工控设备", "电机", "人形机器人",
    ),
    "defense_aerospace": (
        "881166.TI", "881276.TI", "884180.TI", "884181.TI", "884182.TI", "884183.TI",
        "军工装备", "军工电子", "航天装备", "航空装备", "地面兵装", "航海装备", "商业航天",
    ),
    "pharma_innovative": (
        "881140.TI", "884144.TI", "884143.TI", "881142.TI", "884240.TI", "884244.TI", "881144.TI",
        "化学制药", "化学制剂", "原料药", "生物制品", "其他生物制品", "医疗研发外包", "医疗器械", "创新药",
    ),
    "software_security": (
        "881272.TI", "884295.TI", "884296.TI", "881271.TI",
        "软件开发", "垂直应用软件", "横向通用软件", "IT服务", "网络安全", "数据安全", "信创",
    ),
}

_CHAIN_LOOKUP: dict[str, str] = {}
for _bucket, _members in SECTOR_CHAIN_BUCKETS.items():
    for _member in _members:
        _CHAIN_LOOKUP[_member.strip().upper()] = _bucket
        _CHAIN_LOOKUP[_member.strip()] = _bucket


def _strip_sector_suffix(name: str) -> str:
    return re.sub(r"(?:概念|板块)+$", "", str(name or "").strip()).strip()


def is_counter_trend_defensive_name(name: str) -> bool:
    """Return True iff name matches an exact defensive/safe-haven industry name."""
    text = str(name or "").strip()
    if not text:
        return True
    if text in COUNTER_TREND_DEFENSIVE_EXACT_NAMES:
        return True
    stripped = _strip_sector_suffix(text)
    if stripped and stripped in COUNTER_TREND_DEFENSIVE_EXACT_NAMES:
        return True
    return False


def sector_chain_cooldown_key(name: str, code: str = "") -> str | None:
    """Return shared 180m chain cooldown key (sector_chain:<bucket>) for 881/884 siblings."""
    norm_code = str(code or "").strip().upper()
    if norm_code and norm_code in _CHAIN_LOOKUP:
        return f"sector_chain:{_CHAIN_LOOKUP[norm_code]}"
    raw_name = str(name or "").strip()
    if raw_name and raw_name in _CHAIN_LOOKUP:
        return f"sector_chain:{_CHAIN_LOOKUP[raw_name]}"
    stripped = _strip_sector_suffix(raw_name)
    if stripped and stripped in _CHAIN_LOOKUP:
        return f"sector_chain:{_CHAIN_LOOKUP[stripped]}"
    return None


def _resolve_loopback_origin(base_url: str | None = None) -> str | None:
    raw = str(base_url if base_url is not None else os.environ.get(ENV_SECTOR_HEATMAP_BASE_URL) or DEFAULT_SECTOR_HEATMAP_URL).strip()
    if not raw:
        return None
    try:
        validated = validate_loopback_base_url(raw)
        parsed = urllib.parse.urlsplit(validated)
    except RuntimeError:
        return None
    if parsed.hostname not in LOOPBACK_HOSTS or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc}"


def normalize_stock_code(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip().upper()
    if _STD_ASHARE_CODE_RE.fullmatch(text):
        return text
    if m := _PREFIX_ASHARE_CODE_RE.fullmatch(text):
        return f"{m.group(2)}.{m.group(1)}"
    if m := _BARE_ASHARE_CODE_RE.fullmatch(text):
        digits = m.group(1)
        for prefixes, suffix in ((_BJ_PREFIXES, "BJ"), (_SH_PREFIXES, "SH"), (_SZ_PREFIXES, "SZ")):
            if digits.startswith(prefixes):
                return f"{digits}.{suffix}"
    return None


def clean_stock_name(raw_name: Any, code: str = "") -> str:
    if not isinstance(raw_name, str):
        return ""
    text = _WS_COLLAPSE_RE.sub(" ", raw_name).strip()
    if not text:
        return ""
    while True:
        stripped = _TRAILING_CODE_PAREN_RE.sub("", text).strip()
        if stripped == text:
            break
        text = stripped
    text = text[:32].strip()
    if not text:
        return ""
    upper_text = text.upper()
    if code:
        upper_code = code.upper()
        if upper_text == upper_code or upper_text == upper_code.split(".", 1)[0]:
            return ""
    if _PURE_CODE_NAME_RE.fullmatch(upper_text):
        return ""
    return text


def _finite_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else None
    if isinstance(value, str) and value.strip():
        try:
            num = float(value.strip())
        except ValueError:
            return None
        return num if math.isfinite(num) else None
    return None


def is_st_delisting_or_pt_name(name: Any) -> bool:
    """Return True if stock name is empty, starts with ST/*ST/SST/S*ST/PT (optional XD/XR/DR), or contains 退."""
    if not isinstance(name, str):
        return True
    cleaned = _WS_COLLAPSE_RE.sub("", unicodedata.normalize("NFKC", name)).upper()
    if not cleaned:
        return True
    return bool(_ST_PT_PREFIX_RE.match(cleaned)) or ("退" in cleaned)


def _row_status_ok(row: dict[str, Any], allowed_statuses: frozenset[str] | None) -> bool:
    if allowed_statuses is not None:
        raw_status = row.get("status")
        return isinstance(raw_status, str) and raw_status.strip().lower() in allowed_statuses
    if "status" in row and row.get("status") is not None:
        raw_status = row.get("status")
        return isinstance(raw_status, str) and raw_status.strip().lower() in _VALID_LEADER_STATUSES
    return True


def select_board_top_leaders(
    rows: Any,
    *,
    limit: int = BOARD_LEADERS_LIMIT,
    allowed_statuses: frozenset[str] | None = None,
    privacy_checker: Callable[[Any], list[str]] | None = None,
) -> list[dict[str, Any]]:
    """Filter active non-ST A-share leaders (price>0, amount>0, chg>-100%) and sort by change_pct, amount desc."""
    if not isinstance(rows, list):
        return []
    cap = max(0, int(limit))
    if cap == 0:
        return []
    candidates: list[tuple[tuple[float, float, str], dict[str, Any]]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if not _row_status_ok(row, allowed_statuses):
            continue
        code = normalize_stock_code(row.get("symbol") or row.get("thscode") or row.get("code"))
        if not code:
            continue
        name = clean_stock_name(row.get("name"), code)
        if not name or is_st_delisting_or_pt_name(name):
            continue
        if privacy_checker is not None:
            try:
                if privacy_checker(name):
                    continue
            except Exception:
                continue
        chg = _finite_float(row.get("change_pct"))
        if chg is None or chg <= -100.0:
            continue
        price_val = _finite_float(row.get("price"))
        if price_val is None or price_val <= 0.0:
            continue
        amount_val = _finite_float(row.get("amount"))
        if amount_val is None or amount_val <= 0.0:
            continue
        candidates.append((
            (-chg, -amount_val, code),
            {
                "code": code,
                "name": name,
                "price": round(price_val, 4),
                "change_pct": round(chg, 4),
                "amount": amount_val,
                "role": "sector_leader",
            },
        ))
    candidates.sort(key=lambda item: item[0])
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for _, item in candidates:
        if item["code"] in seen:
            continue
        seen.add(item["code"])
        out.append(item)
        if len(out) >= cap:
            break
    return out


def format_top_leaders_line(
    top_leaders: Any,
    *,
    limit: int = BOARD_LEADERS_LIMIT,
    privacy_checker: Callable[[Any], list[str]] | None = None,
) -> str:
    """Format up to limit validated leader rows as '名称1(+X.X%)、名称2(+Y.Y%)、名称3(+Z.Z%)'."""
    if not isinstance(top_leaders, list):
        return ""
    cap = max(0, int(limit))
    parts: list[str] = []
    for item in top_leaders:
        if not isinstance(item, dict):
            continue
        if not _row_status_ok(item, None):
            continue
        code = normalize_stock_code(item.get("code") or item.get("symbol") or item.get("thscode")) or ""
        name = clean_stock_name(item.get("name"), code)
        if not name or is_st_delisting_or_pt_name(name):
            continue
        if privacy_checker is not None:
            try:
                if privacy_checker(name):
                    continue
            except Exception:
                continue
        if "price" in item and item.get("price") is not None:
            p_val = _finite_float(item.get("price"))
            if p_val is None or p_val <= 0.0:
                continue
        if "amount" in item and item.get("amount") is not None:
            a_val = _finite_float(item.get("amount"))
            if a_val is None or a_val <= 0.0:
                continue
        chg = _finite_float(item.get("change_pct"))
        if "change_pct" in item and item.get("change_pct") is not None and (chg is None or chg <= -100.0):
            continue
        parts.append(f"{name}({chg:+.1f}%)" if chg is not None else name)
        if len(parts) >= cap:
            break
    return "、".join(parts)


def resolve_membership_index_path(explicit_path: str | Path | None = None) -> Path:
    if explicit_path is not None:
        return Path(explicit_path).expanduser()
    override = (os.environ.get(ENV_STOCK_BOARD_CACHE_DIR) or "").strip()
    if override:
        return Path(override).expanduser() / "membership-index.json"
    xdg_cache = (os.environ.get("XDG_CACHE_HOME") or "").strip()
    base = Path(xdg_cache).expanduser() if xdg_cache else (Path.home() / ".cache")
    return base / "investrag" / "sector-heatmap" / "stock-boards" / "membership-index.json"


def _load_board_members_from_cache(
    board_code: str,
    *,
    universe: str | None = None,
    explicit_path: str | Path | None = None,
) -> list[tuple[str, str]]:
    """Read local membership-index.json safely (no symlink/FIFO, bounded size) for board members."""
    path = resolve_membership_index_path(explicit_path)
    if path.is_symlink():
        return []
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            return []
        return []
    try:
        with os.fdopen(fd, "rb") as fh:
            st = os.fstat(fh.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_size > MEMBERSHIP_INDEX_MAX_BYTES:
                return []
            raw_bytes = fh.read(MEMBERSHIP_INDEX_MAX_BYTES + 1)
    except OSError:
        return []
    if len(raw_bytes) > MEMBERSHIP_INDEX_MAX_BYTES:
        return []
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return []
    if not isinstance(data, dict) or not isinstance(data.get("rows"), dict):
        return []

    target_groups = ("concept",) if universe == "concept" else (("industry",) if universe == "industry" else ("concept", "industry"))
    matched: dict[str, str] = {}
    for raw_sym, entry in data["rows"].items():
        if not isinstance(entry, dict):
            continue
        code = normalize_stock_code(raw_sym)
        if not code:
            continue
        hit = False
        for grp in target_groups:
            items = entry.get(grp)
            if not isinstance(items, list):
                continue
            for board_item in items:
                if isinstance(board_item, dict) and str(board_item.get("code") or "").strip().upper() == board_code:
                    hit = True
                    break
            if hit:
                break
        if not hit:
            continue
        cached_name = clean_stock_name(entry.get("name"), code)
        if cached_name and is_st_delisting_or_pt_name(cached_name):
            continue
        matched[code] = cached_name
    return sorted(matched.items(), key=lambda pair: pair[0])


def _fetch_via_cache_and_batch(
    *,
    origin: str,
    board_code: str,
    universe: str | None,
    limit: int,
    deadline: float,
    fetcher: Callable[[str, float], Any],
    membership_index_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    members = _load_board_members_from_cache(
        board_code,
        universe=universe,
        explicit_path=membership_index_path,
    )
    if not members:
        return []
    max_members = BOARD_LEADERS_BATCH_SIZE * BOARD_LEADERS_MAX_BATCHES
    sliced = members[:max_members]
    collected_rows: list[dict[str, Any]] = []
    for start in range(0, len(sliced), BOARD_LEADERS_BATCH_SIZE):
        rem = deadline - time.monotonic()
        if rem <= 0.05:
            break
        batch = sliced[start : start + BOARD_LEADERS_BATCH_SIZE]
        batch_codes = [c for c, _ in batch]
        name_map = {c: nm for c, nm in batch if nm}
        url = f"{origin}/api/quotes/batch?codes={urllib.parse.quote(','.join(batch_codes), safe=',')}"
        batch_timeout = min(BOARD_LEADERS_PER_BATCH_TIMEOUT_SEC, rem)
        try:
            payload = fetcher(url, batch_timeout)
        except Exception:
            break
        if not isinstance(payload, dict):
            break
        http_status = payload.get("http_status")
        if http_status is not None and (isinstance(http_status, bool) or not isinstance(http_status, int) or http_status >= 400):
            break
        quotes = payload.get("quotes")
        if not isinstance(quotes, dict):
            break
        for c in batch_codes:
            q_row = quotes.get(c)
            if not isinstance(q_row, dict):
                continue
            merged = dict(q_row)
            merged.setdefault("code", c)
            if not clean_stock_name(merged.get("name"), c) and c in name_map:
                merged["name"] = name_map[c]
            collected_rows.append(merged)
    return select_board_top_leaders(collected_rows, limit=limit, allowed_statuses=frozenset({"ok"}))


def fetch_board_top_leaders(
    board_code: str,
    *,
    universe: str | None = None,
    limit: int = BOARD_LEADERS_LIMIT,
    base_url: str | None = None,
    timeout: float = BOARD_LEADERS_MAX_TIMEOUT_SEC,
    http_fetcher: Callable[[str, float], Any] | None = None,
    membership_index_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Fetch top non-ST leaders via /api/rotation/boards (industry) or membership-index.json + /api/quotes/batch (<=1.5s, fail-open)."""
    code = str(board_code or "").strip().upper()
    if not _BOARD_CODE_RE.fullmatch(code):
        return []
    cap = int(limit)
    if cap < 1:
        return []
    t_val = _finite_float(timeout)
    if t_val is None or t_val <= 0.0:
        return []
    eff_timeout = min(t_val, BOARD_LEADERS_MAX_TIMEOUT_SEC)
    origin = _resolve_loopback_origin(base_url)
    if origin is None:
        return []

    fetcher: Callable[[str, float], Any] = http_fetcher or (lambda u, t: fetch_loopback_json(u, timeout=t))
    quoted_code = urllib.parse.quote(code, safe=".")
    deadline = time.monotonic() + eff_timeout

    if universe == "industry":
        rot_url = f"{origin}/api/rotation/boards/{quoted_code}?window=15&universe=industry&sort=relative_strength&limit=100"
        should_fallback = False
        try:
            payload = fetcher(rot_url, min(eff_timeout, max(0.05, deadline - time.monotonic())))
            if isinstance(payload, dict):
                status = payload.get("http_status")
                if status is None or (not isinstance(status, bool) and isinstance(status, int) and status < 400):
                    leaders = select_board_top_leaders(
                        payload.get("rows"),
                        limit=cap,
                        allowed_statuses=frozenset({"valid"}),
                    )
                    if leaders:
                        return leaders
                    should_fallback = True
                elif status in _FALLBACK_ROTATION_STATUSES:
                    should_fallback = True
            else:
                return []
        except urllib.error.HTTPError as exc:
            if exc.code in _FALLBACK_ROTATION_STATUSES:
                should_fallback = True
            else:
                return []
        except Exception:
            return []
        if not should_fallback or (deadline - time.monotonic()) < 0.15:
            return []

    return _fetch_via_cache_and_batch(
        origin=origin,
        board_code=code,
        universe=universe,
        limit=cap,
        deadline=deadline,
        fetcher=fetcher,
        membership_index_path=membership_index_path,
    )


def render_sector_surge_card(
    event: dict[str, Any],
    *,
    privacy_checker: Callable[[Any], list[str]] | None = None,
) -> str:
    """Render concise local-chat summary card for Event 4A/4B sector alerts."""
    pl = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    channel = str(pl.get("trigger_channel") or "15m_concept_surge")
    channel_label = "4B 弱势抗压穿越" if channel == "counter_trend_alpha" else "4A 15m概念加速"
    name = str(pl.get("name") or "")
    code = str(pl.get("code") or "")
    universe = str(pl.get("universe") or "")
    catalyst_gate = str(pl.get("catalyst_gate") or "not_required")
    guard_note = pl.get("guard_note")
    red_guard = bool(pl.get("red_light_guard"))
    market_light = str(pl.get("market_light") or "yellow")

    lines: list[str] = []
    if red_guard and guard_note:
        lines.append(f"⚠️ {guard_note}")
    lines.append(f"【{channel_label}】{name} ({code}) | universe={universe} | trigger_channel={channel}")

    metrics: list[str] = []
    if pl.get("alpha_pct") is not None:
        metrics.append(f"超额 {pl['alpha_pct']:+.2f}pp")
    if pl.get("daily_change_pct") is not None:
        metrics.append(f"当日 {pl['daily_change_pct']:+.2f}%")
    if pl.get("benchmark_change_pct") is not None:
        metrics.append(f"全A {pl['benchmark_change_pct']:+.2f}%")
    if pl.get("amount_yi") is not None:
        thr = pl.get("min_amount_threshold_yi")
        metrics.append(f"成交 {pl['amount_yi']}亿" + (f"(门槛{thr}亿)" if thr is not None else ""))
    if metrics:
        lines.append(" · ".join(metrics))

    br = pl.get("breadth") if isinstance(pl.get("breadth"), dict) else None
    if br is not None and br.get("decliner_share_pct") is not None:
        vq = br.get("valid_quote_count")
        vq_txt = f" / 有效{vq}家" if vq is not None else ""
        lines.append(f"宽度：下跌占比 {br['decliner_share_pct']}%{vq_txt}")
    elif pl.get("breadth_unavailable"):
        lines.append("宽度：暂不可用")

    cat_count = pl.get("finagent_catalyst_count")
    cat_txt = f"催化门禁：{catalyst_gate} | 24h独立作者={cat_count if cat_count is not None else 'N/A'}"
    kws = pl.get("matched_keywords") or []
    verbs = pl.get("matched_hard_verbs") or []
    if kws:
        cat_txt += f" | 词={','.join(str(k) for k in kws[:5])}"
    if verbs:
        cat_txt += f" | 动词={','.join(str(v) for v in verbs[:5])}"
    lines.append(cat_txt)
    checker = privacy_checker
    if checker is None:
        try:
            from runtime_timeline_feed import scan_timeline_privacy as _scan_privacy
            checker = _scan_privacy
        except Exception:
            checker = None
    leaders_line = format_top_leaders_line(
        pl.get("top_leaders"),
        limit=BOARD_LEADERS_LIMIT,
        privacy_checker=checker,
    )
    if leaders_line:
        lines.append(f"核心领涨：{leaders_line}")
    lines.append(f"灯色：{market_light} | red_light_guard={str(red_guard).lower()} | 仅作观察锚定，不构成投资建议")
    return "\n".join(lines)
