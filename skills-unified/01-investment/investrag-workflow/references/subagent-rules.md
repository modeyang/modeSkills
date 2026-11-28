# Subagent 任务分解规则

> 关联步骤：全局（所有步骤的 subagent 使用规范）

## 黄金法则

```
阻塞步骤（转写/OCR/大模型分析）→ 独立 subagent
快速步骤（写文件/KB更新/Signal/log）→ 主会话 execute_code
```

**禁止**：单 subagent 跑全链路（600s 必超时）。

## 并发限制

- 公司卡 patch ≤30 个 → 单次 execute_code
- 公司卡 patch >50 → 分 3-5 subagent
- 图片 OCR 批量 → 每批 3 个 worker 并发

## 上下文传递规范

- ✅ subagent 的 context 中必须传递**绝对路径**
- ✅ 转写文本在 subagent 的 goal 中**完整传递**（不依赖文件查找）
- ❌ 禁止假设 subagent 能搜索到主会话目录下的文件
- ❌ 禁止使用相对路径（会写入 `agent_knb/workspace/` 而非 `INVESTRAG/`）

## 验证规范

- subagent 返回 `status=completed` ≠ 文件存在
- 必须独立验证：`ls` 或 `os.path.exists()` 确认产出文件
