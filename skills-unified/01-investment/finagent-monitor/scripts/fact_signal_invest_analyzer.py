#!/usr/bin/env python3
"""FinAgent 精选研究入库。默认只读预览；--apply 才更新缓存、队列和知识库。

研究实质决定候选资格，评分不授予写入权限。单一来源完成来源处理，
不自动升格正式知识或记忆；失败候选独立重试，不依赖全局ID游标。
"""
from __future__ import annotations

import argparse
from difflib import SequenceMatcher
import fcntl
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from contextlib import closing
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR / "v3"))
sys.path.insert(0, str(SCRIPT_DIR))
from finagent_monitor_v3.analysis import content  # noqa: E402  # pyright: ignore[reportMissingImports]
from finagent_monitor_v3.analysis.content_review import content_input  # noqa: E402  # pyright: ignore[reportMissingImports]
from finagent_monitor_v3.config import (  # noqa: E402  # pyright: ignore[reportMissingImports]
    DEFAULT_DATA_DIR,
    DEFAULT_DB_PATH,
    DEFAULT_WORKFLOW_DB_PATH,
)
from investrag_workflow_bridge import validate_step  # noqa: E402  # pyright: ignore[reportMissingImports]

DB_PATH = Path(os.environ.get("FINAGENT_DB_PATH", str(DEFAULT_DB_PATH))).expanduser()
INVESTRAG_BASE = Path(
    os.environ.get("INVESTRAG_ROOT", str(Path.home() / "INVESTRAG"))
).expanduser()
def _default_workflow_dir() -> Path:
    """harness 库默认路径：环境变量 > 现行 skills 安装位 > 旧 hermes 位（兼容）。

    2026-12-03：旧默认 ~/.hermes/... 已不存在，launchd 未设 FINAGENT_WORKFLOW_DIR，
    导致 accepted 候选全部卡在 'installed INVESTRAG harness library unavailable'。
    """
    env = os.environ.get("FINAGENT_WORKFLOW_DIR")
    if env:
        return Path(env).expanduser()
    for candidate in (Path.home() / ".agents/skills/investrag-workflow",
                      Path.home() / ".hermes/skills/investment/investrag-workflow"):
        if (candidate / "scripts/harness/orchestrator.py").is_file():
            return candidate
    return Path.home() / ".agents/skills/investrag-workflow"


WORKFLOW_DIR = _default_workflow_dir()
WORKFLOW_RUNNER = SCRIPT_DIR / "finagent-workflow-runner.py"
WORKFLOW_DB = Path(os.environ.get("FINAGENT_WORKFLOW_DB", str(DEFAULT_WORKFLOW_DB_PATH))).expanduser()
WORKFLOW_SOURCE_DIR = Path(
    os.environ.get("FINAGENT_WORKFLOW_SOURCE_DIR", str(DEFAULT_DATA_DIR / "exports" / "workflow-sources"))
).expanduser()
QUEUE_TABLE = "finagent_research_queue"


def _ensure_queue(conn: sqlite3.Connection) -> None:
    conn.execute(f"""CREATE TABLE IF NOT EXISTS {QUEUE_TABLE} (
        raw_event_id INTEGER PRIMARY KEY, signal_id INTEGER NOT NULL, status TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT, workflow_run_id TEXT, updated_at TEXT NOT NULL)""")


def _prepare_source(row: dict) -> dict:
    material = content_input(row)
    row.update(full_text=material["text"], complete_source=material["complete"], source_url=material["source_url"])
    return row


