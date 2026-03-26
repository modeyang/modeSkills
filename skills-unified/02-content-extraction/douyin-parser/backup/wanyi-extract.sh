#!/bin/bash
# wanyi-watermark CLI - 抖音/小红书视频提取工具

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"

show_help() {
    cat << 'EOF'
抖音/小红书视频提取工具 - wanyi-watermark

用法:
  ./wanyi-extract.sh <平台> "<链接>" [--json]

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

if [ $# -lt 2 ]; then
    show_help
    exit 1
fi

PLATFORM="$1"
shift

cd "$PROJECT_DIR"
exec uv run python -m video_parser parse "$PLATFORM" "$@"
