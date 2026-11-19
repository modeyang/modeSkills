---
name: robo.datayes.com
description: "How robo.datayes.com works: what the agent has learned there"
sites:
  - robo.datayes.com
kind: site
learned:
  runs: 5
  updated: 2026-11-15
---

## Overview
- 通联数据旗下的智能股票投研平台（萝卜投研），提供研报检索与阅读、宏观预测、指标库、财务对比与量化研究（优矿）。 (✓ 2026-11-15)
- 前端为基于 React 的单页应用（SPA），数据接口由网关 `gw.datayes.com` 提供，免登录或持 Cookie 会话可调取大量研报与宏观数据。 (✓ 2026-11-15)
- 建议优先采用 OpenCLI `robo` 适配器或网关 API 免渲染读取结构化数据（响应 ~1s）；查阅研报原文 PDF 或可视化走势图表时使用浏览器操作。 (✓ 2026-11-15)

## Page map
- 首页：`/`，展示热门策略观点、财经早餐资讯流、今日沪深300涨跌预测概率、全站搜索入口。 (✓ 2026-11-15)
- 投资工具箱：`/v2/navigation`，全站功能总览，涵盖资讯、数据、证券管理、股票分析、投研工具与量化。 (✓ 2026-11-15)
- 研报精选：`/v2/selection`，最新与推荐研报流，支持行业筛选。 (✓ 2026-11-15)
- 快看研报：`/v2/fastreport`（默认宏观重定向至 `/v2/fastreport/macro?subType=不限&induName=`），研报高级检索库，支持 13 大类菜单、机构、分析师、时间范围、页数与子类型筛选。 (✓ 2026-11-15)
- 研报详情：`/v2/details/report/{id}`，结构化摘要与论点、发布机构与分析师、原文 PDF 预览与下载。 (✓ 2026-11-15)
- 大盘预测：`/v2/macro_forecast`，沪深300未来一月上涨概率择时模型、10年期国债收益率均衡模型走势。 (✓ 2026-11-15)
- 指标库：`/v2/landing/indicator_library`，中国宏观、行业经济、国际宏观、特色数据、市场行情与公司数据指标树。 (✓ 2026-11-15)
- 宏观经济看板：`/v2/landing/macrogrp`；行业经济看板：`/v2/landing/industrygrp`；市场统计：`/v2/landing/marketgrp`。 (✓ 2026-11-15)
- 自选股票：`/v2/landing/secpool_private`；股票财务分析：`/finance?stockName={name}`；PE/PB Bands：`/v2/landing/peband`。 (✓ 2026-11-15)
- 分析师预期：`/v2/landing/analyst_expect`；量化实验室：`/uqer/labs`。 (✓ 2026-11-15)

## How to
- 研报检索：优先执行 `opencli robo report search --query <关键词> --type <类型>` 或请求 API；浏览器中访问 `/v2/fastreport` 组合筛选。 (✓ 2026-11-15)
- 查看研报详情与原文：优先通过 `opencli robo report detail --id <id>` 获取摘要及情绪；或浏览器导航至 `/v2/details/report/{id}` 点击“打开原文PDF”。 (✓ 2026-11-15)
- 获取研报分类列表：优先调用 `opencli robo report types`，返回 13 大类及其子分类树。 (✓ 2026-11-15)
- 浏览首页信息流：优先调用 `opencli robo feed list` 获取精选动态、早报与策略，通过 `opencli robo feed item --id <id>` 查看全文。 (✓ 2026-11-15)
- 获取大盘择时预测：优先调用 `opencli robo feed watch` 或访问 `/v2/macro_forecast` 读取沪深300上涨概率及国债利率信号。 (✓ 2026-11-15)
- 查询个股研报情绪：调用 `opencli robo report sentiment --stock <代码> --days <天数>`。 (✓ 2026-11-15)
- 快速初始化环境：浏览器自动化如仅需 Cookie 会话，导航至 `/robots.txt` 即可轻量完成，避免 SPA 前端大包加载。 (✓ 2026-11-15)

