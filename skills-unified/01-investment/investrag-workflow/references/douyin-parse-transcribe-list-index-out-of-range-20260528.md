# 抖音 video-parser "list index out of range" 双重失败模式（2026-05-28）

## 错误模式

```bash
# parse --json 返回
{"status": "error", "error": "抖音视频解析失败: list index out of range；兜底解析失败：未从页面中发现可用的视频直链"}

# transcribe 也返回
❌ list index out of range
exit code 0
```

**关键区别**：此模式中 `list index out of range` 出现在 parse 阶段（视频URL提取失败），而非只在 transcribe 阶段。

## 与 task_id 错误的区别

| 错误模式 | 发生阶段 | 根因 |
|---------|---------|------|
| `task_id` | 仅 transcribe | 阿里云 ASR 后端 down，parse 可能仍成功 |
| `list index out of range` | parse + transcribe 双失败 | 视频短链接解析失败（URL已失效或页面结构变化） |

## 恢复流程

```
parse --json → {"status": "error", "error": "list index out of range"}
  → skip transcribe（视频流都拿不到）
  → 直接触发 news-search fallback
```

## news-search 恢复命令

```bash
TRACE_ID=$(python3 -c "import secrets; print(secrets.token_hex(32))")
API_KEY=$(grep IWENCAI_API_KEY ~/.config/openclaw/env | cut -d= -f2 | tr -d '" ')
curl -s -X POST "https://openapi.iwencai.com/v1/comprehensive/search" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $API_KEY" \
  -H "X-Claw-Call-Type: normal" \
  -H "X-Claw-Skill-Id: news-search" \
  -H "X-Claw-Skill-Version: 1.0.0" \
  -H "X-Claw-Plugin-Id: none" \
  -H "X-Claw-Plugin-Version: none" \
  -H "X-Claw-Trace-Id: $TRACE_ID" \
  -d '{"channels": ["news"], "app_id": "AIME_SKILL", "query": "视频标题关键词 投资 2026"}' \
  | python3 -c "import json,sys; d=json.load(sys.stdin); items=d if isinstance(d,list) else d.get('data',d.get('result',[])); print(f'Got {len(items)} results'); [print(i.get('title','NO TITLE')[:80], '|', i.get('summary','')[:150]) for i in items[:5]]"
```

## 2026-05-28 实战案例

| 视频 | 标题 | 结果 |
|------|------|------|
| 7644561370122844849 | 台积电3纳米涨价15% | ✅ news-search 恢复，B级，台股无A股Signal |
| 7644567535103160741 | 段永平举牌泡泡玛特 | ✅ news-search 恢复，B+级，港股无A股Signal |
| 7644531217614569659 | 茅台30亿回购注销 | ✅ news-search 恢复，B级，茅台A股但评级B无Signal |

**共同点**：3个视频均通过"涨价/举牌/回购"等事件关键词在 news-search 获得高命中率和完整内容恢复。

## 结论

`video-parser list index out of range` 无论发生在 parse 还是 transcribe 阶段，news-search（同花顺问财）都是唯一可靠恢复路径。Tavily 在同场境下全面 429（配额耗尽），不可依赖。