def new_data_boundary(db_path: Path, state_path: Path, *, initialize: bool) -> int:
    if not state_path.exists() and not initialize:
        raise RuntimeError("new-data boundary not initialized; run --apply first")
    try:
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else None
    except (OSError, ValueError) as exc:
        raise RuntimeError("new-data boundary is unreadable; manual review required") from exc
    if state is not None and (not isinstance(state, dict) or type(state.get("raw_event_id")) is not int or state["raw_event_id"] < 0):
        raise RuntimeError("invalid new-data boundary; manual review required")
    with closing(sqlite3.connect(db_path.resolve().as_uri() + ("?mode=rw" if initialize else "?mode=ro"), uri=True)) as conn:
        maximum = conn.execute("SELECT COALESCE(MAX(id),0) FROM raw_events").fetchone()[0]
        schema_version = conn.execute("PRAGMA user_version").fetchone()[0]
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='finagent_research_identity'").fetchone()
        identity = conn.execute("SELECT db_uuid,schema_version,max_raw_id FROM finagent_research_identity WHERE id=1").fetchone() if exists else None
        boundary = state["raw_event_id"] if state is not None else maximum
        saved_maximum = state.get("max_raw_id", boundary) if state is not None else boundary
        if type(saved_maximum) is not int or maximum < saved_maximum or maximum < boundary or (identity and maximum < identity[2]):
            raise RuntimeError("raw event maximum regressed; manual review required")
        if state is not None and "db_uuid" in state:
            if not identity or state["db_uuid"] != identity[0] or state.get("schema_version") != schema_version or identity[1] != schema_version:
                raise RuntimeError("new-data boundary does not match database; manual review required")
        elif state is not None:
            old = state.get("db_identity")
            if not isinstance(old, list) or len(old) != 2 or not all(type(x) is int for x in old):
                raise RuntimeError("invalid legacy boundary; manual review required")
            if not initialize:
                raise RuntimeError("legacy boundary requires migration with --apply")
        if not initialize:
            return boundary
        with conn:
            conn.execute("CREATE TABLE IF NOT EXISTS finagent_research_identity (id INTEGER PRIMARY KEY CHECK(id=1), db_uuid TEXT NOT NULL, schema_version INTEGER NOT NULL, max_raw_id INTEGER NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS finagent_research_identity_audit (created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, old_device INTEGER, old_inode INTEGER, raw_event_boundary INTEGER NOT NULL, max_raw_id INTEGER NOT NULL, db_uuid TEXT NOT NULL)")
            if not identity:
                identity = (str(uuid.uuid4()), schema_version, maximum)
                conn.execute("INSERT INTO finagent_research_identity VALUES(1,?,?,?)", identity)
            else:
                if identity[1] != schema_version:
                    raise RuntimeError("schema version changed; manual review required")
                conn.execute("UPDATE finagent_research_identity SET max_raw_id=? WHERE id=1", (maximum,))
            if state is not None and "db_uuid" not in state:
                conn.execute("INSERT INTO finagent_research_identity_audit(old_device,old_inode,raw_event_boundary,max_raw_id,db_uuid) VALUES(?,?,?,?,?)", (*state["db_identity"], boundary, maximum, identity[0]))
        new_state = {"raw_event_id": boundary, "db_uuid": identity[0], "schema_version": schema_version, "max_raw_id": maximum}
        if state != new_state:
            state_path.parent.mkdir(parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(prefix=state_path.name + ".", dir=state_path.parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as out:
                    json.dump(new_state, out)
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(temporary, state_path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        return boundary


def query_new_signals(db_path: Path, last_id: int = 0, lookback_hours: int = 12, *, persist: bool = True, boundary: int | None = None, only_ids: list[int] | None = None) -> list:
    conn = sqlite3.connect(db_path.resolve().as_uri() + ("?mode=rw" if persist else "?mode=ro"), uri=True)
    conn.row_factory = sqlite3.Row
    try:
        if only_ids is not None:
            queue_join = f"JOIN {QUEUE_TABLE} q ON q.signal_id=fs.id"
            where = "q.status IN ('pending','retry','running') AND fs.raw_event_id IN (" + ','.join('?' for _ in only_ids) + ")"
            params = tuple(only_ids)
            order = "CASE q.status WHEN 'pending' THEN 0 ELSE 1 END,q.updated_at,q.signal_id"
            extra = "q.workflow_run_id,q.status AS queue_status"
        elif persist:
            _ensure_queue(conn)
            # pi-lens-ignore: python-sql-injection
            if boundary is None:
                source_filter, source_params = "id>? AND julianday(generated_at)>=julianday('now',?)", (last_id, f"-{lookback_hours} hours")
            else:
                source_filter, source_params = "raw_event_id>?", (boundary,)
            conn.execute(f"""INSERT OR IGNORE INTO {QUEUE_TABLE}(raw_event_id,signal_id,status,updated_at)
                SELECT raw_event_id,MIN(id),'pending',CURRENT_TIMESTAMP FROM fact_signals
                WHERE {source_filter} GROUP BY raw_event_id""", source_params)
            conn.commit()
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='content_assessments'").fetchone():
                # pi-lens-ignore: python-sql-injection
                conn.execute(f"""UPDATE {QUEUE_TABLE} SET status='pending',updated_at=CURRENT_TIMESTAMP
                    WHERE status='rejected' AND (? IS NULL OR raw_event_id>?) AND EXISTS(SELECT 1 FROM content_assessments ca
                      WHERE ca.raw_event_id={QUEUE_TABLE}.raw_event_id AND json_valid(ca.assessment_json)
                        AND json_extract(ca.assessment_json,'$.gate')='accepted'
                        AND json_extract(ca.assessment_json,'$.policy_version')=4)""", (boundary, boundary))
                conn.commit()
            queue_join = f"JOIN {QUEUE_TABLE} q ON q.signal_id=fs.id"
            where = "q.status IN ('pending','retry','running') AND (? IS NULL OR fs.raw_event_id>?)"
            # 价值优先队列：pending 先于 retry；同档内按 新鲜度×独立作者共振×硬事件词×标的可抽取
            # 排序（替代 FIFO），让稀缺评估预算先给期望价值最高的内容。权重为整数档，避免浮点噪声。
            # SQLite 无 REGEXP，用 GLOB 实现（*词* 子串匹配）。
            text_col = "COALESCE(np.canonical_text,'')"
            resonance = ("(SELECT COUNT(DISTINCT r2.author_username) FROM fact_signals f2 "
                         "JOIN raw_events r2 ON r2.id=f2.raw_event_id WHERE f2.event_key=fs.event_key)")
            freshness = ("CASE WHEN julianday('now')-julianday(re.created_at)<=1 THEN 3 "
                         "WHEN julianday('now')-julianday(re.created_at)<=3 THEN 2 "
                         "WHEN julianday('now')-julianday(re.created_at)<=7 THEN 1 ELSE 0 END")
            event_glob = " OR ".join(f"{text_col} GLOB '*{w}*'" for w in
                                      ("产能", "订单", "业绩", "扩产", "量产", "中标", "收购", "获批", "公告"))
            ticker_glob = " OR ".join(f"{text_col} GLOB '*{p}*'" for p in
                                      ("[0-9][0-9][0-9][0-9][0-9][0-9]", "$[A-Z]"))
            event_cue = f"CASE WHEN {event_glob} THEN 1 ELSE 0 END"
            ticker_cue = f"CASE WHEN {ticker_glob} THEN 1 ELSE 0 END"
            value_score = (f"({freshness})*4 + MIN({resonance},4)*3 + ({event_cue})*2 + ({ticker_cue})")
            order = (f"CASE q.status WHEN 'pending' THEN 0 ELSE 1 END,"
                     f"{value_score} DESC,q.updated_at,q.signal_id")
            extra = "q.workflow_run_id,q.status AS queue_status"
            params = (boundary, boundary)
        else:
            queue_join = ""
            if boundary is None:
                where, params = "fs.id>? AND julianday(fs.generated_at)>=julianday('now',?)", (last_id, f"-{lookback_hours} hours")
            else:
                where, params = "fs.raw_event_id>?", (boundary,)
            order, extra = "fs.id DESC", "NULL AS workflow_run_id"
        # pi-lens-ignore: python-sql-injection
        rows = conn.execute(f"""SELECT fs.id AS signal_id,fs.raw_event_id,fs.event_key,fs.score,fs.confidence,
            np.canonical_text,np.links_json,re.author_username,re.author_name,re.source_post_id,re.source,
            re.created_at AS post_created_at,re.raw_json,ce.video_meta_json,ce.link_meta_json,{extra}
            FROM fact_signals fs JOIN raw_events re ON re.id=fs.raw_event_id
            LEFT JOIN normalized_posts np ON np.raw_event_id=re.id
            LEFT JOIN content_enrichments ce ON ce.raw_event_id=re.id {queue_join}
            WHERE {where} ORDER BY {order} LIMIT 100""", params).fetchall()
        return [_prepare_source(dict(row)) for row in rows]
    finally:
        conn.close()


def update_queue(db_path: Path, raw_event_id: int, status: str, *, error: str = "", run_id: str = "") -> None:
    if status not in {"retry", "running", "rejected", "complete"}:
        raise ValueError("invalid research queue status")
    with closing(sqlite3.connect(db_path)) as conn, conn:
        _ensure_queue(conn)
        # pi-lens-ignore: python-sql-injection
        conn.execute(f"""UPDATE {QUEUE_TABLE} SET status=?,attempts=attempts+1,last_error=?,
            workflow_run_id=COALESCE(NULLIF(?,''),workflow_run_id),updated_at=CURRENT_TIMESTAMP WHERE raw_event_id=?""",
            (status, error[:1000], run_id, raw_event_id))


def _cluster_representative_assessment(conn: sqlite3.Connection, signal: dict) -> dict | None:
    """簇代表评估：同 event_key 已有合成评估（accepted/rejected）且正文判为同件转发时，
    直接继承结论，不再重复深评。

    诚实约束：继承件不伪造引用——claims/criteria 置空，summary_kind='cluster_inherited'，
    记录 cluster_inherited_from 供溯源；入库产物仍只由代表本尊生成，继承件不重复走 workflow。
    """
    from finagent_monitor_v3.analysis.clustering import (  # noqa: PLC0415
        cluster_headline, normalize_for_cluster, same_org_forward)

    event_key = str(signal.get("event_key") or "")
    body = str(signal.get("full_text") or "")
    if not event_key or len(body) < 8:
        return None
    rows = conn.execute(
        """SELECT ca.raw_event_id, ca.assessment_json, np.canonical_text
           FROM content_assessments ca
           JOIN fact_signals fs ON fs.raw_event_id = ca.raw_event_id
           LEFT JOIN normalized_posts np ON np.raw_event_id = ca.raw_event_id
           JOIN (SELECT MIN(id) AS id, raw_event_id FROM fact_signals WHERE event_key=?
                 GROUP BY raw_event_id) mine ON mine.raw_event_id = ca.raw_event_id
           WHERE fs.event_key=? AND ca.raw_event_id != ?
           ORDER BY ca.updated_at DESC LIMIT 5""",
        (event_key, event_key, int(signal["raw_event_id"])),
    ).fetchall()
    my_head = cluster_headline(body)
    for row in rows:
        try:
            rep = json.loads(row[1])
        except (ValueError, TypeError):
            continue
        if (not isinstance(rep, dict) or rep.get("summary_kind") != "synthesized"
                or rep.get("gate") not in ("accepted", "rejected")):
            continue
        rep_text = str(row[2] or "")
        same = ((my_head and my_head == cluster_headline(rep_text))
                or same_org_forward(body, rep_text)
                or SequenceMatcher(None, normalize_for_cluster(body[:600]),
                                   normalize_for_cluster(rep_text[:600])).ratio() >= 0.83)
        if not same:
            continue
        return {
            **rep,
            "claims": [], "criteria": {}, "criteria_refs": {},
            "summary_kind": "cluster_inherited",
            "cluster_inherited_from": int(row[0]),
            "body_sha256": content.body_hash(body),
            "source_complete": bool(signal.get("complete_source")),
            "reasons": [f"同簇代表 #{row[0]} 已判定（{rep.get('gate')}），同件转发继承结论，不重复深评"],
        }
    return None


def assess_research_candidate(signal: dict, *, persist: bool = True) -> dict:
    canonical, body = str(signal.get("canonical_text") or ""), str(signal.get("full_text") or "")
    with closing(sqlite3.connect(DB_PATH.resolve().as_uri() + ("?mode=rw" if persist else "?mode=ro"), uri=True)) as conn, conn:
        result = content.get_assessment(conn, int(signal["raw_event_id"]), canonical)
        if (result and result.get("body_sha256") == content.body_hash(body)
                and result.get("source_complete") == bool(signal.get("complete_source"))
                and result.get("summary_kind") in ("synthesized", "cluster_inherited")):
            return result
        inherited = _cluster_representative_assessment(conn, signal)
        if inherited is not None:
            if persist:
                content.save_assessment(conn, int(signal["raw_event_id"]), canonical, inherited)
            return inherited
        result = content.assess_content(body, source_url=str(signal.get("source_url") or ""),
            published_at=str(signal.get("post_created_at") or ""), complete=bool(signal.get("complete_source")))
        if persist:
            content.save_assessment(conn, int(signal["raw_event_id"]), canonical, result)
        return result


def _validate_business_artifacts(steps: dict, *, kb_root: Path | None = None, runtime_root: Path | None = None) -> None:
    incomplete = []
    if kb_root is None or runtime_root is None:
        raise RuntimeError("ingest/verify/extract/knowledge/signal/memory/log validation requires explicit roots")
    for name in ("ingest", "verify", "extract", "knowledge", "signal", "memory", "log"):
        try:
            validate_step(name, steps.get(name, {}), kb_root=kb_root, runtime_root=runtime_root)
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            incomplete.append(name)
    if incomplete:
        raise RuntimeError("workflow lacks business artifacts for: " + ", ".join(incomplete))


def run_investrag_workflow(signal: dict, analysis: dict) -> dict:
    root = INVESTRAG_BASE.resolve()
    if not INVESTRAG_BASE.exists() or not (root / "AGENTS.md").is_file() or not (root / "SCHEMA.md").is_file():
        raise RuntimeError("knowledge root is unavailable or lacks AGENTS.md/SCHEMA.md")
    if not (WORKFLOW_DIR / "scripts/harness/orchestrator.py").is_file():
        raise RuntimeError("installed INVESTRAG harness library unavailable")
    body = str(signal.get("full_text") or "")
    if not signal.get("complete_source") or analysis["assessment"].get("body_sha256") != content.body_hash(body):
        raise ValueError("eligible assessment no longer matches a complete source")
    scope = hashlib.sha256(str(DB_PATH.resolve()).encode()).hexdigest()[:12]
    path = WORKFLOW_SOURCE_DIR / scope / f"raw_{signal['raw_event_id']}_{content.body_hash(body)[:12]}.json"
    resume = path.exists() and bool(signal.get("workflow_run_id"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"signal": signal, "analysis": analysis}, ensure_ascii=False, indent=2), encoding="utf-8")
    prefix = [sys.executable, str(WORKFLOW_RUNNER), "--library", str(WORKFLOW_DIR),
              "--db-path", str(WORKFLOW_DB), "--kb-root", str(root)]
    command = prefix + (["retry", "--run-id", str(signal["workflow_run_id"])] if resume else
                        ["run", "--source-uri", str(path), "--rating", "B+"])
    proc = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
    if proc.returncode:
        raise RuntimeError("workflow runner failed: " + (proc.stderr or "")[-1000:])
    result = json.loads(proc.stdout)
    if result.get("run_id"):
        update_queue(DB_PATH, int(signal["raw_event_id"]), "running", run_id=str(result["run_id"]))
    if result.get("status") != "succeeded":
        raise RuntimeError("workflow did not finish: " + str(result.get("message") or result.get("status")))
    status = subprocess.run(prefix + ["status", "--run-id", result["run_id"]], capture_output=True, text=True, timeout=30)
    if status.returncode:
        raise RuntimeError("workflow step ledger unavailable")
    steps = {item["step_name"]: item for item in json.loads(status.stdout)["steps"]}
    _validate_business_artifacts(steps, kb_root=root, runtime_root=WORKFLOW_DB.parent)
    return {**result, "source_path": str(path), "source_processing_complete": True, "formal_promotion": False,
            "artifacts": list(dict.fromkeys(str(p) for s in steps.values() if s.get("output_ref")
                for p in json.loads(Path(s["output_ref"]).read_text()).get("artifacts", [])))}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--lookback", type=int, default=12, help="new source window; retries remain outside this window")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--new-only", action="store_true", help="process only raw events after the fixed initial boundary")
    parser.add_argument("--only-ids", help="comma-separated existing queue raw event IDs; no enqueue or reopen")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--push", action="store_true", help="explicitly send completed research summary")
    parser.add_argument("--investrag-push", action="store_true")
    args = parser.parse_args(argv)
    if not DB_PATH.is_file() or not 1 <= args.limit <= 100 or not 1 <= args.lookback <= 8760:
        parser.error("existing DB required; limit 1..100, lookback 1..8760")
    only_ids = None
    if args.only_ids is not None:
        parts = args.only_ids.split(',')
        if args.new_only or not 1 <= len(parts) <= 100 or any(not p.isascii() or not p.isdigit() or int(p) < 1 for p in parts):
            parser.error('--only-ids requires 1..100 positive IDs and cannot be combined with --new-only')
        only_ids = list(dict.fromkeys(map(int, parts)))
    persist = args.apply and not args.dry_run
    lock = None
    if persist:
        lock = DB_PATH.with_suffix(DB_PATH.suffix + ".research.lock").open("a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            print(json.dumps({
                "status": "busy",
                "reason": "another research analyzer is active",
                "applied": persist,
                "total_queried": 0,
                "accepted_research": 0,
                "completed_sources": 0,
                "formal_promotions": 0,
                "rejected": 0,
                "pending_retry": 0,
            }))
            return 2
    try:
        boundary = new_data_boundary(DB_PATH, DB_PATH.with_suffix(DB_PATH.suffix + ".research-boundary.json"), initialize=persist) if args.new_only else None
        candidates = query_new_signals(DB_PATH, lookback_hours=args.lookback, persist=persist, boundary=boundary, only_ids=only_ids)[:args.limit]
        accepted, completed, rejected, pending, runs, decisions = [], [], 0, 0, [], []
        for signal in candidates:
            raw_id = int(signal["raw_event_id"])
            try:
                assessment = assess_research_candidate(signal, persist=persist)
                decisions.append({"raw_event_id": raw_id, "purpose": assessment["purpose"], "gate": assessment["gate"], "reasons": assessment.get("reasons", [])})
                if assessment.get("gate") == "rejected":
                    rejected += 1
                    if persist:
                        update_queue(DB_PATH, raw_id, "rejected", error="; ".join(assessment.get("reasons") or []))
                    continue
                if assessment.get("purpose") != "research" or assessment.get("gate") != "accepted":
                    pending += 1
                    if persist:
                        update_queue(DB_PATH, raw_id, "retry", error="; ".join(assessment.get("reasons") or []))
                    continue
                accepted.append(signal)
                if assessment.get("summary_kind") == "cluster_inherited":
                    # 继承件：代表本尊已（或将）走 workflow 产出产物，不重复入库；
                    # 直接标 complete 并记录代表来源，保留可追溯链。
                    if persist:
                        update_queue(DB_PATH, raw_id, "complete",
                                     run_id=f"cluster_of_{assessment.get('cluster_inherited_from')}")
                    continue
                if persist:
                    result = run_investrag_workflow(signal, {"tier": "B+", "assessment": assessment})
                    runs.append(result)
                    completed.append(signal)
                    update_queue(DB_PATH, raw_id, "complete", run_id=result["run_id"])
            except Exception as exc:
                pending += 1
                if persist:
                    update_queue(DB_PATH, raw_id, "retry", error=str(exc))
                decisions.append({"raw_event_id": raw_id, "gate": "pending", "reasons": [str(exc)[:500]]})
        output = {"applied": persist, "raw_event_boundary": boundary, "total_queried": len(candidates), "accepted_research": len(accepted),
                  "completed_sources": len(completed), "formal_promotions": 0, "rejected": rejected,
                  "pending_retry": pending, "workflow_runs": runs, "decisions": decisions,
                  "saved_files": list(dict.fromkeys(p for run in runs for p in run["artifacts"]))}
        if args.push and persist and completed:
            summary = "FinAgent 精选研究来源处理完成（观点未独立核验，未升格正式知识或Signal）\n" + "\n".join(
                str(item.get("source_url") or "") for item in completed)
            targets = ["#Finagent-feed"] + (["#investrag"] if args.investrag_push else [])
            for target in targets:
                sent = subprocess.run(["slock", "message", "send", "--target", target], input=summary, text=True, capture_output=True, timeout=30)
                if sent.returncode:
                    output["push_failed"] = True
        print(json.dumps(output, ensure_ascii=False, indent=2) if args.json else
              f"研究候选 {len(accepted)}；来源处理完成 {len(completed)}；正式升格 0；拒绝 {rejected}；待重试 {pending}")
        return 2 if persist and (pending or output.get("push_failed")) else 0
    finally:
        if lock is not None:
            lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
