#!/usr/bin/env python3
"""Prefilter recent pending research items. Default is read-only dry-run."""
import argparse
import fcntl
import http.client
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DB = Path(os.environ.get("FINAGENT_DB_PATH", "~/.finagent/finagent_monitor_v3.db")).expanduser()
URL = "http://127.0.0.1:3425/v1/systemone"


FLASH_URL = "http://127.0.0.1:3425/v1/chat/completions"
FLASH_MODEL = "auto/qwen3.8-flash"
FLASH_MIN_CONFIDENCE = 0.7  # flash 自报置信度无区分度（实测模糊条目也报 0.60+），故阈值高于 jev 的 0.5


def _post(host, port, path, payload, timeout=30):
    client = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        client.request("POST", path, body=json.dumps(payload, ensure_ascii=False).encode(),
                       headers={"Authorization": "Bearer magpie", "Content-Type": "application/json"})
        response = client.getresponse()
        raw = response.read()
        if response.status != 200:
            raise urllib.error.HTTPError(path, response.status, response.reason, response.headers, None)
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("invalid gateway JSON") from exc
    finally:
        client.close()


def classify_jev(text):
    payload = {"model": "group/jev", "state": {"message": text[:6000]}, "questions": {"purpose": {
        "type": "choice", "instructions": "这条内容属于哪一类？research=产业/公司研究、commentary=观点评论、noise=噪音",
        "criteria": {"research": "有具体产业或公司的事实与数据", "commentary": "个人观点、情绪、泛泛而谈", "noise": "广告、闲聊、无信息量"}}}}
    answer = _post("127.0.0.1", 3425, "/v1/systemone", payload)["answers"]["purpose"]
    return _validated(answer["choice"], answer["confidence"])


def classify_flash(text):
    prompt = ("把下面文本分类为 research / commentary / noise 之一。"
              "research=有具体产业或公司的事实与数据；commentary=个人观点情绪泛泛而谈；noise=广告闲聊无信息量。"
              '只输出 JSON，形如 {"purpose":"research","confidence":0.8}\n文本：' + text[:4000])
    data = _post("127.0.0.1", 3425, "/v1/chat/completions",
                 {"model": FLASH_MODEL, "temperature": 0, "messages": [{"role": "user", "content": prompt}]})
    content = data["choices"][0]["message"]["content"]
    match = re.search(r"\{.*\}", content, re.S)
    if not match:
        raise ValueError("flash returned no JSON")
    obj = json.loads(match.group(0))
    return _validated(obj.get("purpose"), obj.get("confidence"))


def _validated(verdict, confidence):
    if verdict not in ("research", "commentary", "noise"):
        raise ValueError("invalid verdict")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        raise ValueError("invalid confidence")
    return verdict, float(confidence)


def classify(text):
    """主用 jev；仅当 jev 失败（402/5xx/超时/解析失败）才降级到 flash。返回 (verdict, confidence, backend)。"""
    try:
        verdict, confidence = classify_jev(text)
        return verdict, confidence, "jev"
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError, KeyError, TypeError):
        verdict, confidence = classify_flash(text)
        return verdict, confidence, "flash"


def body(raw, canonical):
    if canonical and canonical.strip():
        return canonical.strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("invalid source JSON") from exc
    if isinstance(data, dict):
        for key in ("text", "full_text", "fullText", "content", "body", "post_text"):
            if isinstance(data.get(key), str) and data[key].strip():
                return data[key].strip()
    raise ValueError("missing source text")


