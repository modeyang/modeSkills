---
name: daily-market-briefing
description: market-briefing 主入口。统一处理盘前纪要、盘后总结、热点聚合、市场情绪与事件影响摘要。输出文件遵循交易阶段文件命名规范（pre_market.md / intraday_*.md / review.md），统一存放在 01_sources/research/daily/YYYY-MM-DD/。
---

# Market Briefing

`daily-market-briefing` 是当前投资技能体系里处理市场简报的**主入口**。

后续涉及以下请求，默认优先使用本技能，而不是直接从 `hot-topics` 或 `market-news-analyst` 开始：

- 盘前纪要
- 盘后总结
- 今日/本周热点
- 市场消息汇总
- 近期重要市场事件影响分析

## 吸收关系

本技能已吸收两类能力：

1. `hot-topics`
   - 用于财经网站/社区热点聚合
2. `market-news-analyst`
   - 用于近 10 天 market-moving news 的影响分析

旧技能仍保留兼容说明，但**公开入口以本技能为准**。

## When To Use

在以下场景使用：

1. 用户要一份盘前/盘后可执行简报
2. 用户要今日热点、行业异动、重要财经新闻汇总
3. 用户要近期市场大事的影响排序
4. 用户要把“热点 + 新闻 + 宏观 + 盘面”收成同一份输出

## Inputs

至少明确以下其中一项：

- 时间范围：今日 / 昨日 / 本周 / 近 10 天
- 输出类型：盘前 / 盘后 / 热点 / 影响分析
- 关注范围：A 股 / 板块 / 宏观 / 商品 / 指定主题

## Execution Modes

### Mode A: Briefing

用于盘前纪要、盘后总结、每日市场摘要。

默认输入：

- 韭研公社盘前纪要或其替代来源
- 热点聚合
- A 股市场新闻
- 宏观补充数据

输出结构建议：

1. 昨日盘面或当前市场状态
2. 热点主题与行业异动
3. 重要消息与事件
4. 宏观/政策补充
5. 今日关注或操作提示

### Mode B: Deep Impact

用于“近 10 天有哪些最重要的市场事件”“FOMC 如何影响市场”这类请求。

此模式下，可调用 `market-news-analyst` 的方法论作为子能力，但最终输出仍由本技能统一收口。

输出结构建议：

1. 事件清单（按影响排序）
2. 每条事件的市场反应
3. 影响的资产/板块/商品
4. 对当前交易环境的结论

## Canonical Workflow（已验证 2026-05-21）

> ⚠️ **2026-05-21 重大更新**：`daily_premarket.main` 脚本自 2026-05-11 起已静默失败（exit 0 但无任何文件输出），原因是 `finagent-monitor-v3.py` 的 Python dataclass slots 兼容性问题。**不要再依赖 Step 1 脚本输出**，直接使用浏览器抓取路径。

### Step 1：检查是否有最新的 cron 输出文件
```bash
ls -la /Users/yanggenxing/INVESTRAG/01_sources/research/daily/$(date +%Y-%m-%d)/report.md 2>/dev/null
ls -la /Users/yanggenxing/INVESTRAG/01_sources/research/daily/$(date +%Y-%m-%d)/韭研公社_*.md 2>/dev/null
ls -la /Users/yanggenxing/INVESTRAG/01_sources/research/daily/$(date +%Y-%m-%d)/snapshot.json 2>/dev/null
```
- **检查路径（SCHEMA v2.0）**：
  - `01_sources/research/daily/YYYY-MM-DD/韭研公社_YYYYMMDD.md` — 原始韭研公社文章
  - `01_sources/research/daily/YYYY-MM-DD/report.md` — **系统 cron 自动生成的每日盘前扫描**（saver.py 输出）
  - `01_sources/research/daily/YYYY-MM-DD/snapshot.json` — **cron 原始数据快照**（saver.py 输出）
