---
name: iwencai.com
description: "How iwencai.com works: what the agent has learned there"
sites:
  - iwencai.com
  - www.iwencai.com
kind: site
learned:
  runs: 5
  updated: 2026-11-15
---

## Overview
- 同花顺旗下自然语言投研与智能选股平台，支持 A 股、港美股、基金、债券、期货等跨市场品种的指标筛选与智能问答。 (✓ 2026-11-15)
- 前端为基于 Vue 3 的单页应用（SPA），全站通过同花顺统一 SSO 凭证登录，支持免登录基础查询与登录态个性化自选股、策略、投研库与历史会话联动。 (✓ 2026-11-15)
- 站点核心接口多采用 Server-Sent Events (SSE) 流式传输（如 `stream-query`），并结合同花顺专属的 `hexin-v` 客户端动态反爬签名机制。 (✓ 2026-11-15)
- 已有 OpenCLI `iwencai` 适配器覆盖五大子命令（`auth` 鉴权、`screener` 自然语言选股、`search` 多源搜索、`chat` AI 对话与会话管理、`investment-square` 投研库），免渲染或浏览器快速抓取均可调用。 (✓ 2026-11-15)

## Page map
- AI选股入口：`/screener`，包含自然语言问句输入框、热门问句分类（技术面/资金面/基本面）、预设标签与今天炒什么。 (✓ 2026-11-15)
- 选股结果页：`/screener/result?w={query}&querytype={type}&sign={timestamp}`，展示选股总数、已选条件标签、条件智能推荐、左右冻结列股票指标表格及数据导出入口。 (✓ 2026-11-15)
- AI对话主页：`/chat`，问财智能投顾助手 HithinkGPT 问答，支持快速推理/深度思考切换、热门问句导航、股票诊断、大势研判及 PDF/Word 文档上传解析。 (✓ 2026-11-15)
- 历史会话恢复：`/chat/:sessionId`，加载指定 ID 的历史多轮对话记录。 (✓ 2026-11-15)
- AI搜索入口：`/search` 与搜索结果 `/search/result`，集成新闻、公告、研报、董秘问答、专家点评等跨数据源检索。 (✓ 2026-11-15)
- 投研库：`/investment-square`，汇集半导体、CPO、人形机器人等数十个热门题材板块的深度投研文章、关注列表与利好速递。 (✓ 2026-11-15)
- 个股分析：`/stock-analysis`；精选策略：`/strategy`；AI看板：`/ai-board`；特色指标：`/featured-indicator`；SkillHub：`/skillhub`。 (✓ 2026-11-15)

## How to
- 自然语言选股：在 `/screener` 输入框填入条件（如“市盈率小于20”）回车，或直接调用 `opencli iwencai screener "市盈率小于20"`；等待结果表格渲染完成后提取指标。 (✓ 2026-11-15)
- AI智能对话：访问 `/chat` 发送问题或执行 `opencli iwencai chat "问题"`；若需恢复历史会话使用 `opencli iwencai chat --resume <session_id>`。 (✓ 2026-11-15)
- 历史会话管理：调用 `opencli iwencai history`（支持 `--search <关键词>`、`--group <7days/30days/earlier>` 与 `--delete <session_id>`）。 (✓ 2026-11-15)
- 投研库文章浏览：访问 `/investment-square` 或调用 `opencli iwencai investment-square themes` / `articles --theme <板块名>`。 (✓ 2026-11-15)
- 多源即时搜索：访问 `/search` 或调用 `opencli iwencai search "关键词" --scope <全部/新闻/公告/研报>`。 (✓ 2026-11-15)
- 轻量鉴权与 API 探活：导航至 `https://www.iwencai.com/robots.txt`，利用已注入的 Cookie 直接在浏览器环境 `fetch` 接口（如 `/gateway/aime/robotdata/user_session/scroll?page_size=1`），无需承受完整 SPA 页面重渲染负担。 (✓ 2026-11-15)

