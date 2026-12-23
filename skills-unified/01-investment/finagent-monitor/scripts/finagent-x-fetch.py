#!/usr/bin/env python3
"""Ad-hoc X fetch helper for /finagent-monitor agent workflows.

Modes:
  list | search | user | timeline | thread | article

Examples:
  python3 scripts/finagent-x-fetch.py --mode search --query "AI 算力" --limit 20
  python3 scripts/finagent-x-fetch.py --mode thread --tweet-id 1234567890
  python3 scripts/finagent-x-fetch.py --mode article --tweet-id 1234567890
  python3 scripts/finagent-x-fetch.py --mode list --list-id 2002410599381393796 --ingest
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
V3_DIR = ROOT_DIR / "v3"
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.adapters import twittercli as tc  # type: ignore[import-not-found]  # noqa: E402
from finagent_monitor_v3.adapters import x_runtime as xr  # type: ignore[import-not-found]  # noqa: E402
from finagent_monitor_v3.adapters.x_twitter import (  # type: ignore[import-not-found]  # noqa: E402
    XAuthorAdapter,
    XListAdapter,
    XSearchAdapter,
    XTimelineAdapter,
    _capability_order,
)
from finagent_monitor_v3.config import PipelineConfig  # type: ignore[import-not-found]  # noqa: E402
from finagent_monitor_v3.pipeline import FinAgentPipeline  # type: ignore[import-not-found]  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="FinAgent X ad-hoc fetch (twittercli/bird/opencli)")
    p.add_argument(
        "--mode",
        required=True,
        choices=["list", "search", "user", "timeline", "thread", "article"],
    )
    p.add_argument("--list-id", default="2002410599381393796")
    p.add_argument("--query", default="")
    p.add_argument("--username", default="")
    p.add_argument("--tweet-id", default="")
    p.add_argument("--timeline-type", default="following", choices=["following", "for-you"])
    p.add_argument("--limit", type=int, default=30)
    p.add_argument(
        "--backend",
        default="auto",
        choices=["auto", "twittercli", "bird", "opencli"],
    )
    p.add_argument("--output", type=Path, default=None, help="Write bird-compatible JSON")
    p.add_argument("--ingest", action="store_true", help="Ingest results via json-file pipeline")
    p.add_argument("--mode-report", default="intraday", choices=["all", "intraday", "eod", "premarket"])
    return p.parse_args(argv)


def _fetch_thread_twittercli(tweet_id: str, limit: int) -> list[dict]:
    payload = tc.run(["tweet", tweet_id, "-n", str(limit)], timeout=60.0)
    data = payload.get("data")
    rows: list[dict] = []
    if isinstance(data, list):
        rows = [row for row in data if isinstance(row, dict)]
    elif isinstance(data, dict):
        if data.get("id") or data.get("text"):
            rows.append(data)
        for key in ("replies", "tweets", "thread", "items"):
            nested = data.get(key)
            if isinstance(nested, list):
                rows.extend(row for row in nested if isinstance(row, dict))
    else:
        raise tc.TwitterCliError("bad_payload", "tweet: unexpected data payload")
    return [tc.normalize_post(row) for row in rows]


def _fetch_thread(tweet_id: str, *, limit: int, backend: str) -> tuple[list[dict], str]:
    order = _capability_order(backend, "thread")
    errors: list[str] = []
    for name in order:
        try:
            if name == "twittercli":
                return _fetch_thread_twittercli(tweet_id, limit), "twittercli"
            if name == "bird":
                cmd = [xr.resolve_bird_binary(prefer_real=True), "thread", tweet_id, "--json"]
                return xr.run_subprocess_json(cmd, timeout=60.0, label="bird thread"), "bird"
            if name == "opencli":
                return (
                    xr.run_opencli_json(
                        ["twitter", "thread", tweet_id, "--limit", str(limit), "-f", "json"],
                        timeout=90.0,
                    ),
                    "opencli",
                )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}:{exc}")
            print(f"[WARN] {name} thread failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"thread {tweet_id}: all backends failed ({'; '.join(errors)})")


def _fetch_article(tweet_id: str, *, backend: str) -> tuple[dict, str]:
    mode = (backend or "auto").strip().lower()
    if mode in {"auto", "twittercli"}:
        chain = ("twittercli", "opencli")
    else:
        chain = ("opencli",)
    errors: list[str] = []
    for name in chain:
        try:
            if name == "twittercli":
                return tc.fetch_article(tweet_id, timeout=90.0), "twittercli-article"
            return xr.run_opencli_article(tweet_id, timeout=90.0), "opencli-article"
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}:{exc}")
            print(f"[WARN] {name} article failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"article {tweet_id}: all backends failed ({'; '.join(errors)})")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    # honor backend for this process
    import os

    os.environ["FINAGENT_X_BACKEND"] = args.backend

    posts: list[dict] = []
    meta: dict = {"mode": args.mode, "backend": args.backend}

    if args.mode == "list":
        batch = XListAdapter(list_id=args.list_id, backend=args.backend).fetch(None, args.limit)
        posts = list(batch.posts)
    elif args.mode == "search":
        if not args.query:
            print("search mode requires --query", file=sys.stderr)
            return 2
        batch = XSearchAdapter(query=args.query, count=args.limit, backend=args.backend).fetch(
            None, args.limit
        )
        posts = list(batch.posts)
    elif args.mode == "user":
        if not args.username:
            print("user mode requires --username", file=sys.stderr)
            return 2
        batch = XAuthorAdapter(
            username=args.username, count=args.limit, backend=args.backend
        ).fetch(None, args.limit)
        posts = list(batch.posts)
    elif args.mode == "timeline":
        batch = XTimelineAdapter(timeline_type=args.timeline_type, count=args.limit).fetch(
            None, args.limit
        )
        posts = list(batch.posts)
    elif args.mode == "thread":
        if not args.tweet_id:
            print("thread mode requires --tweet-id", file=sys.stderr)
            return 2
        posts, backend_used = _fetch_thread(
            args.tweet_id, limit=args.limit, backend=args.backend
        )
        meta["backend_used"] = backend_used
    elif args.mode == "article":
        if not args.tweet_id:
            print("article mode requires --tweet-id", file=sys.stderr)
            return 2
        article, backend_used = _fetch_article(args.tweet_id, backend=args.backend)
        # wrap as single pseudo-post for ingest compatibility
        posts = [
            {
                "id": args.tweet_id,
                "text": str(article.get("content") or article.get("body") or ""),
                "createdAt": "",
                "author": {"username": "", "name": str(article.get("author") or ""), "id": ""},
                "card": {"name": "article", "title": article.get("title"), "url": article.get("url")},
                "_article": article,
            }
        ]
        meta["backend_used"] = backend_used
        meta["article"] = {
            "title": article.get("title"),
            "url": article.get("url"),
            "content_len": len(str(article.get("content") or "")),
        }

    out_path = args.output
    if out_path is None and args.ingest:
        tmp = tempfile.NamedTemporaryFile(prefix="finagent-x-", suffix=".json", delete=False)
        out_path = Path(tmp.name)
        tmp.close()

    if out_path:
        out_path.write_text(json.dumps(posts, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {len(posts)} posts -> {out_path}")

    print(json.dumps({"meta": meta, "count": len(posts), "ids": [p.get("id") for p in posts[:20]]}, ensure_ascii=False))

    if args.ingest:
        if not out_path:
            print("--ingest requires --output or auto temp path", file=sys.stderr)
            return 2
        config = PipelineConfig.from_env()
        config.source_names = ("json-file",)
        config.json_input = out_path
        config.enable_longform = True
        pipeline = FinAgentPipeline(config)
        try:
            result = pipeline.run(mode=args.mode_report)
        finally:
            pipeline.close()
        for report in result.reports:
            print(f"report: {report}")
        for run in result.latest_run_summaries:
            print(
                f"run source={run.get('source')} status={run.get('status')} "
                f"fetched={run.get('fetched_count')} inserted={run.get('inserted_raw_count')} "
                f"signals={run.get('signal_count')}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