- 如果存在当天的 cron 输出文件（任一模式），**验证内容质量**（不能只看存在性）：
  ```bash
  # 检测"空壳模板"（cron 表面成功但数据源全部失败）
  if grep -q "方向为待补充" "01_sources/research/daily/${YYYYMMDD}/report.md"; then
      echo "⚠️ cron 输出是空壳模板，需主要依赖 Signal 库"
      # 降级 cron 持仓版权重（仅作辅助），主推 Signal 库 + 主题卡
  fi
  ```
- **正常 cron 输出** → 直接读取使用，跳过 Step 1b
- **空壳模板**（所有 holdings 都是"待补充"且 .json 中 `raw` 字段多数 `error`）→ 仍读 cron，但**主要依赖 Signal 库生成内容**
- **昨日直接复制**（当日与昨日 .md/.json 字节数完全一致 = `cmp -s` 检测）→ **完全弃用 cron 文件**，重拉所有外围（Yahoo Finance/Moomoo + 新浪财经头版）
- 不存在，执行 Step 1b
- 详见 `references/premarket-session-patterns-20260602.md` 第 1 节 + `references/premarket-session-patterns-20260605.md` 第 1 节

### Step 1b：浏览器抓取（主要路径，2026-05-21 实测有效）
```bash
# 1. web_search 找当天盘前纪要 URL
web_search: query='site:jiuyangongshe.com "盘前纪要" "2026-MM-DD" OR "X月XX日盘前纪要"'

# 2. browser_navigate 到文章页
browser_navigate: url="<文章URL>"

# 3. 提取完整文字内容
browser_snapshot(full=true)

# 4. 提取页面图片（用于 OCR 分析）
browser_get_images()
# 筛选条件：width>200 且 height>200，排除 avatar/logo/default/medal 关键词
```

- 详见 `references/jiuyangongshe-listing-page-fallback.md`（列表页预览文本抽取作为登录墙Fallback）

### Step 1c：4 大证券报头版头条（2026-06-04 新增的高可靠数据源）

> 当 cron 输出是空壳模板 + 韭研公社盘前纪要未发布/登录墙拦截时，**用 4 大证券报头版头条作为权威补充**。

- **数据源**：东方财富"X月X日国内四大证券报纸、重要财经媒体头版头条内容精华摘要"
  - URL 模板：`https://finance.eastmoney.com/a/YYYYMMDD{7位数字}.html`
  - 示例：`https://finance.eastmoney.com/a/202606043759409927.html`
- **覆盖**：中证报、上海证券报、证券时报、证券日报、人民日报、经济日报、央广网、21 世纪、第一财经、经济参考报
- **价值**：
  - 完整的宏观/政策/行业催化（央行操作、新股上市、监管动态、产业链新闻）
  - 个股重大事件（闪崩、收购、控制权变更）
  - 隔夜美股/A50/商品重要数据点
- **抓取**：
  ```bash
  web_search: query="X月X日 四大证券报纸 头版头条 精华摘要"
  web_extract: urls=["https://finance.eastmoney.com/a/YYYYMMDD{7位数字}.html"]
  ```
- **已知陷阱**：
  - 韭研公社盘前纪要作者"航行五百年的公社达人"通常 7:00-8:00 AM 发文，**cron 7:30 触发时可能未发布**
  - 即使文章已发布，`/a/js2n5x9xg4` 类 URL 通过 browser_navigate 会被登录墙拦截，**web_extract 也只返回评论和元数据**，正文缺失
  - 详见 `../daily-market-briefing-gotchas/SKILL.md` 第 7、8 节

> ⚠️ **2026-05-25 实测重要教训**：即使作者"航行五百年的公社达人"当天有发布，内容也可能不是盘前纪要（当天07:07只发了行情分析帖）。**需要同时浏览"纪要转载"分类过滤**，而不是只看作者时间线。
>
> 正确路径：
> 1. `browser_navigate` 到 `https://www.jiuyangongshe.com/study_action/none_101`
> 2. 点击"纪要转载"分类 tab（ref=e5），筛选真正的盘前纪要
> 3. 找不到则用 `web_search` 搜索 `"X月XX日盘前纪要" site:jiuyangongshe.com`

