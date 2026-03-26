#!/bin/bash
# 抖音视频完整提取工具 - 解析 + 转写

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"

show_help() {
    cat << 'EOF'
抖音视频完整提取工具 - 包括口播文案

用法:
  ./extract-full.sh "<抖音链接或分享文本>"

示例:
  ./extract-full.sh "https://v.douyin.com/PE-eUSHiuug/"
  ./extract-full.sh "2.33 复制打开抖音... https://v.douyin.com/xxx/ ..."

功能:
  1. 提取视频信息（标题、描述、视频ID）
  2. 获取无水印视频链接
  3. 提取口播文案（语音转文字，需有效 API Key）

输出:
  - 视频信息
  - 无水印视频链接
  - 口播文案（如果转写成功）

EOF
}

if [ $# -lt 1 ]; then
    show_help
    exit 1
fi

INPUT="$1"

cd "$PROJECT_DIR"

echo "🔍 开始完整提取流程..."
echo ""

echo "📋 步骤 1/3: 提取视频信息"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

uv run python -m video_parser parse douyin "$INPUT" || {
    echo "❌ 视频信息提取失败"
    exit 1
}

echo ""

echo "📋 步骤 2/3: 准备转写"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "✅ 将使用同一输入直接进入转写"
echo ""

echo "📋 步骤 3/3: 提取口播文案"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🎙️  正在转写视频语音..."
echo "   这可能需要 10-60 秒，请耐心等待..."
echo ""

uv run python -m video_parser transcribe douyin "$INPUT" || {
    echo "⚠️  转写失败，可能原因:"
    echo "   • API Key 无效或过期"
    echo "   • API 额度已用完"
    echo "   • 网络连接问题"
    echo ""
    echo "💡 建议:"
    echo "   1. 检查 DASHSCOPE_API_KEY 是否有效"
    echo "   2. 访问阿里云百炼控制台查看额度"
    echo "   3. 或尝试其他转写服务（讯飞、百度等）"
    exit 1
}

echo ""
echo "✅ 完整提取流程结束"
