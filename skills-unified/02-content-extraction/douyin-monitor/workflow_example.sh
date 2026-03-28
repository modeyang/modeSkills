#!/bin/bash
# 抖音博主监控工作流示例
# 该脚本只演示如何消费 JSON 结果

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="python3"

TARGET="${1:---all}"

if [ "$TARGET" = "--all" ]; then
    RESULT=$($PYTHON "$SKILL_DIR/scripts/main.py" monitor latest --all)
else
    RESULT=$($PYTHON "$SKILL_DIR/scripts/main.py" monitor latest --blogger "$TARGET")
fi

HAS_NEW=$(echo "$RESULT" | jq -r '.summary.new_videos // 0')
FAILED=$(echo "$RESULT" | jq -r '.summary.failed // 0')

if [ "$FAILED" != "0" ]; then
    echo "❌ 部分博主监控失败"
    echo "$RESULT"
    exit 1
fi

if [ "$HAS_NEW" != "0" ]; then
    echo "✅ 发现新视频"
    echo ""
    echo "---JSON---"
    echo "$RESULT"
else
    echo "ℹ️  无新视频"
fi
