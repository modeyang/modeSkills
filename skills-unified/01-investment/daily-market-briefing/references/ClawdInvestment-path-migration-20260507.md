# ClawdInvestment 路径迁移记录（2026-05-07）

> 根因：韭菜公社图片OCR cron job 硬编码了旧路径 `~/ClawdInvestment/INVESTRAG/`，而非使用 INVESTRAG 根目录绝对路径

---

## 目录演进史

| 时期 | 路径 | 说明 |
|------|------|------|
| 早期 | `/Users/yanggenxing/ClawdInvestment/INVESTRAG/` | NFS共享存储 + git repo |
| 中期 | `/Users/yanggenxing/agent_knb/INVESTMENT/INVESTRAG/` | agent内嵌副本（重复，已删除） |
| 现在 | `/Users/yanggenxing/INVESTRAG/` | **唯一正确路径**，git repo `ClawdInvestment` |

## 迁移内容（ClawdInvestment → INVESTRAG）

| 内容 | 状态 |
|------|------|
| `01_sources/research/daily/05/01-05/07` | ✅ 已迁移 |
| `02_knowledge/themes/光伏.md` | ✅ 已迁移 |
| `03_memory/signals/signal_20260501_光伏BC集采.md` | ✅ 已迁移 |
| `memory/*.md` | ✅ 与agent_knb/memory重复，已废弃 |

## 受影响的技能

| 技能 | 状态 |
|------|------|
| `daily-market-briefing` | ✅ 已修复（SKILL.md中3处旧路径已更正） |
| `investrag-workflow` | ✅ 已是正确路径（`/Users/yanggenxing/INVESTRAG/`） |
| `investment-signal-gap-check` | ✅ 已是正确路径 |

## 修复方法

**已删除** `/Users/yanggenxing/ClawdInvestment/`（全部内容已迁移）

**仍在使用的正确路径**：
```
/Users/yanggenxing/INVESTRAG/
```

## 验证命令

```bash
# 确认无残留ClawdInvestment写入
ls /Users/yanggenxing/ClawdInvestment 2>/dev/null && echo "⚠️ 仍有残留" || echo "✅ 已清空"

# 确认INVESTRAG文件完整
ls /Users/yanggenxing/INVESTRAG/01_sources/research/daily/ | grep -E "2026050[1-7]" | wc -l
```
