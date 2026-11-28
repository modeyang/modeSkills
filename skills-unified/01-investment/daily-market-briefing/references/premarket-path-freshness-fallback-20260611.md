# Premarket Path Freshness Fallback — 2026-06-11

## Trigger

Use this when a daily premarket job asks for `盘前扫描/latest.md`, but the canonical file under `/Users/yanggenxing/INVESTRAG` is stale or the script exits 0 without rewriting it.

## Observed pattern

On 2026-06-11:

- `/Users/yanggenxing/INVESTRAG/01_sources/daily/盘前扫描/latest.md` was still 2026-06-10.
- `/Users/yanggenxing/INVESTRAG/01_sources/research/daily/2026-06-11.md` existed but was an automated degraded/placeholder-style report with many `方向为待补充` / `暂无` markers.
- `python3 -m daily_premarket.main` exited 0 and produced no update.
- A fresh delivery-ready report existed at `/Users/yanggenxing/ClawdInvestment/INVESTRAG/01_sources/daily/盘前扫描/latest.md` and `2026-06-11.md`.

## Correct recovery

1. Check both path families:
   - `/Users/yanggenxing/INVESTRAG/01_sources/daily/盘前扫描/latest.md`
   - `/Users/yanggenxing/ClawdInvestment/INVESTRAG/01_sources/daily/盘前扫描/latest.md`
2. Prefer the freshest non-degraded, delivery-ready artifact.
3. Validate before final output:
   - table rows: none (`| ... |` rows should be 0 for Feishu)
   - no 8+ digit continuous numbers that may render as masked values
   - source limitations are explicit if the formal same-day 韭研公社 note is missing
4. If the ClawdInvestment artifact is the fresh one, copy it back to canonical:
   - `盘前扫描/latest.md`
   - `盘前扫描/YYYY-MM-DD.md`
   - `盘前扫描/latest_feishu.md`
5. Final response should be the report body only. Do not call `hermes send` from cron delivery jobs.

## Why this matters

This is a freshness/artifact-selection problem, not a data reconstruction problem. Rebuilding from scratch can be lower quality than reusing the verified artifact produced by the adjacent workflow.