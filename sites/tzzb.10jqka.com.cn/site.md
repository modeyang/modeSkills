---
name: tzzb.10jqka.com.cn
description: "How tzzb.10jqka.com.cn works: what the agent has learned there"
sites:
  - tzzb.10jqka.com.cn
kind: site
learned:
  runs: 2
  updated: 2026-11-13
---

## Overview
- 同花顺投资账本 PC 版：股票/基金记账、持仓与盈亏分析；账户数据需登录同花顺账号。 (✓ 2026-11-13)
- 前端是 hash 路由 SPA（`/pc/index.html#/…`）；页面文案称 AI 连接只读取“已同步至 PC 端”的账户数据。 (✓ 2026-11-13)

## Page map
- 账户汇总/持仓：`/pc/index.html#/myAccount/a/{accountId}`；`accountId` 取自账户列表响应，不是证券代码。 (✓ 2026-11-13)
- 自选：`#/watchlist/all`；数据导入：`#/dataImport`。 (✓ 2026-11-13)
- 顶部“持仓 / 自选 / 数据导入”是 SPA 文本节点，没有可抓的 `a[href]`；按文本点击即切换 hash。 (✓ 2026-11-13)

## How to
- 读账户列表：POST `/caishen_httpserver/tzzb/caishen_fund/pc/account/v1/account_list`，`ex_data` 按类型分组 `manual/common/fund/rzrq/monitor`。 (done 4×) (✓ 2026-11-13)
- 读持仓/汇总/趋势：`/caishen_fund/pc/asset/v1/stock_position`、`/caishen_fund/pc/account/v1/stock_card`、`/caishen_fund/pc/asset/v1/asset_trend`；手工账户用 `manual_id` 区分。 (done 1×) (✓ 2026-11-13)
- 读交易流水：`/caishen_fund/pc/account/v2/get_money_history`，`page` + `count`（≤200）分页。 (done 1×) (✓ 2026-11-13)
- 读已清仓：`/caishen_fund/pc/asset/v1/cleared_position`，必须带 `open_date` / `close_date`（YYYYMMDD）。 (✓ 2026-11-13)
- 读月度盈亏与胜率对比：`/caishen_fund/pc/asset/v1/merge_compare`（`profit_compare`、`win_compare`）。 (✓ 2026-11-13)
- 搜索标的：股票 `/caishen_fund/cloud/v1/stockdict/search`，基金 `/search/pc/query/v1/fund`。 (✓ 2026-11-13)
- 浏览器内调用：先让页面停在站点 origin，再在页面上下文 `fetch(POST, credentials:'include', content-type: application/x-www-form-urlencoded)`，同域 cookie 自动带上。 (✓ 2026-11-13)
- 无人值守采集：Kaze MCP（`kaze-mcp`）是 stdio 换行 JSON，Python 可直接 spawn 并调用 `js` 工具，不需要 LLM 在环；`js` REPL 可 `import('node:fs/promises')` 把原始响应写入 0700/0600 私有文件，由采集器校验 sha256 后读取，避免工具结果大小上限与隐私泄漏。 (✓ 2026-11-13)

## Endpoints
All POST, `application/x-www-form-urlencoded`, 必带 `terminal=1&version=0.0.0`；业务数据在 `ex_data`。

