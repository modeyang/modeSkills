# State Confusion: "Monitor Processed" ≠ "INVESTRAG Ingested"

**Date**: 2026-05-13
**Trigger**: 财经博主监控 cron job 检测到 80 个新视频，但输出全是 0 字节，知识库实际未入库

---

## The Fundamental Confusion

```
monitor latest --all
    ↓
state.json updated ("videos marked as seen")
    ↓
new_videos = 0  ← 看起来没有新视频了
    ↓
cron job 以为无事发生，跳过处理
    ↓
80个视频：state.json = seen，INVESTRAG = empty
```

**根因**：`monitor latest` 的 `new_videos` 是"相对于上次 state.json 的新视频"，不是"已经入库 INVESTRAG 的视频"。

---

## Two Independent State Machines

| 系统 | 状态文件 | 含义 |
|------|---------|------|
| douyin-monitor | `state.json` | "我看过这个视频" |
| INVESTRAG | `01_sources/extracted/` 等 | "这个视频已经入库" |

这两个状态**完全独立**，不会互相感知。

---

## How to Check If Videos Actually Entered INVESTRAG

```bash
# 方法1：检查 extracted 目录的抖音文件
ls -lt ~/INVESTRAG/01_sources/extracted/ | grep -i "douyin" | head -10

# 方法2：检查 Signal 新建时间
ls -lt ~/INVESTRAG/03_memory/signals/ | grep "2026-05-1" | head -10

# 方法3：grep 视频标题关键词
grep -rl "玻璃基板" ~/INVESTRAG/01_sources/extracted/ 2>/dev/null
```

---

## Correct Mental Model

```
monitor latest --all
    ↓ 检测到 N 个新视频
    ↓ state.json 在同一次执行内更新
    ↓ 输出 new_videos = N
    
    但是：investrag workflow 可能根本没执行（prompt 逻辑问题）
    
结果：
- state.json: 视频已标记为 seen
- INVESTRAG: 视频不在库中
- 下次 cron: new_videos = 0，跳过
```

---

## 修复策略

**短期**：手动重新处理被漏录的视频（从 state.json 或 extracted 文件名反查）

**长期**：cron job prompt 必须包含"入库确认"步骤，不能依赖 `new_videos = 0` 作为"已入库"的依据
