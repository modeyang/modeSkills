#!/bin/bash
set -e
cd "$(dirname "$0")"

echo "=== investrag-source-ingest init ==="

echo ""
echo "--- Provider Status ---"
python3 -c "
from scripts.providers import provider_status_map
status = provider_status_map()
for pid, s in sorted(status.items()):
    icon = '✅' if s == 'enabled' else ('⚠️' if s == 'degraded' else '❌')
    print(f'  {icon} {pid}: {s}')
"

echo ""
echo "--- Tests ---"
uv run pytest tests/ -q --tb=short 2>&1 || python3 -m pytest tests/ -q --tb=short 2>&1 || echo "⚠️  Tests unavailable (pytest not found)"

echo ""
echo "--- Failed Douyin ---"
if [ -f failed_douyin.json ]; then
    python3 -c "
import json
with open('failed_douyin.json') as f:
    records = json.load(f)
pending = [r for r in records if r.get('status') == 'pending']
print(f'  Pending retries: {len(pending)}')
for r in pending[:5]:
    print(f'  - {r[\"title\"] or r[\"url\"][:60]}')
if len(pending) > 5:
    print(f'  ... and {len(pending) - 5} more')
" 2>/dev/null || echo "  (no failures)"
fi

echo ""
echo "=== Ready ==="
