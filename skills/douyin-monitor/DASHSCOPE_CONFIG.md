# 阿里百炼 API Key 配置

## 当前配置

```
DASHSCOPE_API_KEY = sk-4f186c2918f04402aac4eac0f8fcc813
```

## Key 信息

| 项目 | 值 |
|------|-----|
| **Key** | `sk-4f186c2918f04402aac4eac0f8fcc813` |
| **格式** | ✅ 正确（以 `sk-` 开头）|
| **来源** | 用户配置 |
| **配置时间** | 2026-03-06 00:50 |
| **配置位置** | `~/.claude/mcp.json` (video-parser MCP) |

## 测试结果

| 测试项目 | 状态 | 说明 |
|---------|------|------|
| **API 连通性** | ✅ 通过 | 返回 200 状态码 |
| **任务提交** | ✅ 通过 | 成功创建 ASR 任务 |
| **Key 有效性** | ✅ 有效 | 非 401 错误 |

## 配置位置

### 1. MCP 配置
```json
// ~/.claude/mcp.json
{
  "mcpServers": {
    "video-parser": {
      "command": "uvx",
      "args": ["wanyi-watermark"],
      "env": {
        "DASHSCOPE_API_KEY": "sk-4f186c2918f04402aac4eac0f8fcc813"
      }
    }
  }
}
```

### 2. douyin-monitor Skill
```python
# ~/.agents/skills/douyin-monitor/douyin_monitor.py
DASHSCOPE_API_KEY = "sk-4f186c2918f04402aac4eac0f8fcc813"
```

## 使用方法

### 解析抖音视频并提取语音

```bash
# 使用 douyin-parser skill（通过 MCP）
输入：解析这个抖音视频 https://v.douyin.com/xxx/

# 或使用 douyin-monitor skill
python3 ~/.agents/skills/douyin-monitor/douyin_monitor.py <博主 ID>
```

### 测试 API Key

```bash
python3 /tmp/test_new_dashscope_key_v2.py
```

## 注意事项

1. **Key 安全**: 不要将此 Key 提交到 Git 仓库
2. **使用限额**: 注意 DashScope 的 API 调用限额
3. **有效期**: 定期检查 Key 是否有效
4. **ASR 延迟**: 语音识别可能需要较长时间处理（10-30 秒）

## 更新记录

| 日期 | 操作 | Key |
|------|------|-----|
| 2026-03-06 | 配置新 Key | `sk-4f186c2918f04402aac4eac0f8fcc813` |
| 2026-03-05 | 旧 Key（无效） | `sk-sp-fda49afebe514b3b8148451fcfb3f053` |

---

**更新时间**: 2026-03-06 00:50
