# Snapshot Fallback Recovery Procedure

**When**: IWENCAI API 401 + consecutive holiday gap (no fresh premarket data) **OR** `main.py` crashes mid-execution

**Trigger symptoms**:
- `python3 -m daily_premarket.main` runs but crashes with `AttributeError` in `_extract_sentiment_line()` during report-building phase
- **OR** `collect_all()` returns degraded data (us_indices: null, commodities: null)
- `ls -lt /Users/yanggenxing/INVESTRAG/01_sources/research/daily/` shows latest file is 3+ days old
- Cron job `last_status: ok` but no local output file (`delivery=feishu` consumed the output)

**Key insight**: The JSON snapshot is written **before** the report-building phase crashes. Even when `main.py` exits with `AttributeError`, `premarket_data_YYYY-MM-DD.json` is already on disk with rich data (external_market, details.recap, details.holdings, raw news). **This snapshot is the primary fallback source, not a last resort.**

---

## Step 1: Find the most recent snapshot

```bash
# Check cron output dir — if today missing, delivery=feishu ate the output
ls -lt ~/.hermes/cron/output/{job_id}/

# Snapshot files in legacy collection dir
ls -lt /Users/yanggenxing/agent_knb/scripts/daily-premarket/premarket_data_*.json

# JSON snapshots in daily premarket dir
ls -lt /Users/yanggenxing/INVESTRAG/01_sources/research/daily/*.json
```

The most recent snapshot = `premarket_data_YYYY-MM-DD.json` with latest date.

---

## Step 2: Load snapshot and rebuild report

```python
import json
from pathlib import Path

legacy_path = Path("/Users/yanggenxing/agent_knb/scripts/daily-premarket/premarket_data_YYYY-MM-DD.json")
with open(legacy_path) as f:
    data = json.load(f)

payload = data.get("data", {})
summary = payload.get("summary", {})
external = payload.get("external_market", {})
details = payload.get("details", {})
```

---

## Step 3: Build Markdown report

Reconstruct the report from these payload sections:
- `summary.market_view` → market judgement
- `external.key_moves` → overnight market moves
- `external.a_share_implications` → A-share mapping
- `external.open_watchpoints` → open watchpoints
- `details.recap` → yesterday recap
- `details.holdings` → holdings context
- `summary.risks` → risk notes
- `summary.checks` →开盘验证点

---

## Step 4: Save and send

```bash
# Save rebuilt report
output_dir = Path("/Users/yanggenxing/INVESTRAG/01_sources/daily/盘前扫描")
output_dir.mkdir(parents=True, exist_ok=True)
(output_dir / "latest.md").write_text(report_content, encoding="utf-8")
(output_dir / f"盘前扫描_YYYY-MM-DD.md").write_text(report_content, encoding="utf-8")

# Send to Feishu
lark-cli config default-as bot
lark-cli im +messages-send --chat-id "oc_2dacf1e9a6b5e7d0263847d25123e27a" --markdown "$(cat << 'EOF'
$(cat /Users/yanggenxing/INVESTRAG/01_sources/daily/盘前扫描/latest.md)
EOF
)"
```

---

## Key data paths

| Data | Path |
|------|------|
| Cron output (when saved) | `~/.hermes/cron/output/{job_id}/YYYY-MM-DD_HH-MM-SS.md` |
| Legacy collection JSON | `/Users/yanggenxing/agent_knb/scripts/daily-premarket/premarket_data_YYYY-MM-DD.json` |
| Premarket纪要 MD | `/Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD.md` |
| Premarket JSON | `/Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD.json` |
| 盘前扫描 | `/Users/yanggenxing/INVESTRAG/01_sources/daily/盘前扫描/latest.md` |
| RSS analysis | `/Users/yanggenxing/INVESTRAG/01_sources/daily/YYYY-MM-DD-rss-analysis.md` |
