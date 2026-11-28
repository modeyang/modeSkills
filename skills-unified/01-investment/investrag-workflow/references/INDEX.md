# References Index

> 按场景三维索引。Agent 按需加载，不全部读取。

## 按步骤

| 步骤 | 需要的 Reference |
|------|-----------------|
| Step 1 评级 | `rating-criteria.md`（待阶段 2 建） |
| Step 2 Derive | `article-to-stock-derivation-20260513.md`, `derive-without-named-tickers-3tier-candidate-mapping-20260605.md`, `industry-analysis-derive-trigger-20260520.md` |
| Step 3 Verify | `company-code-error-patterns-20260520.md`, `hithink-inline-env-derive-pattern-20260602.md`, `kb-verify-priority-chain-20260521.md` |
| Step 4 Extracted | `batch-write-pattern-20260513.md`, `batch-source-index-20260511.md` |
| Step 5 KB 卡 | `code-anchored-company-card-patch-20260608.md`, `company-card-code-name-consistency-20260611.md`, `company-evaluation-workflow.md`, `multi-company-card-patch-20260523.md` |
| Step 6 Signal | `signal-differentiation-20260605.md`, `same-day-same-topic-signal-integration-20260531.md`, `signal-decision-matrix.md`（待阶段 2 建） |
| Step 7 推送 | `feishu-push-in-cron-20260511.md` |

## 按平台

| 平台 | Reference |
|------|----------|
| 抖音 | `douyin-video-parser-invocation-and-subagent-20260518.md`, `douyin-stock-theme-confirmation-ingest.md`, `douyin-asr-stock-term-normalization.md`, `douyin-transcript-typo-mapping-20260528.md`, `douyin-transcript-rule-extraction-fallback-20260515.md` |
| 微信 | `wechat-article-intake-20260510.md`, `wechat-industry-material-ingest.md`, `wechat-article-company-name-verification-20260517.md`, `wechat-mmbiz-url-stripping.md`, `wechat-opencli-web-read-20260519.md`, `wechat-text-signal-direct-ingest-20260519.md`, `wechat-unicode-path-resolution-20260522.md` |
| 雪球 | `xueqiu-article-intake-20260518.md`, `xueqiu-article-trim-and-naming-20260605.md`, `xueqiu-structured-stock-list-ingest-20260610.md` |
| X/Twitter | `x-twitter-article-extraction-opencli-20260516.md`, `x-twitter-article-opencli-extraction-20260601.md`, `x-twitter-full-text-media-intake-20260607.md`, `x-twitter-image-tweet-extraction-20260517.md` |

## 按问题

| 问题类型 | Reference |
|---------|----------|
| YAML 损坏 | `yaml-frontmatter-corruption-sources-20260515.md`, `yaml-frontmatter-multi-corruption-recovery-20260605.md` |
| OCR/图片 | `ocr-tool-alternatives.md`, `ocr-to-signal-pipeline.md`, `ocr-script-config.md`, `mmx-vs-tesseract-tool-choice-20260514.md`, `mcp-vision-vs-cli-mmx-20260610.md`, `kimi-vision-ocr-assets.md` |
| 批量处理 | `batch-pending-signal-aggregation-20260621.md`, `batch-signal-creation-from-pending-candidates-20260621.md`, `cron-mode-batch-processing-20260602.md`, `cron-image-dedup-company-card-evidence-20260602.md` |
| 公司卡操作 | `company-evaluation-workflow.md`, `bulk-company-card-patch-fd-ulimit-20260602.md` |
| A 级长文 | `a-level-structured-article-workflow-20260606.md` |
| 横向对比 | `comparative-stock-analysis-ingest.md` |
| KB 运维 | `investrag-frontmatter-conventions-20260510.md`, `kb-company-naming-two-patterns-20260521.md`, `preflight-audit-verification-20260430.md`, `preflight-audit-verification-20260501.md` |
