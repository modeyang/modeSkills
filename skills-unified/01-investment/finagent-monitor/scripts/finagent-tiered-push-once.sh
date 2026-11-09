#!/bin/bash
# finagent-tiered-push-once.sh
# 三层分发架构（单次执行版，由 launchd 每 10 分钟触发）
#   主推送 (≥80分): #Finagent-feed
#   快讯层 (60-80分): #investrag
#   全量归档 (≥50分): ~/.finagent/exports/tiered_pool.txt → 日报输入
#
# 复用 finagent-feed-push.sh 的状态文件（共享 cursor，避免重复推送）

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/finagent-runtime-paths.sh"
DB="$FINAGENT_DB_PATH"
STATE_FILE="$FINAGENT_STATE_DIR/feed_last_seen.txt"
TIERED_LOG="$FINAGENT_LOG_DIR/finagent_tiered.log"
mkdir -p "$FINAGENT_STATE_DIR" "$FINAGENT_LOG_DIR" "$FINAGENT_EXPORT_DIR"

# slock: use PATH binary (launchd PATH includes /usr/local/bin:/opt/homebrew/bin)
# SLOCK credentials come from the local runtime environment, never this script.
# If SLOCK_SERVER_URL is absent, load the user's local slock config below.
if [ -z "$SLOCK" ]; then
    SLOCK="${FINAGENT_SLOCK_BIN:-$(command -v slock || true)}"
fi
if [ -z "$SLOCK" ]; then
    SLOCK="$(ls -t "$HOME"/.slock/cli-transport/*/*/slock 2>/dev/null | head -1)"
fi
if [ -z "$SLOCK" ]; then
    echo "slock binary not found" >&2
    exit 127
fi
# Ensure SLOCK_SERVER_URL from config if not already in env
if [ -z "$SLOCK_SERVER_URL" ]; then
    source "$HOME/.slock/config" 2>/dev/null || true
fi

# 主推送阈值（高信息密度，强持仓映射）
MAIN_THRESHOLD=80
# 快讯层阈值
FLASH_THRESHOLD=60
# 全量池阈值
POOL_THRESHOLD=50

FLASH_TARGET="#investrag"
MAIN_TARGET="#Finagent-feed"
POOL_FILE="$FINAGENT_EXPORT_DIR/tiered_pool.txt"

# === 硬污染词（复用 feed-push 的 6 类体系）===
FILTER_PATTERNS="翻车|AI荐股|段子|笑话|抖机灵|调侃|KTV|公主|整活|😂|🤣|😅|😭|🙃|🙈|💀|🤮|🥴|尽头"
FILTER_PATTERNS="${FILTER_PATTERNS}|阅读量|播放量|点赞|敲空格|发帖|发帖量|流量|冲量|涨粉"
FILTER_PATTERNS="${FILTER_PATTERNS}|违停|罚单|摄像头|监控|福克斯|Fox.news"
FILTER_PATTERNS="${FILTER_PATTERNS}|共产主义|民主党|共和党|政治|社会话题|马斯克|黄仁勋|库克|川普|特朗普"
FILTER_PATTERNS="${FILTER_PATTERNS}|选举|投票|总统|国会|参议院|众议院"
FILTER_PATTERNS="${FILTER_PATTERNS}|谣言|诽谤|p图"
FILTER_PATTERNS="${FILTER_PATTERNS}|译名|卢比奥|鲁比奥|制裁名单|外交|领事馆|大使馆|国务卿|外交部"
FILTER_PATTERNS="${FILTER_PATTERNS}|315|315晚会|扒皮|网红鸡爪|增高骗局|最大价值就是炒股|骗局"
FILTER_PATTERNS="${FILTER_PATTERNS}|传送带|行李|扶正|英雄|毒贩|藏货|故事|心灵鸡汤|一大早起来|利好跟着就起来"
FILTER_PATTERNS="${FILTER_PATTERNS}|台海|习近|习主席"
FILTER_PATTERNS="${FILTER_PATTERNS}|做空|做多|买|卖|仓位翻倍|仓位减半|加仓|减仓|补仓|割肉|抄底|抄底买|出了"
FILTER_PATTERNS="${FILTER_PATTERNS}|经济危机|黑天鹅|崩盘将至|众说纷纭|该相信谁|无所适从|危机将至|大崩盘|灾难性"