> ⚠️ **2026-05-29 新增失败模式**：韭研公社有时**根本不发布盘前纪要**（例如周五/节假日前一天往往只有"三大报内参"而非盘前纪要）。即使浏览器路径也找不到盘前纪要文章时，**仍须完成 Step 3 整合**，不可跳过。构建来源优先级：
> 1. 当天 cron 输出文件（如有）— 提供外围市场+昨日盘面数据
> 2. 近期 Signal 库（A/B+级，扫描近7日）— 提供今日催化逻辑
> 3. 韭研公社热点（0528晚间内容精选/题材/信息差等）— 作为补充参考
> 4. 宏观补充数据（外围期货、黄金、原油）

### Step 1f：A 股休市日处理（2026-06-19 端午节验证）

> 当 cron 触发日恰好是 A 股法定假日（春节、清明、端午、中秋、国庆等）时，韭研公社**通常不发布盘前纪要**，但仍须生成完整报告。

**关键要点**：
- **仍须生成全部 4 个标准文件**：`pre_market.md`、`juyangongshe_YYYYMMDD.md`、`juyangongshe_YYYYMMDD_ocr.md`、`juyangongshe_YYYYMMDD_analysis.md`
- 报告开头明确标注休市状态：`> ⚠️ **今日A股休市**：XX节假期（MM/DD-MM/DD），MM/DD开市`
- `juyangongshe_YYYYMMDD.md` 内容为**状态说明**（非纪要内容），记录"截至 HH:MM 未发布"及原因分析
- `juyangongshe_YYYYMMDD_ocr.md` 内容为**OCR 状态说明**，记录"无图片可提取"
- `juyangongshe_YYYYMMDD_analysis.md` 内容为**昨日回顾 + 节后展望**（基于前日数据）

**数据来源优先级**：
1. 前日盘前纪要（昨日 `pre_market.md`）— 提供前日市场回顾
2. 前日晚间资讯（韭研公社热点、财闻私享）— 提供最新催化
3. Signal 库（近7日 A/B+ 级）— 提供节后关注方向
4. 外围市场数据（A50 期货、美股期货、原油、黄金）— 提供假期期间变化

**飞书消息特点**：
- 标题注明休市：`📊 盘前分析 YYYY-MM-DD（XX节休市）`
- 重点放在**节后关注方向**和**昨日回顾**
- 包含节后重要事件日历

**Git 提交信息**：
```bash
git commit -m "pre_market: 盘前分析 ${DATE_DIR}（XX节休市）"
```

### Step 2：读取 Signal 库 + 昨日盘前扫描
- 扫描 `03_memory/signals/*20260M*.md`（近7日 A/B+ 级 Signal）
- **Signal 文件命名格式**：`YYYYMMDD_描述_评级.md`（如 `20260618_FOMC点阵图机制变革_S级.md`），评级后缀为 `_S级`/`_A级`/`_A减`/`_B级`
- 读取昨日 `01_sources/research/daily/YYYY-MM-DD-1/report.md`（参考昨日版本结构）

### Step 3：构建整合版 `pre_market.md`（盘前分析）
手动构建，不可省略。保存到 `01_sources/research/daily/YYYY-MM-DD/pre_market.md`。包含：
1. 韭研公社划重点（核心财经信息 + 热点主题排序）
2. 市场总判断（大盘 + 持仓个股动态）
3. 近7天 A/B+ 级 Signal 扫描（重点标注持仓相关）
4. 持仓 Signal 关联（每只持仓股的最新逻辑）
5. 主题卡更新追踪
6. 今日操作参考（优先顺序 + 关键事件日历 + 开盘验证点 + 风险提示）
7. 外围市场摘要

