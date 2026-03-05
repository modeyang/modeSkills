#!/bin/bash
# wanyi-watermark MCP 服务 - 抖音/小红书视频提取工具
# 项目地址: https://github.com/Ryan7t/wanyi-watermark

set -e

# 配置
PROJECT_DIR="/root/clawd/skills/wanyi-watermark"
DASHSCOPE_API_KEY="${DASHSCOPE_API_KEY:-sk-4f186c2918f04402aac4eac0f8fcc813}"

# 显示帮助
show_help() {
    cat << 'EOF'
抖音/小红书视频提取工具 - wanyi-watermark

用法:
  ./wanyi-extract.sh <平台> "<链接>"

平台:
  douyin    抖音
  xhs       小红书
  generic   通用解析

示例:
  ./wanyi-extract.sh douyin "https://v.douyin.com/PE-eUSHiuug/"
  ./wanyi-extract.sh xhs "https://www.xiaohongshu.com/discovery/item/..."

功能:
  ✅ 提取无水印视频链接
  ✅ 提取视频标题和描述
  ✅ 提取视频ID
  ✅ 支持文本转写（需配置 DASHSCOPE_API_KEY）

EOF
}

# 检查参数
if [ $# -lt 2 ]; then
    show_help
    exit 1
fi

PLATFORM="$1"
URL="$2"

# 激活虚拟环境
source "$PROJECT_DIR/.venv/bin/activate"

# 设置环境变量
export DASHSCOPE_API_KEY

echo "🔍 正在解析 $PLATFORM 链接..."
echo "   链接: ${URL:0:60}..."
echo ""

# 根据平台调用不同处理器
case "$PLATFORM" in
    douyin|dy|抖音)
        echo "📱 使用抖音解析器..."
        python3 -m douyin_mcp_server.douyin_processor "$URL" 2>&1 | python3 -m json.tool
        ;;
    xhs|xiaohongshu|小红书)
        echo "📱 使用小红书解析器..."
        python3 -m douyin_mcp_server.xiaohongshu_processor "$URL" 2>&1 | python3 -m json.tool
        ;;
    generic|通用|auto)
        echo "📱 使用通用解析器..."
        python3 -m douyin_mcp_server.generic_processor "$URL" 2>&1 | python3 -m json.tool
        ;;
    *)
        echo "❌ 未知平台: $PLATFORM"
        echo "支持的平台: douyin, xhs, generic"
        exit 1
        ;;
esac

echo ""
echo "✅ 解析完成"
