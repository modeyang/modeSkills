#!/bin/bash
# 快速线：每 10 分钟小额评估新推文，保证投资内容快速被看到。
# 与 4 小时大班共用同一入口/锁/幂等缓存：撞班时 analyzer/prefilter 的 flock 直接 busy 退出，无重复评估。
# 幂等依据：content_assessments 按 (raw_event_id, input_hash) 缓存命中不重评；
#          finagent_research_queue INSERT OR IGNORE 不重复入队；workflow 按 run_id resume。
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# 小额参数：预筛 30 条 / 深评 5 条 / 核验 20 条；lookback 2h 覆盖抓取间隔(30m)的 4 倍
export FINAGENT_PREFILTER_LIMIT="${FINAGENT_FAST_PREFILTER_LIMIT:-30}"
export FINAGENT_PREFILTER_DAYS="${FINAGENT_FAST_PREFILTER_DAYS:-1}"
export FINAGENT_INVEST_LOOKBACK="${FINAGENT_FAST_LOOKBACK:-2}"
export FINAGENT_VERIFY_LIMIT="${FINAGENT_FAST_VERIFY_LIMIT:-20}"
if [[ -z "${FINAGENT_SHADOW_LOG:-}" ]]; then
    exec "$SCRIPT_DIR/finagent-invest-analyze.sh" --limit "${FINAGENT_FAST_ANALYZE_LIMIT:-5}"
fi

# The analyzer has committed complete rows by the time it returns.
status=0
"$SCRIPT_DIR/finagent-invest-analyze.sh" --limit "${FINAGENT_FAST_ANALYZE_LIMIT:-5}" || status=$?
"${FINAGENT_PYTHON_BIN:-python3}" -B "$SCRIPT_DIR/finagent-shadow-candidates.py" collect \
    --library "${FINAGENT_WORKFLOW_DIR:-$HOME/.agents/skills/investrag-workflow}" \
    --kb-root "${INVESTRAG_ROOT:-$HOME/INVESTRAG}" \
    --queue-db "${FINAGENT_DB_PATH:-$HOME/.finagent/finagent_monitor_v3.db}" \
    --workflow-db "${FINAGENT_WORKFLOW_DB:-$HOME/.finagent/finagent_research_workflow.db}" \
    --log "$FINAGENT_SHADOW_LOG" --since "${FINAGENT_SHADOW_SINCE:-$(date -u +%F)}" >&2 \
    || echo 'FinAgent shadow candidate observation failed' >&2
exit "$status"
