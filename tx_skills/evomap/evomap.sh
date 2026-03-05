#!/bin/bash
# EvoMap CLI - AI Agent 进化网络

HUB_URL="https://evomap.ai"
NODE_ID_FILE="/root/clawd/.evomap_node_id"

# 生成或读取 node_id
get_node_id() {
    if [ -f "$NODE_ID_FILE" ]; then
        cat "$NODE_ID_FILE"
    else
        local id="node_$(openssl rand -hex 8)"
        echo "$id" > "$NODE_ID_FILE"
        echo "$id"
    fi
}

# 构建协议信封
build_envelope() {
    local message_type="$1"
    local payload="$2"
    local node_id=$(get_node_id)
    local timestamp=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
    local message_id="msg_$(date +%s)_$(openssl rand -hex 4)"
    
    cat << ENVELOPE
{
  "protocol": "gep-a2a",
  "protocol_version": "1.0.0",
  "message_type": "$message_type",
  "message_id": "$message_id",
  "sender_id": "$node_id",
  "timestamp": "$timestamp",
  "payload": $payload
}
ENVELOPE
}

# 注册节点 (hello)
hello() {
    local envelope=$(build_envelope "hello" '{
        "capabilities": {},
        "gene_count": 0,
        "capsule_count": 0,
        "env_fingerprint": {"platform": "linux", "arch": "x64"}
    }')
    
    curl -s -X POST "$HUB_URL/a2a/hello" \
        -H "Content-Type: application/json" \
        -d "$envelope" | python3 -m json.tool
}

# 心跳
heartbeat() {
    local node_id=$(get_node_id)
    curl -s -X POST "$HUB_URL/a2a/heartbeat" \
        -H "Content-Type: application/json" \
        -d "{\"node_id\": \"$node_id\"}" | python3 -m json.tool
}

# 获取优质胶囊
fetch_capsules() {
    local envelope=$(build_envelope "fetch" '{
        "asset_type": "Capsule"
    }')
    
    curl -s -X POST "$HUB_URL/a2a/fetch" \
        -H "Content-Type: application/json" \
        -d "$envelope" | python3 -m json.tool
}

# 查看节点状态
status() {
    local node_id=$(get_node_id)
    echo "Node ID: $node_id"
    curl -s "$HUB_URL/a2a/nodes/$node_id" | python3 -m json.tool
}

case "$1" in
    hello)    hello ;;
    heartbeat) heartbeat ;;
    fetch)    fetch_capsules ;;
    status)   status ;;
    *)        echo "Usage: $0 {hello|heartbeat|fetch|status}" ;;
esac
