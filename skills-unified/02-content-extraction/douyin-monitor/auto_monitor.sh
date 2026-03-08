#!/bin/bash

# 抖音博主自动监控脚本
# 添加到 crontab 实现定时监控

SKILL_DIR="/Users/yanggenxing/agent_tech/.agents/skills/douyin-monitor"
PYTHON="$SKILL_DIR/../douyin-monitor/venv/bin/python3" 2>/dev/null || PYTHON="python3"

# 博主列表（可以添加多个）
BLOGGERS=(
    "MS4wLjABAAAAnKeRN8QUgooS1pPRqOf_N_jnuztzUyocl0_vUndQFJs"
)

# 飞书 webhook（可选）
WEBHOOK=""

cd "$SKILL_DIR"

for blogger_id in "${BLOGGERS[@]}"; do
    if [ -n "$WEBHOOK" ]; then
        python3 douyin_monitor.py "$blogger_id" --webhook "$WEBHOOK"
    else
        python3 douyin_monitor.py "$blogger_id"
    fi
done
