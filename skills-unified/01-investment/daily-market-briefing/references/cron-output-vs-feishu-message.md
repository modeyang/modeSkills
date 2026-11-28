# Cron 输出 vs 飞书消息的路径区分

> 来源：2026-05-15 session 确认，2026-06-15 SCHEMA v2.0 路径对齐

## 输出路径（SCHEMA v2.0 — 统一 research/daily）

所有盘前文件统一存放在 `01_sources/research/daily/YYYY-MM-DD/`：

| 路径 | 内容 | 格式 | 生成方式 |
|------|------|------|---------|
| `01_sources/research/daily/YYYY-MM-DD/韭研公社_YYYYMMDD.md` | 原始韭研公社文章 | Markdown | cron job `f285c8abe80b` 自动生成 |
| `01_sources/research/daily/YYYY-MM-DD/韭研公社_YYYYMMDD_图片OCR分析.md` | 图片OCR提取 | Markdown | 同上 |
| `01_sources/research/daily/YYYY-MM-DD/韭研公社_YYYYMMDD_投资分析.md` | 投资分析报告 | Markdown | 同上 |
| `01_sources/research/daily/YYYY-MM-DD/YYYY-MM-DD.md` | 盘前扫描整合版 | Markdown | cron 生成或手动构建 |

## 构建顺序（2026-06-15 SCHEMA v2.0 更新）

1. 检查 cron 输出 `01_sources/research/daily/YYYY-MM-DD/韭研公社_YYYYMMDD.md` 是否存在（有则直接使用，无则用浏览器抓取韭研公社）
2. 读取原始文章 + 扫描 Signal 库（A/B+级，近7日） + 读昨日 research/daily 下最近的扫描报告
3. 手动构建 `01_sources/research/daily/YYYY-MM-DD/YYYY-MM-DD.md`（整合版盘前扫描）
4. 发送飞书
5. Git commit：`git add 01_sources/research/daily/YYYY-MM-DD/ && git commit -m "phase-YYYYMMDD: ..."`

## 飞书消息格式规范

- 500字以内，列表格式
- 🔥 标注机会点，⚠️ 标注风险点
- 不发送中间分析过程，只发最终整合版

## 飞书消息格式规范

- 500字以内，列表格式
- 🔥 标注机会点，⚠️ 标注风险点
- 不发送中间分析过程，只发最终整合版
- 直接从命令行 heredoc 传递 markdown，不需要写临时文件

## 关键更新（2026-05-29）

- cron job `d9a9312823d3` 是 finagent 晨间汇总的包装，不是 `daily_premarket.main`
- finagent 自 2026-05-11 起已改用缓存报告，内容可能比当天提前一天
- 当韭研公社当天未发布盘前纪要时（常见于周五/节假日前），仍须完成整合，直接用 cron 输出+Signal 库+热点构建