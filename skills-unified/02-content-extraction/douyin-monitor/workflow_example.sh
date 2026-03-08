#!/bin/bash
# 抖音博主监控工作流示例
# 结合 OpenClaw 内置 message 工具发送飞书通知

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="python3"

# 配置
BLOGGER_ID="${1:-}"
SIMPLE_MODE="${2:-false}"

if [ -z "$BLOGGER_ID" ]; then
    echo "用法：$0 <博主 ID 或链接> [simple]"
    echo "  simple: 可选，简化输出模式"
    exit 1
fi

# 运行监控
if [ "$SIMPLE_MODE" = "simple" ]; then
    RESULT=$($PYTHON "$SKILL_DIR/douyin_monitor.py" "$BLOGGER_ID" --simple 2>&1)
else
    RESULT=$($PYTHON "$SKILL_DIR/douyin_monitor.py" "$BLOGGER_ID" 2>&1)
fi

# 解析结果
HAS_NEW=$(echo "$RESULT" | jq -r '.has_new_video // false')
STATUS=$(echo "$RESULT" | jq -r '.status // "error"')

if [ "$STATUS" = "error" ]; then
    echo "❌ 监控失败：$(echo "$RESULT" | jq -r '.message // "未知错误"')"
    exit 1
fi

if [ "$HAS_NEW" = "true" ]; then
    # 获取视频信息
    TITLE=$(echo "$RESULT" | jq -r '.latest_video.title // "无标题"')
    URL=$(echo "$RESULT" | jq -r '.latest_video.share_url // ""')
    CREATE_TIME=$(echo "$RESULT" | jq -r '.latest_video.create_time // 0')
    BLOGGER=$(echo "$RESULT" | jq -r '.blogger_id // "未知"')
    
    # 转换时间戳
    if [ "$CREATE_TIME" != "0" ] && [ "$CREATE_TIME" != "null" ]; then
        # 注意：抖音时间戳可能是秒或毫秒
        if [ ${#CREATE_TIME} -gt 10 ]; then
            CREATE_TIME=$((CREATE_TIME / 1000))
        fi
        FORMATTED_TIME=$(date -r "$CREATE_TIME" "+%Y-%m-%d %H:%M:%S" 2>/dev/null || echo "未知时间")
    else
        FORMATTED_TIME="未知时间"
    fi
    
    # 输出结果（供 OpenClaw 处理）
    echo "✅ 发现新视频！"
    echo "博主：$BLOGGER"
    echo "标题：$TITLE"
    echo "时间：$FORMATTED_TIME"
    echo "链接：$URL"
    
    # 返回 JSON 格式供工作流使用
    echo ""
    echo "---JSON---"
    echo "$RESULT"
else
    echo "ℹ️  无新视频"
fi