# === 快讯特征词（信息密度中等，非污染但主推价值弱）===
FLASH_PATTERNS="宏观|估值|PE|PB|市盈率|市净率|缩表|加息|降息|央行|流动性"
FLASH_PATTERNS="${FLASH_PATTERNS}|行业梳理|板块轮动|主线清晰|主线明确|涨跌逻辑|概念梳理"
FLASH_PATTERNS="${FLASH_PATTERNS}|总结|总结一下|盘点|值得关注|风险提示|注意风险"
FLASH_PATTERNS="${FLASH_PATTERNS}|放量|缩量|突破新高|历史新高|新高|新低"
FLASH_PATTERNS="${FLASH_PATTERNS}|基金图谱|方法论|框架|框架分析|体系|脉络|一文读懂|收藏|整理"
FLASH_PATTERNS="${FLASH_PATTERNS}|产业链梳理|产业链全景|全梳理|深度梳理|收藏保存"
# 盘感/复盘/情绪类 — 降层到快讯
FLASH_PATTERNS="${FLASH_PATTERNS}|盘感|情绪|资金跑了|快钱|复盘|主观看法|出奇不意"
# Anthropic报告类
FLASH_PATTERNS="${FLASH_PATTERNS}|两种情景|scenario.*结局|全球ai领导权"

# === 宏观 Override（即使≥80也强制降层到快讯）===
FLASH_FORCE_PATTERNS="贷款余额|居民缩表|去杠杆|估值泡沫|缩表|PB.*倍|PE.*倍|宏观.*预期|宏观.*复苏"
FLASH_FORCE_PATTERNS="${FLASH_FORCE_PATTERNS}|关税|中美贸易|贸易战|地缘政治"
# A类：政策/社会治理快讯
FLASH_FORCE_PATTERNS="${FLASH_FORCE_PATTERNS}|治理|专项|监管|打击|规范|中医药管理局"
# B类：宏观战略/AI竞争叙事
FLASH_FORCE_PATTERNS="${FLASH_FORCE_PATTERNS}|竞争格局|领先|追赶|漏洞|堵住|战略优势|scenario|情景|两种结局"
FLASH_FORCE_PATTERNS="${FLASH_FORCE_PATTERNS}|AI竞争|领导权|蒸馏|芯片走私"

# === 初始化状态 ===
if [ ! -f "$STATE_FILE" ]; then
    echo "0" > "$STATE_FILE"
fi

LAST_ID=$(cat "$STATE_FILE")
if ! [[ "$LAST_ID" =~ ^[0-9]+$ ]] || [ "$LAST_ID" -gt 1000000 ]; then
    LAST_ID="0"
fi
MAX_ID="$LAST_ID"

