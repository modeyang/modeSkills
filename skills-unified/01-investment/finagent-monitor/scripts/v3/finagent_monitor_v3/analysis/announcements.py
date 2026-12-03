"""巨潮资讯（cninfo）官方公告核验源——verified_primary 的第一个真实数据源。

背景（2026-12-03 item#81 三期）：verification.py 自注 verified_primary 结构性不可达
（基线1461行=0），因为只接了 X bookmarks（corroboration）与券商研报（research）。
本模块接巨潮公告查询接口，把 accepted 标的的近期公告导入 signal_evidence
（evidence_type='primary'），使推文主张可对公告原文核验。

接口实测（2026-12-03）：
- 股票→orgId 映射：http://www.cninfo.com.cn/new/data/szse_stock.json（6269只，含沪深京）
- 公告查询：POST http://www.cninfo.com.cn/new/hisAnnouncement/query
  stock 参数须为 "code,orgId"；column 按交易所 sse/szse/bse
- 公告PDF：http://static.cninfo.com.cn/{adjunctUrl}（官方域名，_is_official_url 已认 cninfo.com.cn）

只读外部接口；失败抛异常由调用方记 error，不阻断核验流水线。
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

from .verification import _upsert_evidence, ensure_evidence_schema, extract_claims, extract_entities

CNINFO_BASE = "https://www.cninfo.com.cn"
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (INVESTRAG verification; read-only)",
    "Content-Type": "application/x-www-form-urlencoded",
    "Referer": f"{CNINFO_BASE}/new/commonUrl?url=disclosure/list/notice",
}
_stock_map_cache: dict[str, dict] | None = None


def _column_for(code: str) -> str:
    if code.startswith(("60", "68")):
        return "sse"
    if code.startswith(("00", "30")):
        return "szse"
    return "bse"


def load_stock_map(timeout: int = 20) -> dict[str, dict]:
    """code → {orgId, zwjc}；进程内缓存。"""
    global _stock_map_cache
    if _stock_map_cache is not None:
        return _stock_map_cache
    req = urllib.request.Request(f"{CNINFO_BASE}/new/data/szse_stock.json", headers=_HEADERS)
    try:
        data = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"cninfo stock map fetch failed: {type(exc).__name__}: {exc}") from exc
    _stock_map_cache = {str(x["code"]): x for x in (data.get("stockList") or []) if x.get("code")}
    return _stock_map_cache


def fetch_announcements(code: str, days: int = 14, page_size: int = 30, timeout: int = 15) -> list[dict[str, Any]]:
    """单只股票近 N 天公告列表（含标题/PDF链接/时间）。未知代码返回空列表。"""
    smap = load_stock_map()
    info = smap.get(code)
    if not info:
        return []
    end = datetime.now(timezone(timedelta(hours=8))).date()
    start = end - timedelta(days=days)
    body = urllib.parse.urlencode({
        "pageNum": 1, "pageSize": page_size, "column": _column_for(code), "tabName": "fulltext",
        "stock": f"{code},{info['orgId']}", "searchkey": "", "secid": "", "plate": "",
        "category": "", "trade": "", "seDate": f"{start}~{end}",
        "sortName": "", "sortType": "", "isHLtitle": "true",
    }).encode()
    req = urllib.request.Request(f"{CNINFO_BASE}/new/hisAnnouncement/query", data=body, headers=_HEADERS)
    try:
        data = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"cninfo announcement query failed for {code}: {type(exc).__name__}: {exc}") from exc
    out = []
    for a in data.get("announcements") or []:
        ts = a.get("announcementTime")
        published = (datetime.fromtimestamp(ts / 1000, tz=timezone(timedelta(hours=8))).isoformat()
                     if isinstance(ts, (int, float)) else "")
        out.append({
            "id": str(a.get("announcementId") or ""),
            "code": str(a.get("secCode") or code),
            "name": str(a.get("secName") or info.get("zwjc") or ""),
            "title": str(a.get("announcementTitle") or "").replace("<em>", "").replace("</em>", ""),
            "url": f"https://static.cninfo.com.cn/{a.get('adjunctUrl')}" if a.get("adjunctUrl") else "",
            "published_at": published,
        })
    return out


def import_announcements(conn, codes: list[str], *, days: int = 14, sleep_s: float = 0.5) -> int:
    """把公告导入 signal_evidence（evidence_type='primary'）。

    body_excerpt 用标题（PDF 正文解析不在本期范围——标题已足以核验
    "解约/回购/中标/业绩"类主张的存在性；正文级核验为后续增量）。
    """
    ensure_evidence_schema(conn)
    imported = 0
    for code in dict.fromkeys(codes):
        for a in fetch_announcements(code, days=days):
            if not a["id"] or not a["published_at"] or not a["url"]:
                continue
            _upsert_evidence(
                conn,
                source="cninfo_announcement",
                source_id=a["id"],
                author_or_org=a["name"],
                source_url=a["url"],
                title=a["title"],
                body_excerpt=a["title"],
                entities=[a["name"], a["code"]],
                claims=extract_claims(a["title"]),
                evidence_type="primary",
                published_at=a["published_at"],
                raw_obj=a,
            )
            imported += 1
        if sleep_s:
            time.sleep(sleep_s)
    return imported