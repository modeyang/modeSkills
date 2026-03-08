#!/bin/bash
# Cookie 自动同步脚本
# 定时刷新常用网站的 Cookie，保持其他 Skill 可用

set -e

COOKIE_DIR="${BROWSER_COOKIE_DIR:-$HOME/.agents/skills/browser-cookie-helper/cookies}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_FILE="$COOKIE_DIR/sync.log"

# 需要自动刷新的域名列表
DOMAINS=(
    "bilibili.com"
    "douyin.com"
    "github.com"
    "twitter.com"
    "xiaohongshu.com"
)

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

# 确保目录存在
mkdir -p "$COOKIE_DIR"
chmod 700 "$COOKIE_DIR"

log "🚀 开始同步 Cookie..."

success_count=0
fail_count=0

for domain in "${DOMAINS[@]}"; do
    log "🍪 同步 $domain..."
    
    if python3 "$SCRIPT_DIR/export_cookies.py" \
        --domain "$domain" \
        --browser chrome \
        --format json \
        2>&1 | tee -a "$LOG_FILE"; then
        ((success_count++))
    else
        log "❌ $domain 同步失败"
        ((fail_count++))
    fi
    
    # 避免请求过快
    sleep 1
done

log "✅ 同步完成：成功 $success_count 个，失败 $fail_count 个"

# 清理 24 小时前的旧 Cookie 文件
log "🧹 清理过期 Cookie..."
find "$COOKIE_DIR" -name "*.cookies.json" -mtime +1 -delete 2>/dev/null || true

log "📊 Cookie 文件列表:"
ls -la "$COOKIE_DIR"/*.cookies.json 2>/dev/null | tee -a "$LOG_FILE" || echo "  无 Cookie 文件"