- `/caishen_fund/pc/account/v1/account_list` → `ex_data.{manual,common,fund,rzrq,monitor}`；手工账户键为 `manual_id` / `manualname`。 (✓ 2026-11-13)
- `/caishen_fund/pc/account/v1/stock_card` → `ex_data.{data,position,asset,profit,rate,now_profit,now_rate}`。 (✓ 2026-11-13)
- `/caishen_fund/pc/asset/v1/stock_position`（`is_merge=0`）→ `{position,total_asset,total_value,money_remain,position_rate,total_liability,upload_time}`。 (✓ 2026-11-13)
- `/caishen_fund/pc/asset/v1/asset_trend` → `{month_profit,year_profit,total_asset,month_init_zczs,year_init_zczs}`。 (✓ 2026-11-13)
- `/caishen_fund/pc/asset/v1/merge_compare` → `{profit_compare,win_compare,start_month,end_month}`。 (✓ 2026-11-13)
- `/caishen_fund/pc/asset/v1/cleared_position`（`open_date`,`close_date`,`group_by`）→ `{list}`。 (✓ 2026-11-13)
- `/caishen_fund/pc/account/v2/get_money_history`（`manual_id`,`page`,`count`,`sort_type`,`sort_order`,`h5id`）→ `{list,page,count,total,max_page}`。 (✓ 2026-11-13)
- `/caishen_fund/pc/optional/v1/sort_list`（`sort_rule`,`sort_order`）→ `ex_data.{id,list,self_version}`。 (✓ 2026-11-13)
- `/caishen_fund/cloud/v1/stockdict/search`（`query`,`isrealcode=1`,`associate=1`,`json=1`）→ `ex_data.result`。 (✓ 2026-11-13)
- `/search/pc/query/v1/fund`（`query`,`page_size`,`page_num`）→ `ex_data.{list,total_count}`。 (✓ 2026-11-13)
- 页面自身还调用 `/caishen_fund/pc/optional/v1/rise_fall` 和 `/optional/v1/stock_quotes`（自选行情）。 (✓ 2026-11-13)
- 自选写入：`/caishen_fund/pc/optional/v1/{add,remove}_optional_{stock,fund}`，`selfstock` 为 JSON 字符串、`self_version` 取自列表响应——opencli `tzzb` 适配器约定，本次未实测写入。 (✓ 2026-11-13)

## Where the data is
- 页面数据全部来自上述 JSON POST，没有内嵌 SSR 状态；抓 API 比读 DOM 稳定。 (✓ 2026-11-13)
- 响应固定为 `{error_code,error_msg,ex_data}`，`error_code` 为 `"0"` 才算成功。 (✓ 2026-11-13)

## Pitfalls
- 表单缺 `userid` / `user_id`（取自同域 cookie `userid`）时返回 HTTP 403、正文 `请求失败，请稍后重试`，并非登录失效；补字段即可恢复。 (✓ 2026-11-13)
- 上游 WAF 另有 HTML 版 403：`<h1>Nginx forbidden.</h1> request info: <IP>`；密集 POST 后可对某个浏览器画像持续拦截数分钟，同一网络下另一个 Chrome 画像（opencli）仍返回 `error_code=0`。不是登录失效。 (✓ 2026-11-13)
- WAF 403 的处理顺序：核对 `userid`/`user_id` 字段 → 短退避重试（2s、4s，最多 2 次）→ 仍失败则换通道/画像或稍后重试；不要清登录态，也不要把部分成功批次当完整快照。 (✓ 2026-11-13)
- 适配器在页面上下文先取 `account_list` 再取 positions/trades；内层 `account_list` 被 WAF 拦截时应把内层 HTTP 状态原样上抛，否则会被误分类成 JS 错误 `invalid_upstream_response`。 (✓ 2026-11-13)
- 参数缺失不一定给 JSON 错误：`cleared_position` 缺 `open_date`/`close_date` 返回 HTTP 400 的 Whitelabel HTML 错误页。 (✓ 2026-11-13)
- 正常调用连续 5 次未见限流，但累计大量请求后会出现上述持续拦截；不要因一次 403 就长时间退避。 (✓ 2026-11-13)
- 账户参数随类型不同：手工账户 `manual_id`，普通账户 `fund_key`，基金账户 `fundid`，融资融券账户另需 `custid` 且 `init_time_flag=1`（后三类来自 opencli 适配器；本次实测覆盖 `manual` 与 `rzrq`，`common`/`fund` 未实测）。 (✓ 2026-11-13)

参考实现：opencli `tzzb` / `tzzb-raw` 适配器（`opencli list tzzb`，源码在 `~/.opencli/clis/tzzb`）。