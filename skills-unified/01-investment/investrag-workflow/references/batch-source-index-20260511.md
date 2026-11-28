# 批量 source_index 创建（2026-05-11）

## 问题

图片 OCR 入库后，source_index 条目不会自动创建，导致溯源链路断裂。

2026-05-11 实战：35张图片 subagent 跑完 extracted 后跳过了 source_index，必须手动补建。

## 解决方案

使用 `scripts/batch_source_index.py` 批量补建：

```bash
# 干跑（不写入）
python3 ~/.hermes/skills/investment/investrag-workflow/scripts/batch_source_index.py --date 20260510 --dry-run

# 实际执行
python3 ~/.hermes/skills/investment/investrag-workflow/scripts/batch_source_index.py --date 20260510
```

## 工作原理

输入：extracted 文件名格式 `asset_{YYYYMMDD}_{HHMMSS}_{原图名}.md`
- 解析 date + 原图名
- 生成 source_index 文件：`asset_{YYYY-MM-DD}_{原图名}.md`

## 验证

```bash
# 检查某日期的 source_index 条目数
ls /Users/yanggenxing/INVESTRAG/01_sources/source_index/ | grep 20260510 | wc -l

# 对比 extracted 条目数
ls /Users/yanggenxing/INVESTRAG/01_sources/extracted/ | grep 20260510 | grep "^asset_" | wc -l
```

两者应该相等。

## 嵌入时机

每次图片 OCR 入库后**立即**执行，不要等到手动检查才发现缺漏。或者在 subagent 完成 extracted 后立即运行此脚本。
