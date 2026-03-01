#!/bin/bash
# 抖音视频信息提取 - 最终版
# 零依赖，仅使用系统自带工具

INPUT="$1"
if [ -z "$INPUT" ]; then
    echo "抖音视频信息提取工具"
    echo ""
    echo "用法:"
    echo "  douyin-extract \"<抖音链接>\""
    echo "  douyin-extract \"<分享文本>\""
    echo ""
    echo "示例:"
    echo "  douyin-extract 'https://v.douyin.com/PE-eUSHiuug/'"
    echo ""
    exit 0
fi

# 提取链接
URL=$(echo "$INPUT" | grep -oE 'https?://v\.douyin\.[a-z]+/[a-zA-Z0-9_-]+/?' | head -1)

if [ -z "$URL" ]; then
    echo "❌ 无法提取抖音链接"
    exit 1
fi

echo "🔍 解析链接: $URL"

# 获取重定向信息
HEADERS=$(curl -sI "$URL" \
    -H "User-Agent: Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36" \
    --max-time 10 2>/dev/null)

REAL_URL=$(echo "$HEADERS" | grep -i "^location:" | head -1 | sed 's/location: //i; s/\r//')
VIDEO_ID=$(echo "$REAL_URL" | grep -oE 'video/[0-9]+' | sed 's/video\///')

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "📌 视频信息"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

if [ -n "$VIDEO_ID" ]; then
    echo "🆔 视频ID: $VIDEO_ID"
fi

# 尝试获取页面内容
TMPDIR=$(mktemp -d)
trap "rm -rf $TMPDIR" EXIT

curl -sL "$URL" \
    -H "User-Agent: Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 Chrome/80.0.3987.162 Mobile Safari/537.36" \
    -H "Accept-Language: zh-CN" \
    --compressed \
    --max-time 15 \
    -o "$TMPDIR/page.html" 2>/dev/null

# 提取标题
TITLE=$(grep -o '<title>[^\u003c]*</title>' "$TMPDIR/page.html" 2>/dev/null | sed 's/<title>//; s/<\/title>//')
if [ -n "$TITLE" ] && [ "$TITLE" != "抖音-记录美好生活" ]; then
    echo "📝 标题: $TITLE"
fi

# 提取 SSR 数据中的信息
SSR=$(grep 'window\._SSR_HYDRATED_DATA' "$TMPDIR/page.html" 2>/dev/null | head -1)

if [ -n "$SSR" ]; then
    # 作者
    AUTHOR=$(echo "$SSR" | grep -o '"nickname":"[^"]*"' | head -1 | sed 's/"nickname":"//; s/"$//')
    [ -n "$AUTHOR" ] && [ "$AUTHOR" != "null" ] && echo "👤 作者: $AUTHOR"
    
    # 描述
    DESC=$(echo "$SSR" | grep -o '"desc":"[^"]*"' | head -1 | sed 's/"desc":"//; s/"$//')
    [ -n "$DESC" ] && [ "$DESC" != "null" ] && echo "📄 描述: $DESC"
    
    # 统计数据
    DIGG=$(echo "$SSR" | grep -o '"digg_count":[0-9]*' | head -1 | grep -o '[0-9]*')
    [ -n "$DIGG" ] && echo "❤️  点赞: $DIGG"
    
    COMMENT=$(echo "$SSR" | grep -o '"comment_count":[0-9]*' | head -1 | grep -o '[0-9]*')
    [ -n "$COMMENT" ] && echo "💬 评论: $COMMENT"
    
    SHARE=$(echo "$SSR" | grep -o '"share_count":[0-9]*' | head -1 | grep -o '[0-9]*')
    [ -n "$SHARE" ] && echo "↗️  分享: $SHARE"
fi

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "🔗 视频链接: $URL"
echo ""
echo "💡 提示: 由于抖音反爬机制，完整数据提取可能需要："
echo "   • 使用 yt-dlp 工具"
echo "   • 或访问第三方解析服务"
echo ""
echo "✅ 完成"
