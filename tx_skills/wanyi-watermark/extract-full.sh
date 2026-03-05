#!/bin/bash
# 抖音视频完整提取工具 - 包括口播文案
# 整合 wanyi-watermark 的提取和转写功能

set -e

# 配置
PROJECT_DIR="/root/clawd/skills/wanyi-watermark"
DASHSCOPE_API_KEY="${DASHSCOPE_API_KEY:-sk-4f186c2918f04402aac4eac0f8fcc813}"

# 显示帮助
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

# 检查参数
if [ $# -lt 1 ]; then
    show_help
    exit 1
fi

INPUT="$1"

# 激活虚拟环境
source "$PROJECT_DIR/.venv/bin/activate"
export DASHSCOPE_API_KEY

echo "🔍 开始完整提取流程..."
echo ""

# 步骤1: 提取视频信息
echo "📋 步骤 1/3: 提取视频信息"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

python3 "$PROJECT_DIR/extract.py" douyin "$INPUT" 2>&1 || {
    echo "❌ 视频信息提取失败"
    exit 1
}

echo ""

# 步骤2: 获取视频URL用于转写
echo "📋 步骤 2/3: 准备转写"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

VIDEO_URL=$(python3 -c "
import sys
sys.path.insert(0, '$PROJECT_DIR')
from douyin_mcp_server.douyin_processor import DouyinProcessor
p = DouyinProcessor('')
try:
    data = p.parse_share_url('$INPUT')
    print(data['url'])
except:
    print('')
" 2>/dev/null)

if [ -z "$VIDEO_URL" ]; then
    echo "⚠️  无法获取视频URL，跳过转写"
    exit 0
fi

echo "✅ 视频URL已获取"
echo ""

# 步骤3: 语音转写
echo "📋 步骤 3/3: 提取口播文案"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🎙️  正在转写视频语音..."
echo "   这可能需要 10-60 秒，请耐心等待..."
echo ""

# 创建临时文件
TMP_FILE=$(mktemp)

python3 "$PROJECT_DIR/transcribe.py" "$VIDEO_URL" > "$TMP_FILE" 2>&1 || {
    echo "⚠️  转写失败，可能原因:"
    echo "   • API Key 无效或过期"
    echo "   • API 额度已用完"
    echo "   • 网络连接问题"
    echo ""
    echo "💡 建议:"
    echo "   1. 检查 DASHSCOPE_API_KEY 是否有效"
    echo "   2. 访问阿里云百炼控制台查看额度"
    echo "   3. 或尝试其他转写服务（讯飞、百度等）"
    rm -f "$TMP_FILE"
    exit 0
}

# 显示转写结果
cat "$TMP_FILE"

# 清理
rm -f "$TMP_FILE"

echo ""
echo "✅ 完整提取流程结束"
