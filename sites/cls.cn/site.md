---
name: cls.cn
description: "How cls.cn works: what the agent has learned there"
sites:
  - cls.cn
  - www.cls.cn
kind: site
learned:
  updated: 2026-11-16
---

## Overview
- 财联社（上海界面财联社科技股份有限公司）财经通讯社与金融信息平台：7x24 电报快讯、A股盯盘异动、题材与深度投研。 (✓ 2026-11-16)
- 免登录与登录态均可用；前端为 Next.js（SSR + CSR 混合），数据网关为 `www.cls.cn`、`x-quote.cls.cn`。 (✓ 2026-11-16)
- 电报没有 WebSocket / SSE：Web 端用 `api/cache` + `lastTime` 做约 20 秒的增量短轮询，走 CDN/Redis 边缘缓存（响应 ~50ms，免签名）。 (✓ 2026-11-16)
- 历史回溯走 `/v1/roll/get_roll_list`，需客户端动态双重哈希签名（SHA1 → MD5）。 (✓ 2026-11-16)

## Page map
- 全站首页：`/`，宏观头条、指数条、核心题材与快讯精选流。 (✓ 2026-11-16)
- 电报主页：`/telegraph`，7x24 滚动流，支持分类过滤、实时提醒与日期检索。 (✓ 2026-11-16)
- 电报详情：`/detail/{id}`，正文、关联标的、话题标签与评论；Next.js SSR，可直读。 (✓ 2026-11-16)
- 话题专栏：`/subject/{id}`，聚合特定事件或行业快讯（如环球市场情报 `1556`、盘面直播）。 (✓ 2026-11-16)
- 盯盘看盘：`/finance`，盘中异动雷达、资金流、涨跌停池、行业与概念板块热度。 (✓ 2026-11-16)
- 深度投研：`/investpro`，深度研报与 VIP 专栏；FM 音频：`/fm`。 (✓ 2026-11-16)
- 个股详情：`/stock?code={code}`；指数详情：`/ind?code={code}`。 (✓ 2026-11-16)

## How to
- 实时监测电报：先 `GET /api/cache?app=CailianpressWeb&name=telegraph&os=web&sv=8.7.9` 取最新 20 条，记 `roll_data[0].ctime` 为 `lastTime`；此后每 15~20 秒请求 `name=telegraphList&lastTime={lastTime}`。`update_num == 0` 表示无新消息，`> 0` 时把 `roll_data` 追加到队首并推进 `lastTime`。 (✓ 2026-11-16)
- 历史全量回溯：`/v1/roll/get_roll_list` 传 `category`、`last_time`（当前秒级时间戳即抓到现在）、`rn=20`、`refresh_type=1` 并计算 `sign`；下一页把 `last_time` 设为上一页最早一条的 `ctime`，返回空数组或 `ctime` 早于目标起点时停止。 (✓ 2026-11-16)
- 分类过滤：顶层 Tab 只是给参数带 `category`：`""`（全部）、`red`（加红/重磅）、`announcement`（公告）、`watch`（异动看盘）、`hk_us`（港美股）、`fund`（基金）、`remind`（数据与事件提醒）。 (✓ 2026-11-16)
- 按日期检索：日期选择器把所选日转换成当天 23:59:59 的秒级时间戳作为 `lastTime`，即可定位任意一天。 (✓ 2026-11-16)
- 读详情页：`/detail/{id}` 为 SSR，直接 `fetch_page` 取 Markdown，不必开无头浏览器等水合。 (✓ 2026-11-16)
- 批量抓历史：工作区自带 Node.js 模块 `cls_telegraph.js`（Kaze 工作区），封装签名与分页：`getLatestTelegraph()`、`pollTelegraph(lastTime)`、`fetchTelegraphHistory({ sinceTimestamp })`。 (✓ 2026-11-16)

## Endpoints
- 签名算法：取全部 query 键值对（排除 `sign`），按 ASCII 升序拼成 `k1=v1&k2=v2...`，`sign = MD5(SHA1(sortedQueryString))`，两段哈希均为 16 进制小写；只做其中一段都会验签失败。 (✓ 2026-11-16)
- 最新电报（免签）：`GET https://www.cls.cn/api/cache?app=CailianpressWeb&name=telegraph&os=web&sv=8.7.9`。`app` 固定 `CailianpressWeb`，`sv` 为客户端版本（实测 `8.7.9`）。 (✓ 2026-11-16)
- 增量轮询（免签）：`GET https://www.cls.cn/api/cache?app=CailianpressWeb&name=telegraphList&os=web&sv=8.7.9&lastTime={seconds}`。响应 `data.update_num` + `data.roll_data`。 (✓ 2026-11-16)
- 历史列表（验签）：`GET https://www.cls.cn/v1/roll/get_roll_list?app=CailianpressWeb&category={cat}&last_time={seconds}&refresh_type=1&rn=20&os=web&sv=8.7.9&sign={sign}`。 (✓ 2026-11-16)
- 返回字段：`id`（详情页 `/detail/{id}`）、`title`（简讯为空）、`content`（完整正文）、`brief`（摘要）、`ctime`（秒级时间戳）、`level`（`A` 重大突发 / `B` 重要 / `C` 常规）、`subjects[{subject_id,subject_name}]`、`stock_list`。 (✓ 2026-11-16)

## Where the data is
- 全部快讯正文在接口 JSON 的 `data.roll_data[]` 中：`content` / `brief` 已含完整文本，`subjects` 与 `stock_list` 带话题与关联标的。 (✓ 2026-11-16)
- 无需依赖 `window.__INITIAL_STATE__` 或 DOM：列表接口自包含正文，逐条打开详情页属于多余请求。 (✓ 2026-11-16)

## Pitfalls
- 不要找不存在的 WebSocket / SSE 地址：财联社 Web 端就是 `api/cache` + `lastTime` 的 20 秒短轮询。 (✓ 2026-11-16)
- 签名排序必须严格排除 `sign` 本身，参数值统一转字符串，键按 ASCII 升序（大小写不敏感的排序会偶发验签失败）。 (✓ 2026-11-16)
- 时间戳全部是 10 位秒级：`last_time`、`lastTime`、`ctime` 传 13 位毫秒会返回空数据或报错。 (✓ 2026-11-16)
- 列表已含正文，不要为每条快讯并发抓详情页。 (✓ 2026-11-16)
- 详情页只需静态内容时优先 `fetch_page`，新建浏览器 Tab 会带来不必要的 JS 水合开销。 (✓ 2026-11-16)