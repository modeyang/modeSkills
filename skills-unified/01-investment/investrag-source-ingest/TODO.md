# investrag-source-ingest TODO

## Done (2026-07-05)

- [x] douyin inline env injection（修复 --env-file 失效，三级降级读取）
- [x] douyin no-fallback strategy（删除无效降级链，失败写 failed_douyin.json）
- [x] douyin failure recording（结构化 JSON，供 harness agent 审计）
- [x] harness bootstrap（AGENTS.md + feature_list.json + init.sh）

## Backlog

- [ ] RSS 深度正文提取（后续开发）
  - 背景：当前 `rss_feed` 对 `https://xueqiu.com/hots/topic/rss` 已可稳定提取条目列表（标题/URL/日期），但未展开每条正文。
  - 目标：实现二段式链路：先取 feed 条目，再并行抓取每条文章正文并清洗。
  - 验收标准：
    1. 输出包含每条文章的标题、链接、发布时间、正文摘要/正文。
    2. 可配置抓取条目数（如 topN）。
    3. 单条失败不影响整体（降级与错误记录）。
    4. 回归测试覆盖雪球 RSS 示例链接。

