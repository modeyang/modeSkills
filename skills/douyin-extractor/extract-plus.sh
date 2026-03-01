#!/bin/bash
# 抖音视频信息提取 - 增强版
# 尽可能提取更多信息

set -e

INPUT="$1"
if [ -z "$INPUT" ]; then
    cat << 'EOF'
抖音视频信息提取工具 - 增强版

用法:
  ./extract-plus.sh "<抖音链接>"
  ./extract-plus.sh "<分享文本>"

示例:
  ./extract-plus.sh "https://v.douyin.com/PE-eUSHiuug/"

EOF
    exit 0
fi

# 提取链接
URL=$(echo "$INPUT" | grep -oE 'https?://v\.douyin\.[a-z]+/[a-zA-Z0-9_-]+/?' | head -1)

if [ -z "$URL" ]; then
    echo "❌ 无法提取抖音链接"
    exit 1
fi

echo "🔍 解析链接: $URL"
echo ""

TMPDIR=$(mktemp -d)
trap "rm -rf $TMPDIR" EXIT

# 获取重定向信息
echo "📡 获取页面信息..."
HEADERS=$(curl -sI "$URL" \
    -H "User-Agent: Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36" \
    --max-time 10 2>/dev/null)

REAL_URL=$(echo "$HEADERS" | grep -i "^location:" | head -1 | sed 's/location: //i; s/\r//')
VIDEO_ID=$(echo "$REAL_URL" | grep -oE 'video/[0-9]+' | sed 's/video\///')

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "📌 基础信息"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

echo "🔗 短链接: $URL"

if [ -n "$REAL_URL" ]; then
    echo "📍 真实地址: ${REAL_URL:0:80}..."
fi

if [ -n "$VIDEO_ID" ]; then
    echo "🆔 视频ID: $VIDEO_ID"
fi

# 下载页面内容
echo ""
echo "📥 下载页面..."

HTML_FILE="$TMPDIR/page.html"

curl -sL "$URL" \
    -H "User-Agent: Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 Chrome/80.0.3987.162 Mobile Safari/537.36" \
    -H "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8" \
    -H "Accept-Language: zh-CN,zh;q=0.9" \
    -H "Referer: https://www.douyin.com/" \
    --compressed \
    --max-time 15 \
    -o "$HTML_FILE" 2>/dev/null || {
    echo "⚠️  下载页面失败"
}

