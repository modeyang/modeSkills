# Content Audit Harness

`scripts/v3/ops/content_audit.py` 是 FinAgent 已入库推文内容的唯一修复入口。它重放 SQLite 中的 `raw_events.raw_json`，因此不重新访问 X，也不创建新的 raw event、signal 或报告水位线。

## 生命周期

1. `preflight` 验证 scheduler 所用 Python、Pillow、pytesseract、Tesseract、`chi_sim+eng` 与 SQLite。
2. `audit` 只读列出每个正文、链接、图片和视频案例的状态、证据、原因与可重试性；`--incomplete` 严格限制为已有完整度缺口或未计算完整度的推文。
3. `dry-run --target-db` 将生产库复制到指定隔离库并完成模拟；审阅 JSON 输出后才能进入下一步。
4. `apply --apply` 分批更新生产库，并写入 `content_remediation_cases`。`--resume` 保存已处理 `raw_event_id`，支持安全续跑。
5. `health` 汇总依赖、未算完整度的标准化内容和 remediation 状态，供 healthcheck 调用。

## 状态契约

- `resolved`：正文或媒体已形成可用证据。
- `retryable`：网络、下载、OCR 或转写失败，可再次执行。
- `deferred`：受日常预算限制而延后，不能冒充抓取失败。
- `terminal`：能力被明确关闭或依赖不可用，需要先修运行环境。

`canonical_text` 继续仅用于去重。解析正文存于 `content_enrichments.content_resolution_json`，其中包含来源（原文、卡片、外链、OCR、视频、长帖）、解析文本和是否需复评。历史报告不可改写；仅恢复出新增内容的帖子会标记 `requires_rescore`，留给显式复评流程。

## 验证

```bash
python3 -m unittest discover -s scripts/v3/tests -p 'test_*.py'
python3 scripts/v3/ops/content_audit.py preflight
python3 scripts/v3/ops/content_audit.py dry-run --limit 100 --target-db /tmp/finagent-content-audit.db
python3 scripts/finagent-monitor-v3-healthcheck.sh
```

验收前检查：依赖缺失不得标为 `image_ocr_failed`；预算延后不得标为 `link_fetch_failed`；URL-only 帖必须显示 `text_url_only`、`text_media_pending` 或恢复后的正文来源，而非笼统 `text_missing`。
