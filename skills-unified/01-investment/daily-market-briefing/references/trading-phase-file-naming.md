# 交易阶段文件命名规范

> 版本: v1.0 | 日期: 2026-06-16 | 来源: SCHEMA v2.0 + README.md

## 目录结构

所有每日投资文件统一存放在 `01_sources/research/daily/YYYY-MM-DD/` 子目录中。

## 命名规则

1. **文件名不带日期** — 日期由父目录 `YYYY-MM-DD/` 表达
2. **特殊文件例外** — 来源层原始抓取保留日期后缀（`juyangongshe_YYYYMMDD.md`）
3. **MD + JSON 成对** — 重要文件同时提供 `.md`（人读）和 `.json`（机器消费）
4. **YAML frontmatter 必填** — `date`, `phase`, `created`, `source`, `job_id`

## 阶段文件清单

### 盘前（pre_market）07:00 - 09:25

| 文件名 | 内容 | Cron Job |
|--------|------|----------|
| `pre_market.md` | 整合版盘前分析 | f285c8abe80b (7:30) → 82be8e339ab6 (8:00 覆盖) |
| `pre_market.json` | 盘前数据 payload | — |
| `open_call.md` | 开盘竞价观察 | — |

### 盘中（intraday）09:30 - 14:57

| 文件名 | 内容 | Cron Job |
|--------|------|----------|
| `intraday_sectors.md` | 板块轮动、资金流向 | — |
| `intraday_news.md` | 重大政策/事件/公告 | — |
| `intraday_holdings.md` | 持仓盘中异动 | a81393e086e9 (16:00) |
| `alerts.md` | 异动告警汇总 | a81393e086e9 (16:00) |
| `news_scan.md` | 抖音财经内容扫描 | 04df0273e346 (每小时) |

### 尾盘（eod）14:57 - 15:30

| 文件名 | 内容 | Cron Job |
|--------|------|----------|
| `eod_plan.md` | 次日交易计划 | — |
| `eod_plan.json` | 尾盘数据 payload | — |

### 盘后（review）15:00 -

| 文件名 | 内容 | Cron Job |
|--------|------|----------|
| `review.md` | 当日交易复盘 | — |
| `holdings.md` | 收盘持仓快照 | — |
| `holdings.json` | 持仓结构化数据 | — |
| `trades.md` | 当日交易明细 | — |
| `trades.json` | 交易结构化数据 | — |

### 来源层原始文件（带日期后缀）

| 文件名 | 内容 |
|--------|------|
| `juyangongshe_YYYYMMDD.md` | 韭研公社原始文章 |
| `juyangongshe_YYYYMMDD_ocr.md` | 图片 OCR 提取 |
| `juyangongshe_YYYYMMDD_analysis.md` | 韭研公社投资分析 |
| `four_papers.md` | 四大证券报头版 |
| `sector_deep_dive.md` | 板块深度分析 |

## Frontmatter 模板

```yaml
---
date: 2026-06-16
phase: pre_market          # pre_market | open_call | intraday | eod | review
created: 2026-06-16T07:30:00+08:00
source: cron               # cron | skill | manual
job_id: f285c8abe80b
skill: daily-market-briefing
---
```

## Git 约束

- 以 `YYYY-MM-DD/` 目录为单位 stage
- 一个交易日一个 commit
- 提交信息：`pre_market: 盘前分析 YYYY-MM-DD` / `intraday: 持仓异动 YYYY-MM-DD` / `review: 复盘 YYYY-MM-DD`