## Endpoints
- 智能选股/对话核心 SSE 推理流：`POST https://www.iwencai.com/gateway/aime/stream-query`。请求体包含 `question`、`source: "ths_iwencai_pc_xuangu"`、`agent_tools: [{ tool_id: "FinQuery", tool_param: { domain: "stock", perpage: 50 } }]`，响应流返回 `trace_id`、`session_id`、`section.result_page.components` 结构化表格定义及指标数据。 (✓ 2026-11-15)
- 历史会话拉取：`GET https://www.iwencai.com/gateway/aime/robotdata/user_session/scroll?page_size={size}`。返回用户的历史 session 列表、标题、更新时间与分组描述。 (✓ 2026-11-15)
- 删除历史会话：`POST https://www.iwencai.com/gateway/aime/robotdata/user_session/delete`。请求体为 `{ session_id: "{id}" }`。 (✓ 2026-11-15)
- 当前用户信息：`GET https://www.iwencai.com/gateway/aime/user-info?source=Ths_iwencai_Xuangu`。返回当前登录用户的数字 UID、昵称与头像。 (✓ 2026-11-15)
- 选股推荐与数据校验：`POST https://www.iwencai.com/gateway/iwc-web-business-center/executor/execute/web_stock_recommend_query/`。 (✓ 2026-11-15)
- 搜索联想提示：`POST https://www.iwencai.com/unifiedwap/suggest/V1/index/query-hint-list`。 (✓ 2026-11-15)
- 投研库板块列表：`GET https://www.iwencai.com/gateway/iwc-web-business-center/news/themes/themes_with_group`。 (✓ 2026-11-15)
- 投研库板块文章列表：`GET https://www.iwencai.com/gateway/iwc-web-business-center/news/themes/articles?themeId={themeId}&page={page}&pageSize={size}`。 (✓ 2026-11-15)

## Where the data is
- 选股结果表格：页面使用双向联动的分栏表格组件。左侧固定列（序号、股票代码、股票简称）位于 `.iwc-table-header`；右侧多维动态指标（现价、涨跌幅、市盈率等）位于 `.table-right-thead` 与滚动容器中。数据单元格均为 `tr td div.td-cell-box`。 (✓ 2026-11-15)
- 选股条目计数：位于 `.table-total` 或结果统计区域（文案格式形如“选出A股 2591”）。 (✓ 2026-11-15)
- 条件标签容器：位于 `.condition-header`，包含已选条件气泡（可点击叉号删除）、“添加条件”按钮以及智能推荐条件。 (✓ 2026-11-15)
- 对话流式答案：在 `/chat` 页面挂载于 `#aime-chat` 内部段落及富文本卡片组件中。 (✓ 2026-11-15)

## Pitfalls
- 同花顺动态反爬签名 (`hexin-v`)：后端网关及数据采集服务受 `hexin-v` 加密校验保护。脱离真实浏览器环境纯脚本 curl 极易被 403 拦截。调用 API 必须在真实浏览器上下文或利用带 Cookie 会话的 `page.evaluate(fetch)` 执行。 (✓ 2026-11-15)
- 输入框组件差异：`/chat` 输入框为 `div#footInput [contenteditable="true"]`，填值后需触发 input/change 及键盘 Enter；`/screener` 输入框为 `textarea`，填入后需调用原生 setter 派发 input 事件再触发 Enter 才能成功提交。 (✓ 2026-11-15)
- 选股表格分栏拼接：由于页面对代码/简称列与数值列分别在两个 table 容器中渲染，通过 DOM 抓取时必须按行索引 `tr` 分别读取左右两个表格，严禁直接把左表头套入右表数据。 (✓ 2026-11-15)
- 结果页加载时延：自然语言选股需要服务端经由 LLM 解析条件、执行 FinQuery 再流式回传，页面往往需要 2~5 秒完成最终渲染，自动化等待必须以表格内出现非空的 `tr td.td-cell-box` 为准，不能仅凭 DOMContentLoaded 判定。 (✓ 2026-11-15)