### Step 4：发送飞书
```bash
lark-cli im +messages-send \
  --chat-id "oc_2dacf1e9a6b5e7d0263847d25123e27a" \
  --markdown "$(cat /tmp/feishu_premarket_YYYYMMDD.md)"
```
- 飞书消息 500 字以内，列表格式，🔥 标注机会，⚠️ 标注风险
- 不发送中间分析过程，只发最终整合版

### Step 5：Git 提交
```bash
cd /Users/yanggenxing/INVESTRAG
DATE_DIR=$(date +%Y-%m-%d)
git add "01_sources/research/daily/${DATE_DIR}/"
git commit -m "pre_market: 盘前分析 ${DATE_DIR}"
```
- **所有盘前文件统一存放在** `01_sources/research/daily/YYYY-MM-DD/`（含原始文章、图片OCR、投资分析、整合扫描）

## Canonical Output Paths

所有盘前文件统一存放在 `01_sources/research/daily/YYYY-MM-DD/`：

- **韭研公社原始文章**：`/Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/juyangongshe_YYYYMMDD.md`
  - 同目录存放图片OCR（`_ocr.md`）、投资分析（`_analysis.md`）
- **盘前分析（主输出）**：`/Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/pre_market.md`
  - 整合版：韭研划重点 + 近7天A级/B+级Signal + 持仓关联 + 主题卡更新
- **交易阶段文件规范**：详见 `references/trading-phase-file-naming.md`
- **运行态中间输出**：`~/.hermes/workspaces/investment/`

### Cron Job 与输出文件映射

| Cron Job | 时间 | 输出文件 |
|----------|------|----------|
| 韭研公社盘前纪要自动化 (`f285c8abe80b`) | 7:30 | `pre_market.md` + `juyangongshe_*.md` |
| 每日盘前整合扫描 (`82be8e339ab6`) | 8:00 | `pre_market.md`（覆盖增强版） |
| 每日持仓异动联动检查 (`a81393e086e9`) | 16:00 | `intraday_holdings.md` + `alerts.md` |
| 财经博主抖音监控 (`04df0273e346`) | 每小时 | `news_scan.md` |

### Path freshness fallback: canonical vs ClawdInvestment mirror

盘前 cron/手动恢复时，注意 `/Users/yanggenxing/INVESTRAG/` 是 canonical 路径。详见 `references/premarket-path-freshness-fallback-20260611.md`。

## Execution Commands

```bash
# ✅ 正确：使用 python3 -m 运行包模块（从 scripts/ 父目录）
cd /Users/yanggenxing/agent_knb/scripts
python3 -m daily_premarket.main

# ✅ 2026-06-08 验证：若 cron prompt 明确指定旧 hyphen 路径，也要先按 prompt 执行
# 该路径会生成 /Users/yanggenxing/agent_knb/scripts/daily-premarket/premarket_data_YYYY-MM-DD.json
python3 /Users/yanggenxing/agent_knb/scripts/daily-premarket/main.py

# ❌ 错误：combined_morning_scan.py 从未存在
python3 /Users/yanggenxing/agent_knb/scripts/daily_premarket/combined_morning_scan.py

# ❌ 错误：相对导入会失败
cd /Users/yanggenxing/agent_knb/scripts/daily_premarket && python3 main.py
```

### Prompt-specific cron jobs override stale workflow notes

If a scheduled cron prompt gives an explicit script path, JSON path, output path, and delivery command, execute those concrete instructions first. The older canonical workflow notes are guidance for degraded/manual recovery, not a reason to skip a working prompt-specified path.

Verified 2026-06-08 pattern:
- `python3 /Users/yanggenxing/agent_knb/scripts/daily-premarket/main.py` exited 0 and produced `premarket_data_YYYY-MM-DD.json`.
- Even with upstream warnings such as iwencai 401, the JSON may contain enough `details` data to produce the requested short 300-500字纪要.
- Save to the path named by the prompt, including `/Users/yanggenxing/ClawdInvestment/INVESTRAG/...` when specified; do not silently substitute `/Users/yanggenxing/INVESTRAG/...`.

