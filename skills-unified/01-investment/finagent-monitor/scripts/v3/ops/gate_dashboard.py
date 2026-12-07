#!/usr/bin/env python3
"""闸门仪表盘 + 积压清理（item#81 第三阶段）。

仪表盘：读 content_assessments.gate_checklist 聚合卡点分布、通过率、retry 原因、
核验源健康、队列水位；输出 JSON + Markdown 到 FINAGENT_REPORT_DIR。只读评估库。

积压清理（--expire-backlog 显式开启才写）：
  规则（2026-12-03 与 owner 对齐的诚实丢弃原则）：
  - pending 且内容年龄 >7 天 且从未有 content_assessments → status='expired_unassessed'
    （承认处理不完，不装死；last_error 记录规则版本）
  - retry 且 attempts>=5 且年龄 >7 天 → status='expired_unassessed'（重试无望）
  - 不动 complete/rejected；不动 ≤7 天内容；不动已有评估的行
  - 干跑默认：--apply 才写库；写前打印将影响的行数分布
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

DB = Path(os.environ.get("FINAGENT_DB_PATH", str(Path.home() / ".finagent" / "finagent_monitor_v3.db")))
REPORT_DIR = Path(os.environ.get("FINAGENT_REPORT_DIR", str(Path.home() / ".finagent" / "reports")))
EXPIRE_RULE = "backlog_policy_v1_20261203: pending>7d无评估 或 retry>=5次>7d → expired_unassessed"
ABS_PATH_RE = re.compile(r"(?:/Users/|/home/)\S+")


def sanitize(obj):
    """IQ4 脱敏：递归剥离键名 db 和字符串中的本机绝对路径。"""
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items() if k != "db"}
    if isinstance(obj, list):
        return [sanitize(v) for v in obj]
    if isinstance(obj, str):
        return ABS_PATH_RE.sub("[redacted]", obj)
    return obj


def assert_no_abs_paths(obj, path="$") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert_no_abs_paths(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            assert_no_abs_paths(v, f"{path}[{i}]")
    elif isinstance(obj, str) and ABS_PATH_RE.search(obj):
        raise ValueError(f"absolute path leaked at {path}")


def load_cleanup_record(receipts_dir: Path | None) -> dict | None:
    """最近一次真实清理完成记录（backlog_cleanup.applied=true），用于清理前水位。"""
    if not receipts_dir or not receipts_dir.is_dir():
        return None
    best = None
    for f in sorted(receipts_dir.glob("gate-dashboard-*.json")):
        try:
            d = json.loads(f.read_text())
        except (ValueError, OSError):
            continue
        cl = d.get("backlog_cleanup") or {}
        if cl.get("applied") and (best is None or str(d.get("generated_at")) > str(best[1].get("generated_at"))):
            best = (f, d)
    if best is None:
        return None
    f, d = best
    cl = d.get("backlog_cleanup") or {}
    return {"queue": d.get("queue") or [], "recorded_at": d.get("generated_at"),
            "cleanup": {k: cl.get(k) for k in ("rule", "applied", "changed")}, "source": f.name}


def write_snapshot(d: dict, snapshot_path: Path, receipts_dir: Path | None) -> dict:
    """IQ4 每日闸门快照：只读复采当前队列 + 清理前水位，脱敏后原子写 latest.json。
    失败不覆盖已有快照（保留上次有效值）。"""
    conn = connect(write=False)
    try:
        current = {r["status"]: r["c"] for r in conn.execute(
            "SELECT status, count(*) c FROM finagent_research_queue GROUP BY status")}
        # backlog_age 仅含 raw_event 关联行；孤儿行（无 raw_event）被内联 JOIN 丢弃，需标注差额
        backlog_age_sum = sum(r["c"] for r in conn.execute(
            "SELECT count(*) c FROM finagent_research_queue q JOIN raw_events e ON e.id=q.raw_event_id "
            "WHERE q.status IN ('pending','retry')"))
        orphan = conn.execute(
            "SELECT status, count(*) c FROM finagent_research_queue q "
            "WHERE q.status IN ('pending','retry') AND NOT EXISTS "
            "(SELECT 1 FROM raw_events e WHERE e.id=q.raw_event_id) GROUP BY status").fetchall()
    finally:
        conn.close()
    orphan_map = {r["status"]: r["c"] for r in orphan}
    snap = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "watermarks": {
            "pre_cleanup": load_cleanup_record(receipts_dir) or {"queue": [], "note": "无可用清理完成记录"},
            "post_cleanup_current": {"queue": current, "collected_at": datetime.now(timezone.utc).isoformat()},
        },
        "backlog_age_scope": {
            "note": "backlog_age 仅统计 raw_event 可关联的 pending/retry 行（INNER JOIN）；无 raw_event 的孤儿行不计入",
            "backlog_age_sum": backlog_age_sum,
            "orphan_rows": orphan_map,
            "coverage": {k: {"queue": current.get(k, 0), "orphan": orphan_map.get(k, 0),
                             "counted": current.get(k, 0) - orphan_map.get(k, 0)} for k in ("pending", "retry")},
        },
        "gate_24h": d["gate_24h"], "gate_7d": d["gate_7d"],
        "checklist_fail_7d": d["checklist_fail_7d"], "retry_reasons_7d": d["retry_reasons_7d"],
        "verify_health": d["verify_health"], "backlog_age": d["backlog_age"],
    }
    snap = sanitize(snap)
    assert_no_abs_paths(snap)
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = snapshot_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(snap, ensure_ascii=False, indent=2))
    tmp.replace(snapshot_path)
    return snap


def connect(write: bool = False) -> sqlite3.Connection:
    conn = sqlite3.connect(DB.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro"), uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def dashboard(conn: sqlite3.Connection) -> dict:
    out: dict = {"generated_at": datetime.now(timezone.utc).isoformat(), "db": str(DB)}
    # 1) 队列水位
    out["queue"] = [dict(r) for r in conn.execute(
        "SELECT status, count(*) c FROM finagent_research_queue GROUP BY status ORDER BY c DESC")]
    # 2) 近24h/7d 评估通过率与 gate 分布
    for label, hours in (("24h", 24), ("7d", 168)):
        rows = conn.execute(
            """SELECT json_extract(assessment_json,'$.gate') gate, count(*) c
               FROM content_assessments WHERE updated_at >= datetime('now', ?)
               GROUP BY gate""", (f"-{hours} hours",)).fetchall()
        dist = {r["gate"] or "null": r["c"] for r in rows}
        total = sum(dist.values())
        out[f"gate_{label}"] = {"dist": dist, "total": total,
                                "accepted_rate": round(dist.get("accepted", 0) / total, 4) if total else None}
    # 3) gate_checklist 卡点分布（近7d，pending 行哪项标准最常失败）
    fails: Counter = Counter()
    n_cl = 0
    for r in conn.execute(
            """SELECT assessment_json FROM content_assessments
               WHERE updated_at >= datetime('now','-168 hours')
                 AND json_extract(assessment_json,'$.gate')='pending'
                 AND json_extract(assessment_json,'$.gate_checklist') IS NOT NULL"""):
        try:
            cl = json.loads(r[0]).get("gate_checklist") or {}
        except (ValueError, TypeError):
            continue
        n_cl += 1
        for key in ("purpose_research", "source_complete", "traceable_source", "published_tz",
                    "has_entities", "criteria_complete", "criteria_distinct_ok", "risk_boundary", "method_cue"):
            if cl.get(key) is False:
                fails[key] += 1
    out["checklist_fail_7d"] = {"samples": n_cl, "fails": dict(fails.most_common())}
    # 4) retry 原因 top
    out["retry_reasons_7d"] = [dict(r) for r in conn.execute(
        """SELECT substr(last_error,1,60) reason, count(*) c FROM finagent_research_queue
           WHERE status='retry' AND updated_at >= datetime('now','-168 hours')
           GROUP BY reason ORDER BY c DESC LIMIT 8""")]
    # 5) 核验源健康（最近一次 verify 日志行）
    log = Path(os.environ.get("FINAGENT_LOG_DIR", str(Path.home() / ".finagent" / "logs"))) / "invest-analyzer.log"
    health = {"log_available": log.is_file()}
    if log.is_file():
        lines = [l for l in log.read_text(errors="replace").splitlines()
                 if "VERIFY_DONE" in l or "VERIFY_FAILED" in l or "ANALYZE_DONE" in l]
        health["last_verify"] = lines[-1] if lines else None
        health["verify_failed_recent"] = sum("VERIFY_FAILED" in l for l in lines[-8:])
        # accepted 连续为0班数
        streak = 0
        for l in reversed([x for x in lines if "ANALYZE_DONE" in x]):
            if "accepted=0" in l:
                streak += 1
            else:
                break
        health["accepted_zero_streak"] = streak
    out["verify_health"] = health
    # 6) 积压年龄结构
    out["backlog_age"] = [dict(r) for r in conn.execute(
        """SELECT CASE WHEN julianday('now')-julianday(e.created_at)<=7 THEN '<=7d' ELSE '>7d' END age,
                  q.status, count(*) c
           FROM finagent_research_queue q JOIN raw_events e ON e.id=q.raw_event_id
           WHERE q.status IN ('pending','retry') GROUP BY age, q.status""")]
    return out


def expire_backlog(conn: sqlite3.Connection, apply: bool) -> dict:
    plan = [dict(r) for r in conn.execute(
        """SELECT q.status, count(*) c FROM finagent_research_queue q
           JOIN raw_events e ON e.id=q.raw_event_id
           LEFT JOIN content_assessments ca ON ca.raw_event_id=q.raw_event_id
           WHERE julianday('now')-julianday(e.created_at)>7 AND (
                 (q.status='pending' AND ca.raw_event_id IS NULL)
                 OR (q.status='retry' AND q.attempts>=5))
           GROUP BY q.status""")]
    result = {"rule": EXPIRE_RULE, "plan": plan, "applied": apply, "changed": 0}
    if apply and plan:
        cur = conn.execute(
            """UPDATE finagent_research_queue SET status='expired_unassessed',
                   last_error=?, updated_at=CURRENT_TIMESTAMP
               WHERE raw_event_id IN (
                 SELECT q.raw_event_id FROM finagent_research_queue q
                 JOIN raw_events e ON e.id=q.raw_event_id
                 LEFT JOIN content_assessments ca ON ca.raw_event_id=q.raw_event_id
                 WHERE julianday('now')-julianday(e.created_at)>7 AND (
                       (q.status='pending' AND ca.raw_event_id IS NULL)
                       OR (q.status='retry' AND q.attempts>=5)))""", (EXPIRE_RULE,))
        conn.commit()
        result["changed"] = cur.rowcount
    return result


def render_md(d: dict) -> str:
    lines = [f"# finagent 闸门仪表盘 {d['generated_at'][:16]}", ""]
    lines.append("## 队列水位")
    lines += [f"- {r['status']}: {r['c']}" for r in d["queue"]]
    for label in ("24h", "7d"):
        g = d[f"gate_{label}"]
        lines.append(f"## 近{label}评估：{g['total']} 条，accepted率 {g['accepted_rate']}")
        lines.append(f"- {g['dist']}")
    cl = d["checklist_fail_7d"]
    lines.append(f"## 闸门卡点（近7d pending 带清单 {cl['samples']} 条）")
    lines += [f"- {k}: {v}" for k, v in cl["fails"].items()] or ["- 无带清单样本（旧评估无 gate_checklist）"]
    lines.append("## retry 原因 top")
    lines += [f"- {r['c']}× {r['reason']}" for r in d["retry_reasons_7d"]]
    h = d["verify_health"]
    lines.append(f"## 核验健康：accepted连续0班数={h.get('accepted_zero_streak')}，近8班VERIFY_FAILED={h.get('verify_failed_recent')}")
    lines.append(f"- {h.get('last_verify')}")
    lines.append("## 积压年龄")
    lines += [f"- {r['age']} {r['status']}: {r['c']}" for r in d["backlog_age"]]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--expire-backlog", action="store_true", help="执行积压清理计划（默认干跑）")
    ap.add_argument("--apply", action="store_true", help="与 --expire-backlog 连用才写库")
    ap.add_argument("--snapshot", metavar="PATH", help="写脱敏每日快照 JSON（IQ4 gate-dashboard-latest）")
    ap.add_argument("--cleanup-receipts-dir", metavar="DIR", help="清理收据目录（找最近 backlog_cleanup.applied 记录）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    write = args.expire_backlog and args.apply
    conn = connect(write=write)
    try:
        d = dashboard(conn)
        if args.expire_backlog:
            d["backlog_cleanup"] = expire_backlog(conn, apply=args.apply)
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d")
        (REPORT_DIR / f"gate-dashboard-{stamp}.json").write_text(json.dumps(d, ensure_ascii=False, indent=2))
        (REPORT_DIR / f"gate-dashboard-{stamp}.md").write_text(render_md(d))
        print(json.dumps(d, ensure_ascii=False, indent=2) if args.json else render_md(d))
        # 报警条件（供 Orca automation / launchd 消费）：accepted 连续≥8班为0 或 pending 水位>3000
        pending = next((r["c"] for r in d["queue"] if r["status"] == "pending"), 0)
        alerts = []
        if (d["verify_health"].get("accepted_zero_streak") or 0) >= 8:
            alerts.append("accepted连续≥8班为0")
        if pending > 3000:
            alerts.append(f"pending水位{pending}>3000")
        if alerts:
            d["alerts"] = alerts
            (REPORT_DIR / f"gate-dashboard-{stamp}.json").write_text(json.dumps(d, ensure_ascii=False, indent=2))
            if not args.json:
                print("ALERT: " + "; ".join(alerts))
        if args.snapshot:
            snap = write_snapshot(d, Path(args.snapshot), Path(args.cleanup_receipts_dir) if args.cleanup_receipts_dir else None)
            pending_cur = snap["watermarks"]["post_cleanup_current"]["queue"].get("pending")
            print(f"SNAPSHOT_WRITTEN {args.snapshot} pending_current={pending_cur}")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())