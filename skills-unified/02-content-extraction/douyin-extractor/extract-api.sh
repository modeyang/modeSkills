#!/bin/bash
# 抖音视频信息提取 - API 版本
# 使用公开 API 服务获取完整数据

INPUT="$1"
if [ -z "$INPUT" ]; then
    echo "抖音视频信息提取工具 (API版)"
    echo ""
    echo "用法: douyin-extract-api \"<抖音链接>\""
    echo ""
    echo "示例: douyin-extract-api 'https://v.douyin.com/PE-eUSHiuug/'"
    echo ""
    exit 0
fi

# 提取链接
URL=$(echo "$INPUT" | grep -oE 'https?://v\.douyin\.[a-z]+/[a-zA-Z0-9_-]+/?' | head -1)

if [ -z "$URL" ]; then
    echo "❌ 无法提取抖音链接"
    exit 1
fi

echo "🔍 正在解析: $URL"
echo ""

# 方法1: 使用 douyin.wtf API (基于 Evil0ctal/Douyin_TikTok_Download_API)
echo "📡 尝试 API 解析..."

API_RESPONSE=$(curl -s "https://api.douyin.wtf/api?url=$URL" \
    -H "User-Agent: Mozilla/5.0" \
    --max-time 20 2>/dev/null)

if [ -n "$API_RESPONSE" ] && echo "$API_RESPONSE" | grep -q '"status":"success"\|"status": "success"' 2>/dev/null; then
    echo "✅ API 解析成功!"
    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "📌 视频信息"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    
    # 提取数据
    echo "$API_RESPONSE" | grep -o '"[^"]*":"[^"]*"' | while read line; do
        KEY=$(echo "$line" | sed 's/"\([^"]*\)":"\([^"]*\)"/\1/')
        VAL=$(echo "$line" | sed 's/"\([^"]*\)":"\([^"]*\)"/\2/')
        
        case "$KEY" in
            "title") echo "📝 标题: $VAL" ;;
            "author") echo "👤 作者: $VAL" ;;
            "desc") [ -n "$VAL" ] && echo "📄 描述: $VAL" ;;
            "digg_count") echo "❤️  点赞: $VAL" ;;
            "comment_count") echo "💬 评论: $VAL" ;;
            "share_count") echo "↗️  分享: $VAL" ;;
            "create_time") echo "📅 发布时间: $VAL" ;;
        esac
    done
    
    # 提取视频链接
    VIDEO_URL=$(echo "$API_RESPONSE" | grep -o '"video_url":"[^"]*"' | head -1 | sed 's/"video_url":"//; s/"$//')
    if [ -n "$VIDEO_URL" ]; then
        echo ""
        echo "🎬 视频直链:"
        echo "   $VIDEO_URL"
    fi
    
    # 提取封面
    COVER=$(echo "$API_RESPONSE" | grep -o '"cover":"[^"]*"' | head -1 | sed 's/"cover":"//; s/"$//')
    if [ -n "$COVER" ]; then
        echo ""
        echo "🖼️  封面地址:"
        echo "   $COVER"
    fi
    
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    echo "✅ 解析完成"
    exit 0
else
    echo "⚠️  API 解析失败或超时"
    echo ""
    echo "💡 备用方案:"
    echo "   使用本地提取: ./extract.sh '$URL'"
fi
