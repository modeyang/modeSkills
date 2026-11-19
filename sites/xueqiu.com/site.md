---
name: xueqiu.com
description: "How xueqiu.com works: what the agent has learned there"
sites:
  - xueqiu.com
  - www.xueqiu.com
kind: site
learned:
  updated: 2026-11-16
---

## Overview
- 雪球是投资者社交网络与跨市场金融数据平台：A股/港股/美股/基金实时行情、讨论专栏、自选组合与 7x24 快讯。 (✓ 2026-11-16)
- 免登录与登录态双模可用；前端数据拆成行情中台 `stock.xueqiu.com` 与社区中台 `www.xueqiu.com`。 (✓ 2026-11-16)
- 所有公开接口都依赖 Cookie 中的 `xq_a_token`。免登录获取方式：对 `https://xueqiu.com/` 发一次轻量 GET，从响应头 `Set-Cookie` 里取 `xq_a_token`，之后带上该 Cookie 与 `Referer: https://xueqiu.com/` 即可。 (✓ 2026-11-16)
- 行情类接口免登录即可用（只需初始化的 token），无需渲染页面。 (✓ 2026-11-16)

## Page map
- 用户首页：`/`，动态流、关注、自选浮窗、热门帖子。 (✓ 2026-11-16)
- 自选股中心：`/watchlist`（或首页自选栏），沪深/美股/港股自定义分组。 (✓ 2026-11-16)
- 行情中心：`/hq`，跨市场涨跌幅榜、新股日历、板块行情。 (✓ 2026-11-16)
- 个股主页：`/S/{symbol}`（如 `/S/SH600519`、`/S/NVDA`），分时 K 线、盘口、F10 与个股讨论流。 (✓ 2026-11-16)
- 帖子/专栏详情：`/{user_id}/{status_id}`。 (✓ 2026-11-16)
- 7x24 快讯：`/livenews`；全站搜索：`/k?q={query}`；用户主页：`/u/{user_id}`。 (✓ 2026-11-16)

## How to
- 自选股列表：`GET https://stock.xueqiu.com/v5/stock/portfolio/stock/list.json?size=1000&category=1&pid=-1`。`pid` 分组：`-1` 全部、`-110` 沪深、`-120` 港股、`-6` 美股。 (✓ 2026-11-16)
- 批量实时行情：`symbol` 用英文逗号拼接，单次 50~100 只；A股 `SH600519`/`SZ300750`/`BJ899050`，美股 `AAPL`/`.DJI`/`.IXIC`，港股 5 位数字 `00700`/`HKHSI`。 (✓ 2026-11-16)
- 个股讨论：`/query/v1/symbol/search/status.json`，按时间或热度分页；全站热帖走 `/statuses/hot/listV3.json`；帖子回复走 `/statuses/comments.json`。 (✓ 2026-11-16)
- 7x24 快讯：`/statuses/livenews/list.json` 用 `next_max_id` 时间戳游标往前翻页，不是页码。 (✓ 2026-11-16)
- 免登录脚本模板（Node.js）：先 GET `https://xueqiu.com/` 取 `Set-Cookie` 中的 `xq_a_token`，再带 `User-Agent` + `Referer: https://xueqiu.com/` + `Cookie: xq_a_token=<token>;` 调数据接口。 (✓ 2026-11-16)

## Endpoints
- 行情中台（`stock.xueqiu.com`）：
  - 批量报价：`GET /v5/stock/batch/quote.json?symbol={list}&extend=detail`；返回 `data.items[].quote.{current,percent,chg,volume,turnover_rate}`。 (✓ 2026-11-16)
  - 分时：`GET /v5/stock/chart/minute.json?symbol={symbol}&period=1d`。 (✓ 2026-11-16)
  - K 线：`GET /v5/stock/chart/kline.json?symbol={symbol}&begin={ms}&period=day&type=before&count=142`；`period` 支持 `day`/`week`/`month`/`60m`，`type` 支持 `before`/`after`/`normal`。 (✓ 2026-11-16)
  - 热股榜：`GET /v5/stock/hot_stock/list.json?size=10&_type=10&type=10&include=1`，按 1 小时或 24 小时热度排序。 (✓ 2026-11-16)
  - F10 财务指标：`GET /v5/stock/finance/cn/indicator.json?symbol={symbol}&type=all&is_detail=true&count=5`，返回分季度营收、归母净利、扣非净利、毛利率、净利率、ROE。 (✓ 2026-11-16)
- 社区中台（`www.xueqiu.com`）：
  - 全网热帖：`GET /statuses/hot/listV3.json?source=hot&page=1`。 (✓ 2026-11-16)
  - 7x24 快讯：`GET /statuses/livenews/list.json?count=15&max_id={max_id}`；返回 `items[]` 与 `next_max_id`。 (✓ 2026-11-16)
  - 个股讨论：`GET /query/v1/symbol/search/status.json?symbol={symbol}&count=10&page=1&source=all&sort=time`；`source` 取 `all`/`user`，`sort` 取 `time`/`alpha`。 (✓ 2026-11-16)
  - 帖子评论：`GET /statuses/comments.json?id={status_id}&count=20&page=1`。 (✓ 2026-11-16)
  - 全站搜索：`GET /query/v1/search/status.json?q={keyword}&count=10&page=1`。 (✓ 2026-11-16)

## Where the data is
- 全部为 JSON 接口，无 SSR 数据块依赖：行情在 `data.items[].quote`，快讯在 `items[]` + `next_max_id` 游标，热帖/讨论在 `list` 或 `items` 数组内。 (✓ 2026-11-16)
- 快讯分页用游标而非页码：把上一轮 `next_max_id` 作为下一次 `max_id`。 (✓ 2026-11-16)

## Pitfalls
- 域名必须带 `www.` 或 `stock.`：请求裸域 `https://xueqiu.com/statuses/...` 会被 301，部分 HTTP 客户端在重定向时丢 Header 导致失败。 (✓ 2026-11-16)
- 防盗链 Header 缺失即 403：必须带现代浏览器 `User-Agent` 与 `Referer: https://xueqiu.com/`。 (✓ 2026-11-16)
- 代码前缀大小写敏感：沪 `SH`、深 `SZ`、北 `BJ`；小写 `sh600519` 在部分行情接口返回空。 (✓ 2026-11-16)
- 分页模型有三种：快讯 `max_id` 游标、社区 `page`+`count`、K 线 `begin`（毫秒）+ `count`，不要混用。 (✓ 2026-11-16)