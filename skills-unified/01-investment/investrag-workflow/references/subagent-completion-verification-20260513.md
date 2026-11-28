# Subagent 批次执行完成验证（2026-05-13）

## 核心问题

subagent 返回 `status: completed` 或 `timeout` 后，已完成文件的实际存在状态不透明。必须用文件系统验证，不能信任 subagent 的 self-report。

## 验证清单（必须逐项检查）

对每个视频 ID，执行以下 6 项验证：

```bash
# extracted 文件存在
ls ~/INVESTRAG/01_sources/extracted/ | grep "$VIDEO_ID"

# source_index 存在（图片/图文类）
ls ~/INVESTRAG/01_sources/source_index/ | grep "$VIDEO_ID"

# Signal 文件存在（B+/A级）
ls ~/INVESTRAG/03_memory/signals/ | grep "$VIDEO_ID"

# 知识卡 evidence_refs 已更新
grep -l "$VIDEO_ID\|$SOURCE_ID" ~/INVESTRAG/02_knowledge/companies/*.md ~/INVESTRAG/02_knowledge/themes/*.md

# log.md 有新增记录
grep "$VIDEO_ID" ~/INVESTRAG/log.md

# 飞书已推送（message_id 非空）
# → 在飞书会话中验证
```

## 本 session 教训

**批次1 delegate 结果**：
- subagent A 超时(600s)：extracted 已创建×5，Signal 未建、飞书未推、知识卡未更
- subagent B max_iterations：报告"0个视频可处理"，实际是视频从未被 monitor 采集入库（state.json 有记录但 SQLite 无记录）

**关键发现**：`monitor latest --all` 更新 `state.json`，但**不预插视频到 SQLite**。只有 `INSERT OR IGNORE` 或 dashboard API 才写入 SQLite。因此 `UPDATE ... WHERE video_id=?` 永远返回 0 rows——这**不是错误**，是正常行为。

## 修复模式

当 subagent 返回后发现链路断裂（如 Signal 未建）：

1. **直接在本会话完成**，不重新派生 subagent
2. 用 `write_file` 创建 Signal 文件
3. 用 `send_message` 推送飞书
4. 用 `patch` 更新知识卡
5. 用 `terminal >> log.md` 追加记录

## 快速验证命令（批量）

```bash
# 批量验证一批 video_id 的链路完整性
for vid in 7638904443748044070 7638549393909599539 7639037547255229115; do
    echo "=== $vid ==="
    echo -n "extracted: "; ls ~/INVESTRAG/01_sources/extracted/ | grep "$vid" | head -1
    echo -n "signal: "; ls ~/INVESTRAG/03_memory/signals/ | grep "$vid" | head -1
    echo -n "log: "; grep -l "$vid" ~/INVESTRAG/log.md | head -1
done
```