## 任务描述 vs 技能实现的区别

> ⚠️ **2026-05-21 更新**：cron 触发时传入的任务描述（旧版 Step 1-8 手动抓取韭研公社 + `daily_premarket.main`）已**过时且不可用**。
>
> **实际情况**：
> - `daily_premarket.main` 自 2026-05-11 起静默失败（exit 0 但无文件输出），根因是 `finagent-monitor-v3.py` 的 `dataclass(slots=True)` 与 Python < 3.10 不兼容
> - 当前 `finagent-morning.log` 每次都报错 `TypeError: dataclass() got an unexpected keyword argument 'slots'`
> - finagent 晨间汇总改用前一天缓存的 `FinAgent-v3-premarket-YYYYMMDD.md` 报告推送，导致内容陈旧
>
> **当前正确的盘前简报流程（见上方 Canonical Workflow）**：
> 1. 检查是否有当天 cron 输出文件（有则直接使用）
> 2. 无则使用浏览器路径抓取韭研公社文章
> 3. 手动读取输出 + Signal 库 → 构建整合增强版 `盘前扫描/latest.md`
> 4. 发送飞书 → Git 提交

**浏览器抓取是主要路径**，不是 fallback。

### Step 1d：手动 web_search 数据采集（终极 Fallback）

当脚本崩溃（Bug 8 HOLDINGS_PATH 不存在）且浏览器路径也不可用时，使用 web_search 手动采集美股/A股/商品/新闻数据，结合持仓文件手动生成报告。详见 `references/manual-websearch-fallback.md`。

### Step 1e：当日纪要未发布时的重建策略（2026-06-16 新增）

当 7:30 AM 当日盘前纪要尚未发布时，使用以下数据源重建：
1. **前日盘前纪要**：`/Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/韭研公社_YYYYMMDD.md`（昨日文件）
2. **当日三大报内参**：韭研公社搜索"X月X日三大报内参"（通常前一晚 21:00-22:00 发布）
3. **Signal 库**：`/Users/yanggenxing/INVESTRAG/03_memory/signals/signal_YYYYMM*.md`（近7日 A/B+ 级信号）
4. **早间市场数据**：A50期货、原油、美股期货（web_search 获取）

**重要**：重建时必须在报告开头明确标注"截至 HH:MM 未发现韭研公社正式「X月X日盘前纪要」"，不可伪造。

关键要点：
- 使用 `execute_code` 内多次 `web_search` 调用并行采集
- 持仓文件实际在 `_archive/daily_raw/每日交易明细/latest-holdings.md`（见 Bug 8）
- 飞书发送用 temp file：`lark-cli im +messages-send --chat-id "oc_..." --markdown "$(cat /tmp/file.md)"`

## References