## Endpoints
- 研报综合检索：`GET https://gw.datayes.com/rrp_adventure/web/search?type=1&query={query}&reportType={type}&pageNow=1&pageSize=20`。必需参数 `type=1` 与 `query`（无关键词时传空字符串 `""`）；可选参数 `reportType`（中文分类名）、`industry`、`orgName`、`secCodeList`、`pubTimeStart`、`pubTimeEnd`、`pageNow`、`pageSize`、`sortOrder`。 (✓ 2026-11-15)
- 研报全分类体系：`GET https://gw.datayes.com/rrp_adventure/researchQuickReport/getReportClassification`。返回 13 大类及全部子分类映射。 (✓ 2026-11-15)
- 研报核心观点与情绪：`GET https://gw.datayes.com/rrp_adventure/researchQuickReport/getReportSentiment?reportId={id}`。返回核心观点结构化摘要及正负情绪倾向。 (✓ 2026-11-15)
- 个股研报情绪时序：`GET https://gw.datayes.com/rrp_adventure/report-quickly-glance/stock-sentiments?stockId={code}&from={YYYY-MM-DD}&to={YYYY-MM-DD}`。 (✓ 2026-11-15)
- 热门研报机构统计：`GET https://gw.datayes.com/rrp_adventure/web/externalReport/hotResearchStat?type={type}&pageSize={size}`。 (✓ 2026-11-15)
- 首页信息流列表：`GET https://gw.datayes.com/rrp_mammon/web/feed/list?page={page}&size={size}`。 (✓ 2026-11-15)
- 资讯帖子正文：`GET https://gw.datayes.com/rrp_mammon/web/feed?id={id}`。 (✓ 2026-11-15)
- 大盘择时预测：`GET https://gw.datayes.com/rrp_adventure/web/market/watch`。 (✓ 2026-11-15)

## Where the data is
- 研报列表页中的链接为相对路径 `details/report/{id}`，但在 SPA 客户端解析后的完整真实路径为 `/v2/details/report/{id}`。 (✓ 2026-11-15)
- 研报摘要：详情页 DOM 中的 `.ant-radio-button-wrapper-checked` 对应“摘要”面板，正文段落包含分部门论点与核心结论。 (✓ 2026-11-15)
- 原文 PDF：详情页包含“打开原文PDF”按钮与内置 PDF 预览器。 (✓ 2026-11-15)
- 大盘走势概率：DOM 中展示为预期上涨概率环形/仪表盘组件，接口数据直接挂载在 `web/market/watch` 返回的 JSON 中。 (✓ 2026-11-15)

## Pitfalls
- SPA 路由前缀陷阱：研报详情等深层链接在浏览器中导航时必须保留 `/v2/` 前缀（如 `/v2/details/report/9511371`）；若省略 `/v2/`（如直接访问 `/details/report/9511371`），页面内部路由会失效并重定向回根路径 `/`。 (✓ 2026-11-15)
- 参数字段命名反直觉：在 `/rrp_adventure/web/search` 接口中，`reportType` 对应的是中文分类名（例如“宏观研究”、“行业研究”），而英文缩写标识（如 `macro`, `INDUSTRY`）对应的是 `reportTypeAlias`。 (✓ 2026-11-15)
- 检索必传 query 参数：`web/search` 接口即使不设关键词过滤，也必须传入 `query=""`，缺省该参数会导致接口报错。 (✓ 2026-11-15)
- 情绪数据稀疏性：部分研报未计算机器情绪，调用 `getReportSentiment` 返回 `code: -1` 属于正常无数据状态，不代表服务异常。 (✓ 2026-11-15)
- 行业过滤为自由文本：`web/search` 的 `industry` 参数支持文本模糊匹配（如“半导体”或“电子”），无需严格遵守枚举代码。 (✓ 2026-11-15)