# Query all tiers in one DB hit (score >= POOL_THRESHOLD for max coverage)
RESULTS=$(sqlite3 -separator '|' "$DB" "
SELECT
    re.id AS raw_id,
    fs.id AS signal_id,
    fs.score,
    fs.sentiment,
    fs.signal_type,
    fs.categories_json,
    re.author_username,
    re.author_name,
    re.created_at,
    re.source_post_id,
    substr(np.canonical_text, 1, 280)
FROM fact_signals fs
JOIN raw_events re ON fs.raw_event_id = re.id
LEFT JOIN normalized_posts np ON np.raw_event_id = re.id
WHERE re.id > $LAST_ID
  AND fs.score >= $POOL_THRESHOLD
  AND fs.generated_at > datetime('now', '-24 hours')
ORDER BY re.id ASC
LIMIT 50;
" 2>/dev/null)

if [ -z "$RESULTS" ]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') - no new signals, exiting." >> "$TIERED_LOG"
    exit 0
fi

# Three separate message buffers
MAIN_MSG=""
FLASH_MSG=""
FLASH_COUNT=0
MAIN_COUNT=0

# Append to pool file (dedup by id)
POOL_SEEN=$(cat "$POOL_FILE" 2>/dev/null | cut -d'|' -f1 | tr '\n' '|' || echo "")

while IFS='|' read -r raw_id signal_id score sentiment signal_type categories_json author_username author_name created_at post_id text_preview; do
    # Cursor 推进用 raw_events.id（采集进度），不是 fact_signals.id
    MAX_ID="$raw_id"
    SIGNAL_ID="$signal_id"

    # Trim score and extract integer part for comparison
    score_float=$(echo "$score" | xargs)
    score_int=$(echo "$score_float" | awk '{print int($1)}')
    sentiment=$(echo "$sentiment" | LC_ALL=C xargs)
    author_name=$(echo "$author_name" | LC_ALL=C xargs)
    author_username=$(echo "$author_username" | LC_ALL=C xargs)
    categories_json=$(echo "$categories_json" | LC_ALL=C xargs)
    text_preview=$(echo "$text_preview" | LC_ALL=C xargs)
    post_id=$(echo "$post_id" | LC_ALL=C xargs)

    # Basic validation
    if ! [[ "$post_id" =~ ^[0-9]+$ ]]; then continue; fi

    # Hard block: categories=["other"]
    if echo "$categories_json" | grep -q '"other"'; then continue; fi

    # Hard block: pollution patterns
    if echo "$text_preview" | grep -qiE "$FILTER_PATTERNS"; then continue; fi

    # Determine tier
    is_flash=0
    is_force_flash=0
    if echo "$text_preview" | grep -qiE "$FLASH_PATTERNS"; then
        is_flash=1
    fi
    # Macro/估值 override: even ≥80, redirect to flash if forced macro pattern hit
    if echo "$text_preview" | grep -qiE "$FLASH_FORCE_PATTERNS"; then
        is_force_flash=1
    fi

    # Sentiment emoji
    case "$sentiment" in
        bullish) emoji="🟢" ;;
        bearish) emoji="🔴" ;;
        *) emoji="⚪" ;;
    esac

    # Truncate
    if [ ${#text_preview} -gt 200 ]; then
        text_preview="${text_preview:0:200}..."
    fi

    TWEET_URL="https://x.com/${author_username}/status/${post_id}"
    ENTRY="${emoji} **${score}分** | @${author_name}（@${author_username}）
${text_preview}
🔗 ${TWEET_URL}

"

    # Tier routing: macro override wins (even ≥80, macro/估值 content → flash)
    if [ "$is_force_flash" -eq 1 ]; then
        FLASH_MSG="${FLASH_MSG}${ENTRY}"
        FLASH_COUNT=$((FLASH_COUNT + 1))
    elif [ "$score_int" -ge "$MAIN_THRESHOLD" ]; then
        # Main push: ≥80, no macro hit
        MAIN_MSG="${MAIN_MSG}${ENTRY}"
        MAIN_COUNT=$((MAIN_COUNT + 1))
    elif [ "$score_int" -ge "$FLASH_THRESHOLD" ] && [ "$is_flash" -eq 1 ]; then
        # Flash: 60-79 + flash keyword
        FLASH_MSG="${FLASH_MSG}${ENTRY}"
        FLASH_COUNT=$((FLASH_COUNT + 1))
    fi

    # Always append to pool file (dedup)
    if ! echo "$POOL_SEEN" | grep -qF "${SIGNAL_ID}|"; then
        echo "${SIGNAL_ID}|${score}|${sentiment}|${author_name}|${text_preview}|${TWEET_URL}" >> "$POOL_FILE"
    fi

done <<< "$RESULTS"

# Incremental cursor write: commit progress after each signal batch
# Use temp file + atomic move to avoid partial writes
TEMP_FILE="${STATE_FILE}.tmp"
echo "$MAX_ID" > "$TEMP_FILE" && mv "$TEMP_FILE" "$STATE_FILE" || {
    echo "$(date '+%Y-%m-%d %H:%M:%S') - FAIL: could not write state file" >> "$TIERED_LOG"
    exit 1
}

# Send main push
if [ "$MAIN_COUNT" -gt 0 ]; then
    MAIN_MSG="${MAIN_MSG}---
_主推送（≥${MAIN_THRESHOLD}分）| FinAgent v3 | $(date '+%Y-%m-%d %H:%M')_"
    $SLOCK message send --target "$MAIN_TARGET" <<EOF
## 📡 FinAgent 主推送（≥${MAIN_THRESHOLD}分）

${MAIN_MSG}
EOF
fi

# Send flash
if [ "$FLASH_COUNT" -gt 0 ]; then
    FLASH_MSG="${FLASH_MSG}---
_快讯层（${FLASH_THRESHOLD}-${MAIN_THRESHOLD}分+宏观特征）| FinAgent v3 | $(date '+%Y-%m-%d %H:%M')_"
    $SLOCK message send --target "$FLASH_TARGET" <<EOF
## ⚡ FinAgent 快讯层（${FLASH_THRESHOLD}-${MAIN_THRESHOLD}分）

${FLASH_MSG}
EOF
fi

echo "$(date '+%Y-%m-%d %H:%M:%S') - main:$MAIN_COUNT flash:$FLASH_COUNT" >> "$TIERED_LOG"

# === 下游触发：投资分析器 ===
# 当有新信号进入 pipeline 时，触发投资分析（异步，不阻塞推送）
# 仅在有新主推送或快讯时触发，避免空跑
INVEST_ANALYZER="$SCRIPT_DIR/finagent-invest-analyze.sh"
if [ -f "$INVEST_ANALYZER" ] && [ $((MAIN_COUNT + FLASH_COUNT)) -gt 0 ]; then
    (bash "$INVEST_ANALYZER" --apply --push --investrag-push >> "$FINAGENT_LOG_DIR/finagent_invest_analyze_async.log" 2>&1 &)
fi

# End of single execution — launchd will re-trigger in 10 minutes