if [ -f "$HTML_FILE" ]; then
    echo ""
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "📄 页面分析"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    
    # 提取标题
    TITLE=$(grep -o '<title>[^\u003c]*</title>' "$HTML_FILE" 2>/dev/null | sed 's/<title>//; s/<\/title>//')
    if [ -n "$TITLE" ] && [ "$TITLE" != "抖音-记录美好生活" ]; then
        echo "📝 页面标题: $TITLE"
    fi
    
    # 从 meta 标签提取
    META_TITLE=$(grep -o 'property="og:title"[^\u003e]*' "$HTML_FILE" 2>/dev/null | grep -o 'content="[^"]*"' | head -1 | sed 's/content="//; s/"$//')
    if [ -n "$META_TITLE" ] && [ "$META_TITLE" != "null" ]; then
        echo "📌 分享标题: $META_TITLE"
    fi
    
    META_DESC=$(grep -o 'property="og:description"[^\u003e]*' "$HTML_FILE" 2>/dev/null | grep -o 'content="[^"]*"' | head -1 | sed 's/content="//; s/"$//')
    if [ -n "$META_DESC" ] && [ "$META_DESC" != "null" ]; then
        echo "📄 分享描述: $META_DESC"
    fi
    
    # 提取封面
    META_IMAGE=$(grep -o 'property="og:image"[^\u003e]*' "$HTML_FILE" 2>/dev/null | grep -o 'content="[^"]*"' | head -1 | sed 's/content="//; s/"$//')
    if [ -n "$META_IMAGE" ]; then
        echo ""
        echo "🖼️  封面图片:"
        echo "   $META_IMAGE"
    fi
    
    # 尝试提取 SSR 数据
    SSR=$(grep 'window\._SSR_HYDRATED_DATA' "$HTML_FILE" 2>/dev/null | head -1)
    
    if [ -n "$SSR" ]; then
        echo ""
        echo "✅ 找到 SSR 数据，尝试提取..."
        
        # 保存原始数据供分析
        echo "$SSR" > "$TMPDIR/ssr_raw.txt"
        
        # 尝试提取各种字段
        SSR_FILE="$TMPDIR/ssr_raw.txt"
        
        # 提取描述
        DESC=$(grep -o '"desc":"[^"]*"' "$SSR_FILE" 2>/dev/null | head -1 | sed 's/"desc":"//; s/"$//; s/\\n/ /g; s/\\t/ /g')
        if [ -n "$DESC" ] && [ "$DESC" != "null" ]; then
            echo "📝 视频描述: $DESC"
        fi
        
        # 提取作者
        NICKNAME=$(grep -o '"nickname":"[^"]*"' "$SSR_FILE" 2>/dev/null | head -1 | sed 's/"nickname":"//; s/"$//')
        if [ -n "$NICKNAME" ] && [ "$NICKNAME" != "null" ]; then
            echo "👤 作者昵称: $NICKNAME"
        fi
        
        # 提取统计数据
        DIGG=$(grep -o '"digg_count":[0-9]*' "$SSR_FILE" 2>/dev/null | head -1 | grep -o '[0-9]*')
        if [ -n "$DIGG" ]; then
            echo "❤️  点赞数: $DIGG"
        fi
        
        COMMENT=$(grep -o '"comment_count":[0-9]*' "$SSR_FILE" 2>/dev/null | head -1 | grep -o '[0-9]*')
        if [ -n "$COMMENT" ]; then
            echo "💬 评论数: $COMMENT"
        fi
        
        SHARE=$(grep -o '"share_count":[0-9]*' "$SSR_FILE" 2>/dev/null | head -1 | grep -o '[0-9]*')
        if [ -n "$SHARE" ]; then
            echo "↗️  分享数: $SHARE"
        fi
        
        # 提取创建时间
        CREATE_TIME=$(grep -o '"create_time":[0-9]*' "$SSR_FILE" 2>/dev/null | head -1 | grep -o '[0-9]*')
        if [ -n "$CREATE_TIME" ]; then
            DATE_STR=$(date -d "@$CREATE_TIME" "+%Y-%m-%d %H:%M" 2>/dev/null || echo "")
            if [ -n "$DATE_STR" ]; then
                echo "📅 发布时间: $DATE_STR"
            fi
        fi
        
        # 提取视频链接
        URI=$(grep -o '"uri":"[a-zA-Z0-9_-]*"' "$SSR_FILE" 2>/dev/null | grep -v '"uri":""' | head -1 | sed 's/"uri":"//; s/"$//')
        if [ -n "$URI" ] && [ ${#URI} -gt 10 ]; then
            echo ""
            echo "🎬 视频直链（可能有时效性）:"
            echo "   https://aweme.snssdk.com/aweme/v1/play/?video_id=$URI&ratio=720p"
        fi
        
        # 提取音乐信息
        MUSIC_TITLE=$(grep -o '"music_title":"[^"]*"' "$SSR_FILE" 2>/dev/null | head -1 | sed 's/"music_title":"//; s/"$//')
        if [ -n "$MUSIC_TITLE" ] && [ "$MUSIC_TITLE" != "null" ]; then
            echo ""
            echo "🎵 背景音乐: $MUSIC_TITLE"
        fi
        
        # 提取时长
        DURATION=$(grep -o '"duration":[0-9]*' "$SSR_FILE" 2>/dev/null | head -1 | grep -o '[0-9]*')
        if [ -n "$DURATION" ] && [ "$DURATION" -gt 0 ]; then
            SECS=$((DURATION / 1000))
            MINS=$((SECS / 60))
            SECS_REMAIN=$((SECS % 60))
            echo "⏱️  视频时长: ${MINS}:${SECS_REMAIN}"
        fi
    else
        echo ""
        echo "⚠️  未找到 SSR 数据（页面可能被混淆）"
    fi
    
    # 提取所有链接
    echo ""
    echo "🔗 页面中的链接:"
    grep -oE 'https?://[^"'"'"'\`\)\]\>\s]+' "$HTML_FILE" 2>/dev/null | \
        grep -E 'douyin|snssdk|amemv' | \
        sort -u | \
        head -5 | \
        while read link; do
            echo "   ${link:0:80}..."
        done
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "✅ 提取完成"
echo ""
echo "💡 提示:"
echo "   • 如果信息不完整，抖音可能启用了反爬机制"
echo "   • 可尝试访问: https://douyin.wtf 在线解析"
echo "   • 或使用 yt-dlp 工具获取更完整信息"