def run(db, days=2, limit=200, apply=False, min_confidence=0.5):
    if min_confidence < 0.5:
        raise ValueError("min_confidence cannot be below 0.5")
    if days < 1 or not 1 <= limit <= 200:
        raise ValueError("days must be positive and limit must be 1..200")
    started = time.monotonic()
    lock = None
    if apply:
        lock = db.with_suffix(db.suffix + ".prefilter.lock").open("a")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    conn = sqlite3.connect(db.resolve().as_uri() + ("?mode=rw" if apply else "?mode=ro"), uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    report = {"days": days, "limit": limit, "applied": apply, "processed": 0, "errors": 0,
              "verdict_distribution": {}, "confidence_distribution": {"<0.5": 0, "0.5-0.79": 0, "0.8-1.0": 0}, "backends": {"jev_ok": 0, "jev_failed": 0, "flash_used": 0, "flash_failed": 0}, "decisions": [], "stopped": ""}
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if apply:
            conn.execute("""CREATE TABLE IF NOT EXISTS prefilter_results (raw_event_id INTEGER PRIMARY KEY,
                verdict TEXT NOT NULL, confidence REAL, at TEXT NOT NULL, reason TEXT NOT NULL,
                backend TEXT)""")
            cols = {r[1] for r in conn.execute("PRAGMA table_info(prefilter_results)")}
            if "backend" not in cols:
                conn.execute("ALTER TABLE prefilter_results ADD COLUMN backend TEXT")
            conn.execute("""CREATE TABLE IF NOT EXISTS prefilter_daily_state (local_day TEXT PRIMARY KEY,
                reason TEXT NOT NULL, at TEXT NOT NULL)""")
            conn.commit()
            tables.add("prefilter_results")
        day = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
        if apply and conn.execute("SELECT 1 FROM prefilter_daily_state WHERE local_day=?", (day,)).fetchone():
            report["stopped"] = "daily quota limit previously reached"
            return report
        if "prefilter_results" in tables:
            sql = """SELECT q.raw_event_id,re.raw_json,np.canonical_text FROM finagent_research_queue q
                JOIN raw_events re ON re.id=q.raw_event_id LEFT JOIN normalized_posts np ON np.raw_event_id=re.id
                WHERE q.status='pending' AND julianday(re.created_at)>=julianday('now',?) AND NOT EXISTS
                (SELECT 1 FROM prefilter_results p WHERE p.raw_event_id=q.raw_event_id AND p.verdict!='prefilter_error')
                ORDER BY q.updated_at,q.raw_event_id LIMIT ?"""
        else:
            sql = """SELECT q.raw_event_id,re.raw_json,np.canonical_text FROM finagent_research_queue q
                JOIN raw_events re ON re.id=q.raw_event_id LEFT JOIN normalized_posts np ON np.raw_event_id=re.id
                WHERE q.status='pending' AND julianday(re.created_at)>=julianday('now',?)
                ORDER BY q.updated_at,q.raw_event_id LIMIT ?"""
        rows = conn.execute(sql, (f"-{days} days", limit)).fetchall()
        report["candidates"] = len(rows)
        for row in rows:
            if not apply:
                continue
            rid = row["raw_event_id"]
            try:
                verdict, confidence, backend = classify(body(row["raw_json"], row["canonical_text"]))
                threshold = FLASH_MIN_CONFIDENCE if backend == "flash" else 0.5
                reason = (f"预筛未定：{verdict} confidence={confidence} backend={backend}" if confidence < threshold else
                          f"预筛放行：research confidence={confidence} backend={backend}" if verdict == "research" else
                          f"prefilter archive: purpose={verdict} confidence={confidence} backend={backend}")
                with conn:
                    current = conn.execute("SELECT status FROM finagent_research_queue WHERE raw_event_id=?", (rid,)).fetchone()
                    if not current or current[0] != "pending":
                        continue
                    conn.execute("INSERT OR REPLACE INTO prefilter_results VALUES(?,?,?,CURRENT_TIMESTAMP,?,?)",
                                 (rid, verdict, confidence, reason, backend))
                    if confidence >= threshold and verdict != "research":
                        conn.execute("""UPDATE finagent_research_queue SET status='rejected',last_error=?,updated_at=CURRENT_TIMESTAMP
                                        WHERE raw_event_id=? AND status='pending'""", (reason, rid))
                report["processed"] += 1
                report["backends"]["flash_used" if backend == "flash" else "jev_ok"] += 1
                report["verdict_distribution"][verdict] = report["verdict_distribution"].get(verdict, 0) + 1
                bucket = "<0.5" if confidence < .5 else "0.5-0.79" if confidence < .8 else "0.8-1.0"
                report["confidence_distribution"][bucket] += 1
                report["decisions"].append({"raw_event_id": rid, "verdict": verdict, "confidence": confidence})
            except (OSError, ValueError, KeyError, TypeError) as exc:
                error = str(exc)[:500]
                # jev 失败但 flash 也失败（或异常本身来自 flash）时记为 flash_failed，便于区分
                report["backends"]["flash_failed" if "flash" in str(exc).lower() or "choices" in str(exc) else "jev_failed"] += 1
                with conn:
                    conn.execute("INSERT OR REPLACE INTO prefilter_results VALUES(?,'prefilter_error',NULL,CURRENT_TIMESTAMP,?,NULL)", (rid, error))
                report["errors"] += 1
                report["decisions"].append({"raw_event_id": rid, "verdict": "prefilter_error", "error": error})
                if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:
                    with conn:
                        conn.execute("INSERT OR REPLACE INTO prefilter_daily_state VALUES(?,?,CURRENT_TIMESTAMP)", (day, error))
                    report["stopped"] = "quota limit"
                    break
                if report["errors"] * 3 > report["errors"] + report["processed"]:
                    report["stopped"] = "failure rate exceeds one third"
                    break
        return report
    finally:
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
        conn.close()
        if lock:
            lock.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--days", type=int, default=2)
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--min-confidence", type=float, choices=[0.5], default=0.5,
                        help="仅 jev 生效；flash fallback 固定用 0.7")
    parser.add_argument("--db-path", type=Path, default=DB)
    args = parser.parse_args()
    try:
        result = run(args.db_path, args.days, args.limit, args.apply)
    except (OSError, sqlite3.Error, ValueError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["stopped"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
