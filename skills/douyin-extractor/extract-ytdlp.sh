#!/bin/bash
# 抖音视频信息提取 - yt-dlp 包装脚本
# 自动检测并提示安装 yt-dlp

set -e

INPUT="$1"
if [ -z "$INPUT" ]; then
    echo "抖音视频信息提取工具 - yt-dlp 版"
    echo ""
    echo "用法: ./extract-ytdlp.sh '<抖音链接>'"
    echo ""
    echo "示例:"
    echo "  ./extract-ytdlp.sh 'https://v.douyin.com/PE-eUSHiuug/'"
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
echo ""

# 检查 yt-dlp
YTDLP=""

if command -v yt-dlp &> /dev/null; then
    YTDLP="yt-dlp"
    echo "✅ 找到系统 yt-dlp"
elif [ -x "$HOME/.local/bin/yt-dlp" ]; then
    YTDLP="$HOME/.local/bin/yt-dlp"
    echo "✅ 找到本地 yt-dlp"
else
    echo "⚠️  yt-dlp 未安装"
    echo ""
    echo "📥 安装方式（选择一种）:"
    echo ""
    echo "1. 使用包管理器:"
    echo "   Ubuntu/Debian: sudo apt install yt-dlp"
    echo "   macOS: brew install yt-dlp"
    echo "   Arch: sudo pacman -S yt-dlp"
    echo ""
    echo "2. 直接下载:"
    echo "   curl -L https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp -o ~/.local/bin/yt-dlp"
    echo "   chmod +x ~/.local/bin/yt-dlp"
    echo ""
    echo "3. 使用 pip:"
    echo "   pip3 install yt-dlp"
    echo ""
    echo "💡 或使用其他版本:"
    echo "   ./extract.sh '$URL'     # Bash 零依赖版"
    echo "   python3 extract.py '$URL'  # Python 版"
    echo ""
    exit 1
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "📌 视频信息"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# 使用 yt-dlp 提取信息
OUTPUT=$($YTDLP --dump-json --no-download "$URL" 2>&1) || {
    echo "⚠️  yt-dlp 执行失败"
    echo ""
    echo "可能原因:"
    echo "   • 抖音反爬机制阻止了请求"
    echo "   • 视频需要登录才能查看"
    echo "   • 网络连接问题"
    echo ""
    echo "💡 建议:"
    echo "   1. 稍后重试"
    echo "   2. 使用浏览器访问: $URL"
    echo "   3. 使用在线解析: https://douyin.wtf"
    exit 1
}

# 解析并显示结果
echo "$OUTPUT" | python3 -c "
import sys, json

try:
    data = json.load(sys.stdin)
    
    # 标题
    title = data.get('title', '')
    if title:
        print(f'📝 标题: {title}')
    
    # 描述
    desc = data.get('description', '')
    if desc and desc != title:
        print(f'📄 描述: {desc[:100]}{\"...\" if len(desc) > 100 else \"\"}')
    
    # 作者
    uploader = data.get('uploader', '')
    if uploader:
        print(f'👤 作者: {uploader}')
    
    # 数据
    like = data.get('like_count', 0)
    if like:
        print(f'❤️  点赞: {like}')
    
    comment = data.get('comment_count', 0)
    if comment:
        print(f'💬 评论: {comment}')
    
    # 视频链接
    video_url = data.get('url', '')
    if video_url:
        print('')
        print('🎬 视频直链:')
        print(f'   {video_url[:80]}...')
    
    # 封面
    thumb = data.get('thumbnail', '')
    if thumb:
        print('')
        print('🖼️  封面:')
        print(f'   {thumb}')
    
    print('')
    print('💾 下载命令:')
    print(f\"   yt-dlp '{data.get('webpage_url', '')}'\")
    
except Exception as e:
    print(f'⚠️  解析失败: {e}')
    print('原始输出:')
    print(sys.stdin.read())
"

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "✅ 完成"