- 韭研公社文章定位：`references/jiuyangongshe-finding-today-premarket.md`（2026-05-22 实测：study_action/none_101 + 作者名搜索）
- 旧热点聚合入口：`../hot-topics/SKILL.md`
- 旧市场新闻分析入口：`../market-news-analyst/SKILL.md`
- 盘前整合扫描已知Bug：`references/daily-premarket-script-bugs.md`（含Bug 1-7详解）
- 韭研公社访问Fallback：`references/jiuyangongshe-access-fallback.md`（browser_navigate 超时时使用 web_search + web_extract）
- Cron输出 vs 飞书消息路径区分：`references/cron-output-vs-feishu-message.md`（三种知识库文件 + 临时飞书消息的命名规范）
- **Session 级新模式（2026-06-02 实测）**：`references/premarket-session-patterns-20260602.md`（cron 空壳检测 / 持仓漂移 / 6 重共振排版 / 集中度 99 分风控 / 表格化持仓关联 / 三档监控清单）
- **Session 级新模式（2026-06-05 实测）**：`references/premarket-session-patterns-20260605.md`（cron 昨日复制检测 / 4 大证券报 vs Yahoo Finance 日期错位 / 头版头条 vs Signal 库盲区互补 / 新浪财经 URL pattern / legacy 任务描述弃用 / 工作流自检 checklist）
- **Session 级新模式（2026-06-08 实测）**：`references/premarket-session-patterns-20260608.md`（context compaction 后的 selective staging / cron 空壳仍提交 md+json 作为 source snapshot / canonical INVESTRAG 路径纠偏 / 最终报告需 artifact-backed）
- **Session 级新模式（2026-06-09 实测）**：`references/premarket-session-patterns-20260609.md`（`/plan` 不是可靠盘前入口 / 7:30 当日纪要未发布时使用“最新可获取”并显式标注 / Playwright DOM 抽取完整正文与图片清单 / mmx 配额失败时保存真实错误且不伪造 OCR / MX_FinData 补强持仓资金但需注明非龙虎榜 OCR）
- **Session 级新模式（2026-06-10 实测）**：`references/premarket-session-patterns-20260610.md`（大文件也可能是空壳：重复持仓把 11KB 报告撑大；需用“方向为待补充/A股锚定暂无/暂无重要更新”语义计数判断降级；用 hithink 行情+news-search+Signal/主题卡直接重建飞书友好报告）
- **Session 级新模式（2026-06-11 实测）**：`references/premarket-session-patterns-20260611.md`（prompt 指定 `/plan` 但语义上可能是交易计划页；需记录验证后转 `study_action/none_101`；当日正式盘前纪要缺失时不伪造，使用最新正式纪要+晚间/早间条目重建；图片尺寸为 0 时用 DOM naturalWidth 检查，mmx/CDN 403 要写真实 OCR 限制；ClawdInvestment/INVESTRAG 可能是上级 repo 子目录，提交前查 git root 并 selective staging）
- **Session 级新模式（2026-06-16 实测）**：`references/premarket-session-patterns-20260616.md`（7:30 AM 当日纪要未发布时使用"前日纪要+三大报内参+Signal库"重建；ClawdInvestment 路径确认为活跃工作目录；无 cron 输出时只提交 .md 文件；browser_navigate 到 `/plan` 不显示盘前纪要，需用 `study_action/none_101`）
- **列表页预览文本抽取（2026-06-17 实测）**：`references/jiuyangongshe-listing-page-fallback.md`（文章 URL 登录墙拦截时，列表页 `study_action/none_101` 的 `browser_snapshot(full=true)` 仍可获取 300-500 字预览摘要；覆盖热点板块+龙头股+核心催化+概念股，不覆盖机构席位/涨停统计/图片 OCR）
- **A 股休市日处理（2026-06-19 端午节验证）**：`references/premarket-session-patterns-20260619.md`（端午节休市时韭研公社不发布盘前纪要；仍须生成全部 4 个标准文件；juyangongshe_YYYYMMDD.md 为状态说明而非纪要内容；飞书标题注明休市；节后关注方向为报告重点；Signal 文件命名格式为 `YYYYMMDD_描述_评级.md`）
- **Saver 路径迁移（2026-06-16）**：`references/saver-path-migration-20260616.md`（旧路径 `01_sources/daily/每日盘前纪要/` → 新路径 `01_sources/research/daily/{日期}/report.md+snapshot.json`；双 saver.py 模式说明）
- **手动 web_search Fallback（2026-06-15 验证）**：`references/manual-websearch-fallback.md`（脚本整体崩溃时用 web_search 手动采集美股/A股/商品/新闻数据，配合持仓文件手动生成报告；飞书发送用 temp file 避免 shell 转义）
- **已知陷阱总表（2026-06-04 更新）**：`../daily-market-briefing-gotchas/SKILL.md`（cron 空壳模板 / 持仓漂移 / 韭研公社登录墙 / 4 大证券报头版头条 / dated 副本管理 / 飞书 lark-cli 验证）

