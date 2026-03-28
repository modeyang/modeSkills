#!/bin/bash

# 抖音博主自动监控脚本
# 添加到 crontab 实现定时监控

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="python3"

cd "$SKILL_DIR"
"$PYTHON" scripts/main.py monitor latest --all
