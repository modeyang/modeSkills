#!/usr/bin/env python3
"""Auditable, project-local repair tool for stored FinAgent content.

This tool never fetches X posts again. It replays the immutable raw payload
already in SQLite, enriches content, and records every component outcome.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

V3_DIR = Path(__file__).resolve().parent.parent
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.completeness import compute_content_completeness
from finagent_monitor_v3.analysis.content_resolution import resolve_content
from finagent_monitor_v3.analysis.enrichers import ContentEnricher
from finagent_monitor_v3.analysis.extractors import to_normalized_post
from finagent_monitor_v3.config import PipelineConfig
from finagent_monitor_v3.models import SourcePost
from finagent_monitor_v3.storage import Repository

DEFAULT_DB = V3_DIR / "data" / "finagent_monitor_v3.db"


def preflight(db_path: Path, ocr_languages: str) -> dict[str, Any]:
    checks: dict[str, Any] = {
        "python": {"ok": True, "value": sys.executable},
        "Pillow": {"ok": importlib.util.find_spec("PIL") is not None},
        "pytesseract": {"ok": importlib.util.find_spec("pytesseract") is not None},
    }
    tesseract = shutil.which("tesseract")
    languages: list[str] = []
    if tesseract:
        proc = subprocess.run([tesseract, "--list-langs"], capture_output=True, text=True, check=False, timeout=10)
        languages = [line.strip() for line in proc.stdout.splitlines()[1:] if line.strip()]
    wanted = [part for part in ocr_languages.split("+") if part]
    checks["tesseract"] = {"ok": bool(tesseract), "value": tesseract or "missing"}
    checks["ocr_languages"] = {"ok": bool(tesseract) and all(lang in languages for lang in wanted), "wanted": wanted, "available": languages}
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=3)
        conn.execute("SELECT 1 FROM raw_events LIMIT 1").fetchone()
        conn.close()
        checks["sqlite"] = {"ok": True, "value": str(db_path)}
    except sqlite3.Error as exc:
        checks["sqlite"] = {"ok": False, "value": str(exc)}
    return {"ok": all(bool(item.get("ok")) for item in checks.values()), "checks": checks}


def _source_post(row: dict[str, Any]) -> SourcePost:
    payload = json.loads(str(row["raw_json"]))
    return SourcePost(
        source=str(row["source"]),
        source_post_id=str(row["source_post_id"]),
        created_at=str(row.get("created_at") or row.get("fetched_at") or ""),
        fetched_at=str(row.get("fetched_at") or ""),
        author_id=str(row.get("author_id") or "") or None,
        author_username=str(row.get("author_username") or "") or None,
        author_name=str(row.get("author_name") or "") or None,
        text=str(payload.get("text") or payload.get("content") or ""),
        raw_payload=payload,
    )


def replay_row(row: dict[str, Any], enricher: ContentEnricher) -> tuple[Any, dict[str, Any], Any]:
    source_post = _source_post(row)
    post = to_normalized_post(int(row["raw_event_id"]), source_post)
    enrichment = enricher.enrich_post(post)
    payload: dict[str, Any] = {
        "link_meta": enrichment.link_meta,
        "image_ocr": enrichment.image_ocr,
        "video_meta": enrichment.video_meta,
        "status": enrichment.status,
        "error_text": enrichment.error_text,
    }
    resolution = resolve_content(post, payload=source_post.raw_payload, enrichment=payload)
    payload["content_resolution"] = resolution
    completeness = compute_content_completeness(post, payload)
    return post, payload, completeness


def case_records(raw_event_id: int, payload: dict[str, Any], completeness: Any) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    resolution = payload.get("content_resolution") if isinstance(payload.get("content_resolution"), dict) else {}
    text_state = str(resolution.get("text_state") or "missing")
    cases.append({
        "raw_event_id": raw_event_id, "component": "text", "item_url": "", "status": "resolved" if text_state in {"resolved", "recovered"} else "retryable",
        "reason": text_state, "retryable": text_state in {"media_pending", "url_only"}, "evidence": resolution,
    })
    for component, items in (("link", payload.get("link_meta")), ("image", payload.get("image_ocr")), ("video", payload.get("video_meta"))):
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or "_longform" in item:
                continue
            status = str(item.get("status") or item.get("transcript_status") or "unknown").lower()
            if status in {"ok", "success", "done", "non_html", "not_applicable"}:
                result, retryable = "resolved", False
            elif status == "deferred_budget":
                result, retryable = "deferred", True
            elif status in {"unavailable", "dependency_missing", "missing_dependency", "skipped"}:
                result, retryable = "terminal", False
            else:
                result, retryable = "retryable", True
            cases.append({
                "raw_event_id": raw_event_id, "component": component, "item_url": str(item.get("url") or ""),
                "status": result, "reason": status, "retryable": retryable, "evidence": item,
            })
    if not cases:
        cases.append({"raw_event_id": raw_event_id, "component": "content", "item_url": "", "status": "resolved", "reason": "complete", "retryable": False, "evidence": {}})
    return cases


def _resume_ids(path: Path | None) -> set[int]:
    if not path or not path.exists():
        return set()
    try:
        return {int(value) for value in json.loads(path.read_text(encoding="utf-8")).get("processed_ids", [])}
    except (OSError, ValueError, json.JSONDecodeError):
        return set()


def _write_resume(path: Path | None, ids: set[int]) -> None:
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"processed_ids": sorted(ids)}, ensure_ascii=False, indent=2), encoding="utf-8")


def run_replay(args: argparse.Namespace, *, write: bool) -> dict[str, Any]:
    db_path = args.db
    if args.command == "dry-run":
        if not args.target_db:
            raise ValueError("dry-run requires --target-db (an isolated SQLite copy)")
        args.target_db.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(db_path, args.target_db)
        for suffix in ("-wal", "-shm"):
            source_sidecar = Path(f"{db_path}{suffix}")
            if source_sidecar.exists():
                shutil.copy2(source_sidecar, Path(f"{args.target_db}{suffix}"))
        db_path = args.target_db
        write = True

    repo = Repository(db_path)
    try:
        if write:
            repo.init_schema()
        config = PipelineConfig.from_env()
        enricher = ContentEnricher(
            enable_link_fetch=config.enable_link_fetch,
            enable_image_ocr=config.enable_image_ocr,
            enable_video_asr=config.enable_video_asr,
            max_links_per_post=config.max_enrich_links_per_post,
            max_images_per_post=config.max_ocr_images_per_post,
            max_videos_per_post=config.max_videos_per_post,
            timeout_sec=config.enrich_timeout_sec,
            asr_timeout_sec=config.asr_timeout_sec,
            asr_command=config.asr_command,
            ocr_languages=config.ocr_languages,
        )
        skipped = _resume_ids(args.resume)
        rows = repo.content_audit_rows(
            author=args.author,
            since=args.since,
            reason=args.reason,
            incomplete_only=args.incomplete,
            limit=args.limit or None,
        )
        summary: Counter[str] = Counter()
        changed = 0
        processed: list[dict[str, Any]] = []
        for row in rows:
            raw_event_id = int(row["raw_event_id"])
            if raw_event_id in skipped:
                continue
            post, payload, completeness = replay_row(row, enricher)
            cases = case_records(raw_event_id, payload, completeness)
            summary.update(case["status"] for case in cases)
            processed.append({
                "raw_event_id": raw_event_id,
                "author": row.get("author_username"),
                "before_reasons": json.loads(row.get("missing_reasons_json") or "[]"),
                "after_reasons": completeness.missing_reasons,
                "score": completeness.score,
                "cases": cases,
            })
            if write:
                repo.insert_normalized_post(post)
                repo.upsert_content_enrichment(
                    raw_event_id, payload["link_meta"], payload["image_ocr"], payload["video_meta"],
                    str(payload["status"]), payload.get("error_text"), content_resolution=payload["content_resolution"],
                )
                repo.upsert_content_completeness(completeness)
                for case in cases:
                    repo.upsert_content_remediation_case(**case)
                changed += 1
            skipped.add(raw_event_id)
            _write_resume(args.resume, skipped)
        return {"mode": args.command, "db": str(db_path), "processed": len(processed), "written": changed, "cases": dict(summary), "items": processed}
    finally:
        repo.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="FinAgent stored-content audit and repair harness")
    parser.add_argument("command", choices=["preflight", "audit", "dry-run", "apply", "health"])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--target-db", type=Path, help="Required isolated target SQLite path for dry-run")
    parser.add_argument("--author")
    parser.add_argument("--since", help="ISO timestamp inclusive")
    parser.add_argument("--reason", help="Existing missing reason to target")
    parser.add_argument("--incomplete", action="store_true", help="Only replay rows with an existing completeness gap or no completeness record")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--apply", action="store_true", help="Required acknowledgement for production mutation")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    config = PipelineConfig.from_env()
    if args.command == "preflight":
        result = preflight(args.db, config.ocr_languages)
    elif args.command == "health":
        result = preflight(args.db, config.ocr_languages)
        repo = Repository(args.db)
        try:
            result["unprocessed_normalized"] = int(repo.conn.execute("SELECT COUNT(*) FROM normalized_posts np LEFT JOIN content_completeness cc ON cc.raw_event_id=np.raw_event_id WHERE cc.raw_event_id IS NULL").fetchone()[0])
            result["remediation"] = repo.remediation_summary()
        finally:
            repo.close()
    elif args.command == "apply":
        if not args.apply:
            parser.error("apply requires explicit --apply")
        result = run_replay(args, write=True)
    else:
        result = run_replay(args, write=False)
    output = json.dumps(result, ensure_ascii=False, indent=2)
    print(output)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output + "\n", encoding="utf-8")
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