## Pre-Market HTML Renderer（双轨单文件可视化渲染器，2026-12-21 新增）

在每日落盘 `pre_market.md` 后，统一调用技能内置零依赖 Python 渲染器生成自包含 `pre_market.html`（禁止再在 automation 中临场拼凑极简 Markdown 转 HTML 脚本）：

- **实现位置**：`scripts/pre_market_renderer.py`（依赖同目录 `scripts/schema.py` 与 `scripts/md_parser.py`，纯 Python 3 标准库，零外部依赖）
- **双轨模式**：
  1. **Sidecar JSON 优先（推荐）**：同目录落盘 `pre_market_data.json`（Schema 见设计规格 5.1 节：`meta`、`executive_summary`、`ashare_structure`、`overseas`、`domestic_policy`、`hotspots`、`portfolio`、`watchlist_calendar`、`audit_gaps`），校验通过后渲染完整视觉终端页（首屏 30 秒决策区、Executive Strip 5 KPI、市场宽度堆叠条、行业/概念/重点追踪 Tab 柱图、跨资产芯片墙、内联 SVG 情绪对比柱图、连板天梯、可筛选公司事件、持仓权重与首列冻结表、第 7 节观察条件卡片与日程时间轴、原生 `<details>` 审计抽屉）。
  2. **纯 Markdown 兜底降级**：若未提供或不存在 `pre_market_data.json`（或 `--mode markdown`），直接解析 `pre_market.md` 渲染同等视觉与交互能力（暖纸浅色 + 暗色模式一键切换、三态阅读视图 `全量/30秒速览/仅看研判与观察`、持仓脱敏开关、事实 vs 研判视觉分色、5 档来源可信度徽章、修复嵌套方括号 Markdown 链接、第 7 节观察条件卡片化、审计区默认折叠抽屉）。

### CLI 用法

```bash
# 1. 自动双轨（存在合法同目录 pre_market_data.json 走 JSON，否则自动降级 Markdown）+ 硬红灯自检
python3 skills-unified/01-investment/daily-market-briefing/scripts/pre_market_renderer.py \
  --md /Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/pre_market.md \
  --out /Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/pre_market.html \
  --self-check

# 2. 显式指定 Sidecar JSON 并强制严格校验
python3 skills-unified/01-investment/daily-market-briefing/scripts/pre_market_renderer.py \
  --md /path/to/pre_market.md \
  --data /path/to/pre_market_data.json \
  --mode json \
  --out /path/to/pre_market.html \
  --self-check

# 3. 仅校验 pre_market_data.json Schema（exit 0/1）
python3 skills-unified/01-investment/daily-market-briefing/scripts/pre_market_renderer.py \
  --data /path/to/pre_market_data.json \
  --validate-only

# 4. 强制纯 Markdown 兜底模式
python3 skills-unified/01-investment/daily-market-briefing/scripts/pre_market_renderer.py \
  --md /path/to/pre_market.md \
  --mode markdown \
  --out /path/to/pre_market.html \
  --self-check
```

### 自检与单元测试

- `--self-check` 硬红灯：检查零外部 CSS/JS/字体/图片外链、零残留未解析 Markdown 链接（含嵌套方括号）、浅/暗双主题及交互属性完整。
- 运行技能自包含单元测试（无需外网/数据库）：
  ```bash
  python3 -m unittest discover -s skills-unified/01-investment/daily-market-briefing/tests -p 'test_*.py' -v
  ```

## Notes

1. 本技能是市场简报主入口，不要求用户记住 `hot-topics` 或 `market-news-analyst`
2. 若只做单纯热点抓取，可内部调用 `hot-topics` 的脚本能力
3. 若只做 10 天事件影响分析，可内部复用 `market-news-analyst` 的分析模板
4. **所有盘前文件统一存放**（SCHEMA v2.0）：`01_sources/research/daily/YYYY-MM-DD/`（含原始文章、图片OCR、投资分析、整合扫描）
