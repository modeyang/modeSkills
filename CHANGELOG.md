## Unreleased

### feat(a-share-intraday-analysis): 主线突破（4A/4B）附带前 3 领涨股、催化简称兜底与 PR #237 P2 收口

- **需求**：主线突破（4A/4B `sector_mainline_surge`）自动提取前 3 领涨非 ST 核心个股并同步展示在卡片与时间轴；`catalyst_alert` 写入时间轴时兜底补全中文简称（消除 `盘中催化：000688.SZ`）；收口 PR #237 第 2 轮残留的 `_PRIVATE_CN_SHORTHAND_RE` 千分位回溯 P2（item 361 Part 3）。
- **实现（含 PR #238 第 1 轮双路 EGM 盲审拔刺：1 P0 + 6 P1 + 2 P2）**：
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_regime_context.py`：加固共享 loopback HTTP（`validate_loopback_base_url` 拒 userinfo/非 loopback/非法端口；`fetch_loopback_json` 启用 `ProxyHandler({})` + `_NoRedirectHandler` 禁代理/禁 3xx 重定向 SSRF 并限体长 `max_bytes=2 MiB`）。
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_sector_counter_trend.py`：
    - 彻底移除 5s+ 无缓存且留孤儿 CLI 子进程的 `/api/stocks` 调用；`industry` 优先走内存路由 `/api/rotation/boards/{code}`（要求 `status=="valid"`），404/424/503 或空有效结果回退走本地只读 `membership-index.json`（防 symlink/FIFO/超大文件）+ `/api/quotes/batch`；`concept` 直走 `membership-index.json` + `/api/quotes/batch`（最多 3 批×50 股，单批超时 `min(0.8, remaining)`，总预算 `<=1.5s`，fail-open 返 `[]`）。
    - 复用 `runtime_regime_context` 共享 loopback HTTP，删除重复 HTTP 客户端与重复 A 股号段表；公开 `normalize_stock_code` 与 `clean_stock_name`（剥离尾部括号代码防双括号）；`fetch_batch_quote_names` 归位至 `runtime_timeline_feed.py`。
    - `is_st_delisting_or_pt_name` 收紧为前缀正则 `^(?:XD|XR|DR)?(?:S?\*?ST|PT)` + 含 `"退"`（不误杀 `BEST科技`）；`select_board_top_leaders` 与 `format_top_leaders_line` 剔除停牌零价/零成交、`change_pct<=-100%`、异常 `status` 与单条命中隐私的脏名（不拖累整条主线）。
    - `render_sector_surge_card()` 在有效 `top_leaders` 非空时于催化门禁行后追加「核心领涨：名称1(+X.X%)、...」一行。
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_intraday_sentinel.py`：
    - `_evaluate_sector_surge_events()` 与 `run_precheck()` 支持可选 `board_leaders_fetcher`，选出唯一胜出板块后严格锁外 fail-open 采集前 3 领涨股写入 `payload.top_leaders`（不增加 `degraded` 或 `errors`）；Event 1/watchlist 透传中文简称至 `matched_symbols[].name`；`ack_event()` 与 CLI 支持透传 `--sector-heatmap-url` 至 `mirror_sentinel_delivered_event`。
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_timeline_feed.py`：
    - **PR #237 P2 & EGM 拔刺**：`_PRIVATE_CN_SHORTHAND_RE` 整数千分位精确约束为 `(?:\d{1,3}(?:,\d{3})+|\d+)(?!,\d{3})(?:\.\d+)?(?![\d.])`（修复小数 `,300` Nit，放行 `碳酸锂成本85,000元/吨`）；新增 `_has_private_pnl_amount()` 拦截无前缀私域 `盈利85,000元`/`亏损12,500元`/`收益5万元`（仅公域财报主语子句豁免，强私域所有词仍硬拦）。
    - `_b_mainline()` 执行 `top_leaders` 二次清洗并按 **3→2→1→0 整只领涨股阶梯降级** 放入 `SUMMARY_MAX_LEN=240`（禁止拦腰截断、保留红灯后缀）。
    - `_extract_catalyst_entries()` 收敛为仅认 `matched_symbols` 与 `tickers`（删除顶层裸 `name`/`code` 错绑兜底，修复跳过无效项索引错位）；`_b_catalyst()` 标题对齐 `_b_defense` 为 `盘中催化：<简称>(<6位码>)`（缺简称回退 `盘中催化：<code>`）；`mirror_sentinel_delivered_event()` 锁外 fail-open 调 `/api/quotes/batch` 补全简称，`build_event_from_sentinel_event()` 保持纯函数零隐式网络 IO。
  - **P0 测试隔离与 P2 边界回归**：`test_runtime_intraday_sentinel.py`、`test_runtime_exit_lifecycle.py`、`test_runtime_timeline_feed.py` 统一挂 fail-loud `fetch_loopback_json` 守卫与临时空 `HEATMAP_STOCK_BOARD_CACHE_DIR`（消除真实 `:18975` HTTP 逃逸）；补齐缓存+batch、404/424/503 回退、302/userinfo/proxy/限体长、ST/停牌/`BEST科技`、多股防双括号、阶梯降级、`ack_event` URL 透传、`backfill_trade_date` 零 HTTP 及私域盈亏正则回归单测。
  - 更新 `README.md` 与控制面 `control-plane/{registry.json,skills.lock.json}`；保持 `SKILL.md` 零改动。
- **验证**：`/opt/homebrew/bin/python3.11` 下全量离线单测（含全局 `urlopen`/`OpenerDirector.open` spy 确认 0 次真实外发逃逸）、隔离 `HOME` 下 `tests/skill_harness` 与 `deploy_skills.py` dry-run、`registry validate`、`lock check`、`profile resolve project/modeskills`、隐私扫描与 GitHub Actions 5/5 见 PR #238。
- **限制**：`SKILL.md` 零改动；纯 stdlib，不触碰主仓、宿主目录或自动合并 PR；本机 `:18975` 或 `membership-index.json` 不可达/缺失时静默降级，不阻塞哨兵或时间轴落盘。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/{runtime_regime_context.py,runtime_sector_counter_trend.py,runtime_intraday_sentinel.py,runtime_timeline_feed.py},tests/{test_runtime_timeline_feed.py,test_runtime_intraday_sentinel.py,test_runtime_exit_lifecycle.py},README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(a-share-intraday-analysis): `runtime_timeline_feed.py` 新增 `emit` CLI（07:30/09:26 接入时间轴）与 PR #236 P2 收口

- **需求**：将 `07:30` 每日早盘财经汇总与 `09:26` 集合竞价首报接入 M1 脱敏交易时间轴 JSONL（item 360），并收口 PR #236 终审遗留的 2 个极小 P2。
- **实现**：
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_timeline_feed.py`：
    - 新增 `emit` 子命令与 `emit_timeline_event()`（纯 stdlib，零新增重导入）：支持简洁单行 flags（`--trade-date`、`--slot`、`--title`、`--summary`、`--timestamp`、`--category`、`--source`、`--market-light`、`--artifact-url`、`--ticker`、`--board`、`--tag`、`--dedupe-key`、`--no-replace`、`--timeline-dir`、`--dry-run`）与拒收 symlink（`O_NOFOLLOW` + 常规文件/大小校验）的 `--payload-file` 合并输入；扩展 `ALLOWED_SOURCES` 纳入 `scheduled_cli` / `pre_market_brief` / `auction_brief` 并提供 `normalize_a_stock_code` 别名。
    - 规范槽位归一化（如 `07:30` -> `slot_0730`、`09:26` -> `slot_0926`），默认 `dedupe_key=scheduled:{trade_date}:{slot}` 与 `replace_on_dedupe=True`（`--no-replace` 跳过并返回 `exit 0`）；`--market-light none` 置 `None` 避免污染灯色链；复用既有双层 `scan_timeline_privacy()` / `scan_privacy()` fail-closed 隐私闸门与锁/原子写管道，命中私域硬拦截（`exit 2`、不落盘、不回显原值）。
    - **PR #236 P2-1**：`_YUAN_QTY_RE` 与 `_SHARE_QTY_RE` 支持小数及可选中文量级单位 `(?:[千万])?`，在私域锚词上下文窗口内精准拦截 `5.2万元` / `1.2万股` 等表述，同时保持公开行情/催化（`85,000元/吨`、`每10股派3元`、`50,000手`、`公募重仓AI`）100% 放行。
    - **PR #236 P2-2**：`resolve_timeline_dir()` 改为惰性与动态基线 `resolve_runtime_dir(None)` 比较并对 `MODEBOT_TIMELINE_DIR` 执行 `.strip()`，消除同时设置 `MODEBOT_INTRADAY_DIR` 与 `MODEBOT_TIMELINE_DIR` 时 hook 与 CLI 落盘分叉。
  - `tests/test_runtime_timeline_feed.py`：新增 `07:30`/`09:26` 接入、幂等覆盖/`--no-replace`/`--dry-run`、中文量级隐私硬拦截与公开放行、`--payload-file`（含 symlink 拒绝）/路径防穿越/无效 URL 清洗及双环境变量一致性回归单测。
  - **PR #237 第 1 轮双路 EGM 盲审拔刺收口（4 P1 + 3 P2）**：
    - `resolve_timeline_dir()` 显式空串/纯空白 `timeline_dir` 或 `runtime_dir` fail-closed 抛 `ValueError`（杜绝回退生产目录）；仅 `env_timeline` 非空时才对比 `resolve_runtime_dir(None)` 并捕获 `ValueError`，防止脏 `MODEBOT_INTRADAY_DIR` 破坏显式隔离 `runtime_dir`。
    - `emit` 加载 `payload` 后第一时间（早于字段格式校验）全量扫描 `payload` 与原始 CLI 输入（`artifact_url` 原样透传至 `_prepare_candidate`，使含隐私参数 URL 硬拦截 `exit 2`，纯格式非法 URL 仍洗为 `None` 并 `exit 0`）；覆盖字符串 ticker spec 非法 `role` 并移除 `role: ""` 洗白死分支；全部 `ValueError` 与 `main()` 异常兜底改为静态错误消息，严禁向 `stderr` 回显未脱敏原文。
    - 合并 `dry_run` 分支至 `append_timeline_event(..., dry_run=False)`，隐私拦截在 `--dry-run` 下统一含 `"would_write": False`；`dedupe_key` 先经 `_ws()` 归一化消除连续空白误报 `truncated_by_cap`；统一 CLI 退出码使 `--dry-run` 超限/截断返回 `exit 1`。
    - 收窄公开财经误杀半径：`_YUAN_QTY_RE` 与 `_PRIVATE_CN_SHORTHAND_RE` 成本分支补充商品单价负向前瞻（放行 `碳酸锂成本降至5.2万元/吨`、`硅料现金成本4.2万元/吨`、`电池单瓦成本0.45元/W`），`_ctx_match()` 对紧邻/白名单动词修饰的公开市场主体（`大股东/控股股东/外资/北向/公募/机构/基金/险资/ETF` + `持股|持仓`）等长脱锚豁免且不削弱私域锚词拦截。
    - `_load_emit_payload_file()` 增加 `O_NONBLOCK` 防 FIFO 阻塞并采用二进制限长读取 `MAX_DAILY_BYTES + 1` 后 UTF-8 解码；`_pnum()` 先 `round(n, 4)` 再判 `> 0.0`；`_EMIT_SLOT_TIME_RE` 加 `re.ASCII` 并对齐 `"close" -> "15:00"`；统一 `_normalize_ticker_item`/`_normalize_board_item` 公共单元素 helper；`README.md` 注明含 `:` 名称走 `--payload-file`；补齐全部 6 组 P2-3 回归单测。
  - 更新 `README.md` 与控制面 `control-plane/{registry.json,skills.lock.json}`；保持 `SKILL.md` 零改动。
- **验证**：`/opt/homebrew/bin/python3.11` 下全量离线单测、隔离 `HOME` 下 `tests/skill_harness` 与 `deploy_skills.py` dry-run、`registry validate`、`lock check`、`profile resolve project/modeskills` 与 GitHub Actions 5/5 见本 PR。
- **限制**：`SKILL.md` 零改动；纯 stdlib，不触碰主仓、宿主 `~/.agents/skills/` 或生产 `~/.local/share/modebot-intraday/`；不自动合并 PR。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/runtime_timeline_feed.py,tests/test_runtime_timeline_feed.py,README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(a-share-intraday-analysis): 新增脱敏交易时间轴 JSONL 生产端（M1）

- **需求**：为独立只读消费端（`modebot-timeline`）提供确定性、纯 stdlib、强制过隐私闸门的每日脱敏交易时间序列 JSONL 生产端，自动镜像定时分析节点与盘中哨兵已交付事件，且保持 `SKILL.md` 零膨胀。
- **实现**：
  - 新增纯 stdlib 模块 `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_timeline_feed.py`：
    - 输出 Schema v1 紧凑 JSONL 至 `~/.local/share/modebot-intraday/timeline/YYYY-MM-DD.jsonl`（支持 `MODEBOT_TIMELINE_DIR` / `--timeline-dir` 覆盖，拒写 Git 仓库），`0700/0600` 权限、独立 `.timeline.lock` `fcntl.flock` + `os.replace` 原子写（锁内复检 symlink）、同 `dedupe_key` 幂等去重/覆盖、单日 `500` 条 / `2 MiB` 上限截断、严格 `YYYY-MM-DD` 日期与 `resolve()` 路径防穿越。
    - 对齐 M3 归一化契约：`tickers[].code` 按精确 2 位前缀补全为大写 `XXXXXX.(SH|SZ|BJ)`（`60/68/90/50/51/52/56/58 -> .SH`，`00/12/15/16/18/20/30 -> .SZ`，`43/83/87/92 -> .BJ`，其余裸 6 位跳过）；`tickers[].role` 仅允许 `"watch" | "sector_leader"`；`artifact_url` 仅允许无嵌入凭证、主机有效且过隐私闸门的 `https://` 链接；`timestamp` 强制解析并归一化为合法 `+08:00` ISO 时间戳（历史日期缺时间确定性落当日 `00:00:00+08:00`，写入层 fail-closed 拒收非法时间戳）。
    - 双层 fail-closed 隐私闸门复用 `runtime_feishu_deliver.scan_privacy()` 并叠加时间轴专属私域键/短语/词边界正则（`account_id`、仓位占比、私域金额、股数、私域角色与私域令牌）；彻底过滤 `portfolio_negative_alpha` / `ma_cache_missing` / `finagent_offline`；`position_defense` 仅用确定性公开价量模板构造，绝不透传成本/股数/浮亏/仓位/账户 ID 等自由文本；`sector_mainline_surge` 兼容 4A/4B 并保留 `red_light_guard` 与「红灯只观察不追高」提示。
    - 提供 `backfill_trade_date()`（逐条 `ValueError` 容错计数，只读回填 `state_chain` 与已 `delivered` 哨兵归档且同过白名单模板与隐私闸门）与 `backfill` / `inspect` CLI 子命令。
  - `runtime_state_chain.py`：`append_observation()` 原子写入成功后锁外 fail-open 调用 `mirror_state_chain_observation()`（带同目录导入回退，保留原返回值 `market_light` 不变并透传 `yellow_intraday_repair` 至时间轴）。
  - `runtime_intraday_sentinel.py`：`ack_event()` 仅在 `status == "delivered"` 且彻底释放 `.sentinel.lock` 后锁外 fail-open 调用 `mirror_sentinel_delivered_event()`（带同目录导入回退与不可达分支防护；`status == "failed"` 不写时间轴）。
  - 新增完整离线单测 `tests/test_runtime_timeline_feed.py`（全量使用 `tempfile.TemporaryDirectory()` 与 `MODEBOT_TIMELINE_DIR` 隔离，覆盖 Schema v1、M3 契约、隐私硬拦截、`position_defense` 剥离、3 类事件过滤、去重/权限/截断/防穿越/并发、双源锁外 fail-open 集成、端到端回填与 CLI smoke）。
  - 更新 `README.md` 与控制面 `control-plane/{registry.json,skills.lock.json}`；保持 `SKILL.md` 零改动。
  - **第 1 轮双路 EGM 盲审拔刺收口（3 P0 + 6 P1 + 3 P2）**：
    - `position_defense` 严禁回退读取 T-1 `regime_light`（仅读当日 `market_light`），且 `ma10_unadjusted_ex_dividend=True` 时置 `ma10=None`。
    - 双向修复隐私闸门：英文 `account` 须带 ID/编号后缀、金额/股数改为邻近 ±16 字私域锚词窗口匹配并收窄 `TIMELINE_EXTRA_PRIVATE_PHRASES` 为复合短语（放行公开行情/催化与 `official account` / `公募重仓AI` 等）；补齐 `weight_pct`/`cost`/`pnl`/`shares`/`qty` 键值及中文简写（`成本 26.54`/`硬止损 24.95`/`浮盈 +5.2%`）硬拦截；非法/空白 `role` 统一返回静态标签 `"timeline-private-role:disallowed"` 不回显原值。
    - `resolve_timeline_dir()` 修正优先级为显式 `timeline_dir` > 自定义 `runtime_dir` > `MODEBOT_TIMELINE_DIR` > 默认值。
    - 按 `timestamp` 升序合并排序落盘与派生 `light_chain`、`replace_on_dedupe` 截断保护新写入目标记录、`backfill_trade_date()` 单次持锁批量原子写并复用 `runtime_state_chain` 3 日红绿灯派生（返回 `sources_checked`、跳过 symlink）、哨兵时间戳优先 `created_at`、`.timeline.lock` 加 `O_NOFOLLOW`、捕获 `UnicodeDecodeError`、修复 `_truncate_text` 重复拼接 `"红灯只观察不追高"`、改用模块级单锁并清理钩子冗余 `sys.path.insert`。
    - 瘦身 `runtime_timeline_feed.py` 至 **754 行**（删除无上游生产者的投机分支与重复扫描），补齐真实 `run_precheck -> claim -> ack` 端到端测试与双向隐私回归。
- **验证**：`/opt/homebrew/bin/python3.11` 下全量离线单测、隔离 `HOME` 下 `tests/skill_harness`、`registry validate`、`lock check`、`profile resolve project/modeskills`、`deploy_skills.py` dry-run、隐私扫描与 GitHub Actions 5/5 见本 PR。
- **限制**：`SKILL.md` 零改动；仅输出脱敏公开市场与防线观察事实，不触碰主仓、宿主 `~/.agents/skills/` 或生产 `~/.local/share/modebot-intraday/`；不自动合并 PR。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/{runtime_timeline_feed.py,runtime_state_chain.py,runtime_intraday_sentinel.py},tests/test_runtime_timeline_feed.py,README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(a-share-intraday-analysis): 盘中哨兵新增通道 4B「弱势抗压穿越板块探测」

- **需求**：全 A 大跌弱势盘面下（如 `2026-12-30` 全 A `-2.44%`、下跌占比 `83.88%`、`电池化学品(884310.TI)` 逆势 `+3.20%`、超额 `+5.64pp`、成交 `156.3亿`），现有 Event 4（4A `15m_concept_surge`）仅扫 `universe=concept` 且仅盯 15 分钟瞬时急拉，漏抓具隔夜红头文件硬催化的行业级逆势穿越主线。
- **实现**：
  - 新增纯 stdlib 无循环共享模块 `skills/a-share-intraday-analysis/scripts/runtime_sector_counter_trend.py`（并由 `runtime_counter_trend_radar.py` 直接复用 `SHARED_THEME_KEYWORDS`）：
    - `COUNTER_TREND_DEFENSIVE_EXACT_NAMES`：废除危险子串（杜绝误杀 `电力设备`/`电力自动化`/`AI电力`），改为精确防御行业名集合并补齐 `通信服务`/`石油加工贸易`/`啤酒`/`调味发酵品`/`肉制品`/`农产品加工`/`白色家电`/`热力`/`新能源发电` 及 884 防御子行业 `冰洗`/`空调`/`果蔬加工`/`电能综合服务`/`航空运输`/`焦炭加工`/`油服工程`。
    - `COUNTER_TREND_SYNONYM_MAP` & `OVERBROAD_SHARED_TOKENS`：清理过泛词（裸 `组件`/`芯片`/`GPU`/`UPS`/`出口管制` 等），同源基于 `SHARED_THEME_KEYWORDS` 收窄衍生。
    - `SECTOR_CHAIN_BUCKETS` & `sector_chain_cooldown_key`：同产业链 881 二级 / 884 三级 / 概念（如 `881281.TI 电池` + `884310.TI 电池化学品`）共享 180m 冷却桶 `sector_chain:<bucket>`。
    - `render_sector_surge_card`：由 `claim_event` 为 `sector_mainline_surge` 自动附加，显式透传 `trigger_channel`、`guard_note`、`catalyst_gate`、`matched_hard_verbs`。
  - `skills/a-share-intraday-analysis/scripts/runtime_intraday_sentinel.py`：
    - 复用 `event_type="sector_mainline_surge"`（零改动 `SKILL.md`），总日上限 `SECTOR_SURGE_DAILY_CAP = 2` 且 4A/4B 各硬上限 `1` 条（`sector_surge_4a_quota_used` / `sector_surge_4b_quota_used`，热升级兼容旧状态），满额直接短路跳过 HTTP/SQLite（0 `degraded`）。
    - **P0-1 催化门禁与 SQL 下推**：`_load_finagent_24h_posts` 参照雷达按 naive UTC SQL 下推 24h 窗口（`LIMIT 5000`，`passthrough` 覆盖逗号/T/字母/空格分隔 `+`/`Z`/`z`/`substr(col,20) LIKE '%-%'`），SQL + Python 双层过滤 `is_reply`/`is_repost`/`RT @`/`inReplyToStatusId`；`_concept_term_matches` 按 ASCII 首尾字符加词边界；`_counter_trend_search_terms` 过滤 `GENERIC_SECTOR_BLOCKLIST` 与 `OVERBROAD_SHARED_TOKENS` 阻止泛本名（如 `半导体`/`机器人`）回灌；4B 硬门禁收严为 `>= 2` 位独立去重作者（按 `author`+`text_hash`）或 `>= 1` 位命中非利空 `HARD_CATALYST_VERBS`；无催化极强兜底收紧为 `alpha>=4.5`、`daily>=2.0`、`decliner<=30.0`。
    - **P0-2 强制有效宽度与排序键修复**：4B 对 `industry` 与 `concept` 一律强制非 stale 有效 `breadth`（`decliner_share_pct <= 35.0`、`valid_quote_count >= 5`，彻底删除无宽度穿透）；合并排序引入 `breadth_passed` 防 4A 差宽度（`decliner=85%`）误压 4B；`_event_priority_key` 对 4B 按 `alpha_pct` 而非 15m `relative_strength_pct` 排序。
    - **P0-3 首轮暴跌红灯警示与跨源透传**：删除重复的 `_resolve_current_market_light`，统一复用 `_read_effective_market_light`（含同轮切灯与在途未 ack 红灯）；Event 2 经 `breadth_sink` 回传本轮已采 `decliner_share_pct`（覆盖首轮 `70%–83%` hithink 兜底），当前 `red` 或首轮 `market_decliner_share_pct >= 70.0` 时强置 `red_light_guard=True` 与 `guard_note="红灯防守期·仅作观察池锚定，禁追高开仓"`。
    - **P2 收口**：`_collect_active_cooldown_keys` 在初始与 `is_emergency`/`upgrade_key` supersede 重建 `active_cooldown_keys` 时统一保留 `extra_cooldown_keys`。
  - 更新 `tests/test_runtime_exit_lifecycle.py`、`tests/test_runtime_intraday_sentinel.py`（补齐 EGM 第 1 轮 + 最终收口全部边界回归与 `2026-12-30` 38 行业结构合成复现）与 `README.md`；保持 `SKILL.md` 零改动。
- **验证**：已完成 PR #235 第 1 轮双路 EGM 盲审拔刺与最终 3 P1 + 3 P2 精准收口；`/opt/homebrew/bin/python3.11` 下单测、隔离 `HOME` 下 `skill_harness`、`registry validate`、`lock check`、`profile resolve project/modeskills`、`deploy_skills.py` dry-run、隐私扫描与 GitHub Actions 5/5 见 PR #235。
- **限制**：`SKILL.md` 零改动；`finagent_monitor_v3.db` 离线/缺库时仅极强已验证宽度 `industry`（`alpha >= 4.5`, `daily >= 2.0`, `decliner <= 30.0`）兜底并提示实时核验；不触碰宿主技能目录、生产状态目录或自动合并 PR。
- **交付**：`skills/a-share-intraday-analysis/{scripts/{runtime_sector_counter_trend.py,runtime_counter_trend_radar.py,runtime_intraday_sentinel.py},tests/{test_runtime_intraday_sentinel.py,test_runtime_exit_lifecycle.py},README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(quant-stock-selection): `right-side-bull-alignment-v1` 增加 N 日静默首触发去重与盘后板块前瞻联动

- **需求**：阶段 1 DuckDB 实证显示全市场裸跑 `right-side-bull-alignment-v1` 日均 `201–373` 只、5 日重复率 `72.5%–78.9%`，2Y 同口径净超额为负；在不照搬任何外部策略、不破坏既有 `evaluate()` 与默认批量扫描行为的前提下，补齐前置 N 日静默首触发去重与盘后 `SectorPanel` 前瞻联动门禁。
- **实现**：
  - `skills-unified/01-investment/quant-stock-selection/scripts/right_side_bull_alignment.py`：
    - 治理 ①（`--quiet-days N`，`1 <= N <= 60`，拒绝 `None`、布尔与越界）：新增纯函数 `check_prior_quiet_window()`（非法 `payload`、`_prepare` 错误、缺 `code`/`name` 或 `market_dates` 无任何 `< as_of` 有效日期均抛 `ValueError` fail-closed）与 CLI 单股外层标注 `apply_quiet_window_overlay()`（不改 `evaluate()` 本体契约；前置可评估历史不足 `N` 日时在 `uncertainties` 告警，`invalid_input`/`insufficient_data` 置 `repeat_trigger: null`）。批量模式通过轻量只读 SQL `SELECT DISTINCT date FROM v_daily_qfq` 单独拉取全市场有序去重 `market_dates` 按市场交易日判定前置窗口（防 `--codes` 子集停牌跨日塌缩并消除二次 CSV 扫描），动态扩充回看窗至 `max(140, 140 + 2N)` 个自然日，同步对齐显式 `--max-ma5-bias` 与 `--min-turnover-yuan`（历史当日 `amount` 缺失或低于门槛视作未入选）；未传 `--codes` 时按倒序 `stop_on_first=True` 早停，传 `--codes` 时保留升序完整 `prior_eligible_dates`；重复触发标为 `excluded_repeat` 并记录 `summary.raw_eligible_count`、`summary.excluded_repeat_count`、`summary.quiet_window_incomplete_count`（短历史放行候选告警）与 `evaluations[].prior_eligible_dates`。`summarize_clusters()` 保留结构 `eligible_count`（含 `excluded_repeat` / `excluded_sector_gate` / `excluded_sector_unmapped`）防止连续强势主线掉榜，新增 `fresh_eligible_count` 统计未因重复触发剔除的首触发数。
    - 治理 ②（`--sector-panel <JSON>` + `--sector-gate-mode {tag,filter}`）：先执行轻量 `_prevalidate_sector_panel`（校验 `as_of == scan as_of`、`sectors`/`members` 数组、`provenance`/`membership`/`snapshot_dates` 严格类型、归一化 `sector_code` 唯一性、拒绝 `885*/886*.TI` 概念面板代码、以及 `ma20_scope == "ths_industry_l2_90"` 时仅允许 `881*.TI`），再校验 DuckDB `as_of` 存在性，通过后才零外部 I/O 复用 `sector_relative_strength.evaluate()`；`--sector-gate-mode` 未配 `--sector-panel` 时报错退出 2。按规范化 `sector_code` 字典对齐（不依赖列表顺序），同源从 `sector_panel["sectors"][].members[]` 建立个股→主行业映射（多行业优先 `sector_passed=True`，再按 `False` 优于未评估 `None`、未舍入 `momentum_score` 降序、`sector_code` 升序确定性取优，含 `sector_is_rs_leader`；缺失 `ma20_scope` 严格保留 `null` 不伪造默认值）。`tag` 模式保留全部并置顶强板块（`SectorPanel` 为 `insufficient_data` 时不按 `mapped` 扰动技术排序）；`filter` 模式硬筛仅留 `sector_passed=True`，拆分 `summary.excluded_sector_gate_count`（`status_counts["excluded_sector_gate"]`）与 `summary.excluded_sector_unmapped_count`（`status_counts["excluded_sector_unmapped"]`），而 `summary.sector_unmapped_count` 在 `tag`/`filter` 下均统一等于 `sector_gate.unmapped_candidates`（恒等式 `raw_eligible_count == eligible_count + excluded_repeat_count + excluded_sector_gate_count + excluded_sector_unmapped_count`）。SectorPanel 返回 `insufficient_data`（如有效行业 `< 3` 或 benchmark 不足 61 根返回空行业列表）时保留 `sectors_total` 与 `mapped=True` / `sector_passed=None` 不虚增未映射数，`filter` 模式 fail-closed 清空 `candidates`、置报告 `status="insufficient_data"` 且 `coverage.sufficient=false`。顶层新增对称 `sector_gate` 摘要块（禁用态同样含 `errors: []`），`partial` 态透传 `snapshot_dates`，`filters` 记录新参数，`uncertainties` 显式披露仅作盘后前瞻研究过滤、不构成无前视历史回测证明。
  - 扩充 `tests/test_right_side_bull_alignment.py`（48/48 全覆盖：新增协调方双路盲审 3 P0 + P1/P2 回归，含畸形 `snapshot_dates`、`quiet_days + min_turnover_yuan`、`stop_on_first` 早停、短历史告警、`ma20_scope=None`、概念码/非 L2 拦截、重复 `sector_code` 与 DuckDB 滞后时零调用 `srs.evaluate`、`coverage.sufficient=false`、`tag` 排序不扰动、`sector_gate` Schema 对称与恒等式对账）；修正 `README.md` 概念集群排序描述并同步 `references/right-side-bull-alignment-v1.md`；保持 `SKILL.md` 与 `control-plane/registry.json` 未改动（`project/modeskills` tokens 零膨胀）。
- **验证**：已过作者侧 2 轮 + 协调方独立双路 EGM 盲审（拔刺本轮 3 P0 + 2 P1 + 文档 P2，最终 0 P0 / 0 P1）；`/opt/homebrew/bin/python3.11` 下通过 `validate_skill.py`（118 SKILL lines）、`right_side_bull_alignment.py --self-test`、`quant-stock-selection/tests`（48/48 OK）、隔离 `HOME` 下 `tests/skill_harness`（66/66 OK）、`registry validate`（0 errors / 3 条既有 warning）、`lock check`（0 diffs）、`profile resolve project/modeskills`（7633/8000 tokens，余量 367）、隔离 `HOME` 下 `deploy_skills.py` dry-run（exit 0，0 conflicts）；隐私扫描 0 命中。
- **限制**：板块联动基于当期 `SectorPanel`，仅作盘后前瞻研究过滤，不构成无前视历史回测证明；`SKILL.md` 与 `control-plane/registry.json` 未修改，默认不传新参数时既有契约 100% 不变。
- **交付**：`skills-unified/01-investment/quant-stock-selection/{scripts/right_side_bull_alignment.py,tests/test_right_side_bull_alignment.py,references/right-side-bull-alignment-v1.md,README.md}`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### feat(intraday, quant): 概念成分增量缓存与 15 分钟主线加速哨兵

- **需求**：`sector-universe` 有概念目录但没有 `885*/886*.TI` 成分缓存，右侧集群和穿越雷达在概念维是空的；成分缓存与显式板块映射互相整对象覆盖；超级大桶/噪声概念易污染下游标签；哨兵还没有 15 分钟概念加速事件，主线加速会和持仓告警抢同一条配额。
- **实现**：
  - `sync_concept_constituents.py`：复用 `run_hithink_cmd(..., require_env_file=True)` 刷新 `catalog_cn_concept.json`（默认 14 天）并原子写入 `constituents_<code>.json`（默认 7 天，空 `items: []` 自动重拉自愈）。`--codes` 只拉指定代码；否则按板块 `amount` 取 Top N，去掉 71 项共享宽篮/财报/地域/样式噪声（`is_noise_concept_name`，纯 ASCII 词边界正则），再并上目录里精确匹配的 19 项 `<=600` 核心细分概念名（移除 `人工智能`/`芯片概念`/`DeepSeek概念` 大桶；缺失显式写入 `core_concept_not_in_catalog:<name>` 告警）。`--boards-url` 强校验回环主机且非回环 fail-fast 退出 2、`--boards-json` 兼容数组或对象。`:18975` 不可达且选中非空时才记 `degraded_to_core_whitelist`；空成分或单只失败均不覆盖旧缓存（记 `empty_constituents:<code>`）；超过 `MAX_CONCEPT_CONSTITUENTS = 600` 正常写入并记入 `oversized_count`/`oversized_codes`；`skip_fresh` 不进 `warnings`、`--dry-run` 输出至独立 `planned_codes`；`--sleep-sec` 拒绝非有限/负值且末次不多余 `sleep`；双故障导致 0 选中且非 `--dry-run` 时退出 1。
  - `right_side_bull_alignment.py`：`code_sector_map.json` 与 `--sector-map`（兼容 `{"codes": {...}}`）按字段合并。非空 `industry` 才覆盖；`concepts`（含单数 `concept`）去重并集。`summarize_clusters` 把 `invalid_input` 排除出分母；概念成分命中 71 项噪声表或 `len(items) > 600` 时保留简称兜底 `names` 但跳过挂载 `concepts`（行业与显式映射不受 600 限制）；概念榜按富集度排序（`eligible_count >= 3` 优先，组内 `(-eligible_share, -early_stage_count, -eligible_count, name)`），行业榜保持原排序。
  - `runtime_counter_trend_radar.py`：传入 `--code-themes-json` 时仍读取默认 `sector-universe`，除非 `--no-default-sector-cache` 或显式 `--sector-cache-dir`；直接复用 `runtime_intraday_sentinel` 的 71 项噪声表与 `is_noise_concept_name`；概念成分命中噪声表或 `len(items) > 600` 时跳过挂载，涨幅榜 `board_rows` 排序前同步过滤噪声概念（仅显式 `theme_keywords` 命中时豁免；行业 `881*.TI` 与显式映射不受 600 限制）。
  - `runtime_intraday_sentinel.py`：新增 `sector_mainline_surge`（Event 4，在 Event 3 之后运行，优先级 5，低于 `catalyst_alert:4`；独立日上限 `SECTOR_SURGE_DAILY_CAP = 2` 且经 `sector_surge_quota_used` 追踪；新增 45m 事件级全局冷却 `sector_surge:__global__` 且在途有 surge 时早返跳过新请求）。不进入 `POSITION_QUOTA_EVENT_TYPES`，使用非持仓 2 条保底。`is_emergency=False`、`consumes_quota=True`、`local_chat_only`、`allow_feishu=False`、单概念冷却 180 分钟。请求 `:18975` 回环 origin `/api/rotation/summary?window=15&universe=concept&view=matrix&limit=400`（优先读 `rows`，为空再回退 `summary.strengthening`），先全量校验再按 `(-rel, -abs_ret, -amount, code)` 跳过已冷却/在途概念选首个未冷却 Top 1。五重门禁：09:45 后且避开避让窗、`http_status<400`/`error_category` 空/`collection_error` 空/`stale=false`/`collection_state=ready`/`universe=ths_concept`/`minutes=15` 非 bool/非跨日且 360 秒内（仅 `provisional=true` 或 `window.status` 属 `provisional`/`partial`/`warming_up`/`pending` 时静默等待 `degraded=0`，空或未知错误态记 `degraded=1`）、分时段成交额 09:45-10:15≥30亿 / 10:15-11:30≥60亿 / ≥13:05≥100亿（写入 `min_amount_threshold_yi`）、仅用 71 项共享噪声表（剥离 `GENERIC_SECTOR_BLOCKLIST` 不误杀 `人工智能`/`军工`）、三因子同时达标且 `ack(delivered)` 后才写单概念 180m、全局 45m 冷却与配额。仅当 `not skip_finagent and finagent_db` 时以只读 `?mode=ro`（WAL 活体可见，无 `immutable=1`）统计近 24 小时独立作者数 `finagent_catalyst_count`（剥离 URL、ASCII 字母数字词边界、排除 `etc`/`mr` 歧义词、括号拆分去尾部“概念/板块/股票”、RFC2822、`created_at` 回退 `fetched_at`、无作者兜底 `anon:<source>:<post_id>`），删除 `catalyst_sample_note`。`precheck --skip-sector-surge` 可关。
- **自查**：完成 PR #233 第 1 轮双路 EGM 盲审拔刺与最终拍板收口微修；精简两份 `SKILL.md` 将细粒度参数下沉至 `README.md` 与参考文档，`sync_concept_constituents.py` 纳入 `validate_skill.py`；新增跨 skill 71 项噪声表一致断言，并修复 `test_runtime_exit_lifecycle.py` 漏网离线 HTTP 守卫、`setUp` 伪降级污染与 `test_red_light_7` 漏挂守卫。
- **验证**：`/opt/homebrew/bin/python3.11` 离线全绿：`validate_skill.py` OK、`quant-stock-selection/tests` 42/42 OK、`a-share-intraday-analysis/tests` 181/181 OK（含 `test_runtime_exit_lifecycle.py` 0 次真实 HTTP）、隔离 `HOME` `tests/skill_harness` 66/66 OK；`registry validate` 0 errors / 3 原有 warnings、`lock check` 0 diffs、`profile resolve project/modeskills` 7633/8000（余量 367）、`agent/global` 7021/8000、`deploy_skills.py` dry-run 通过。未合并。
- **限制**：核心概念名必须在 `catalog_cn_concept.json` 里精确匹配，匹配不到写入 `core_concept_not_in_catalog:<name>` 告警，不编造代码。`:18975` 不健康时主线加速静默跳过。不修改本机 `~/.local/share/modebot-intraday/`、`~/.finagent/` 或宿主技能目录。
- **交付**：`skills-unified/01-investment/quant-stock-selection/{scripts/sync_concept_constituents.py,scripts/right_side_bull_alignment.py,scripts/validate_skill.py,tests/test_sync_concept_constituents.py,tests/test_right_side_bull_alignment.py,references/right-side-bull-alignment-v1.md,README.md,SKILL.md}`、`skills-unified/01-investment/a-share-intraday-analysis/{scripts/runtime_counter_trend_radar.py,scripts/runtime_intraday_sentinel.py,tests/test_runtime_counter_trend_radar.py,tests/test_runtime_intraday_sentinel.py,README.md,SKILL.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(intraday, quant): 弱势穿越主线雷达、选股滞后兜底与哨兵主线独立配额

- **需求**：持仓类常规告警占满日配额 8 后，主线板块加速没有保底名额；收盘复盘与竞价直读缺少只读的弱势穿越主线判定；本地前复权日线落后时板块面板只能人工同步，右侧多头扫描也看不出细分方向的早期集群。
- **实现**：
  - `runtime_intraday_sentinel.py`：`DAILY_QUOTA_LIMIT` 仍为 8。持仓域 `POSITION_QUOTA_EVENT_TYPES`（`position_defense`、`portfolio_negative_alpha`）常规上限 `POSITION_REGULAR_QUOTA_CAP = 6`，另外 `NON_POSITION_RESERVED_QUOTA = 2` 留给 `catalyst_alert`、耗配额的 `market_light_shift` 和以后的板块事件。`is_emergency` 不占配额。两类计数只在 `ack status=delivered` 且 `_is_regular_quota_event` 时增加；`failed` / `expired` 不扣。在途 `pending`/`in_flight` 计入预留。旧状态缺少 `position_quota_used` 且 `daily_quota_used > 0` 时回退为 `min(daily_quota_used, 6)`。heartbeat 的 `stats` 带 `position_quota_used` 与 `non_position_reserved_quota`，中文心跳行不写这些整数。
  - `runtime_counter_trend_radar.py`（纯 stdlib）：只读判定三条件。概念涨幅 Top 10 与昨日涨停前 2 都必须当日翻红或跑赢中位数，触发子因写入 `facts`。股票没有 `theme` 时用 `--code-themes-json` 或 `sector-universe` 的 `catalog_*.json` + `constituents_*.json` 反查；两者都没有则 `unverified_gaps` 写入 `pool_theme_mapping_unavailable`。市场上下文接受 `breadth` / `close_breadth` 的 `down_ratio`（0 到 1 乘 100）与 `flags.market_light`，未传 `--market-json` 时只读 `<as_of>.jsonl` 末条或 `regime_context_<as_of>.json`。FinAgent 时间按 UTC 解析并支持 RFC2822；窗口终点默认 `--cutoff-time 23:59:59`，输出 `catalyst_window_start` / `catalyst_window_end`；当日 `pools` 缺失时用 T-1 梯队并记 `auction_pools_t_minus_1`。查询为 `raw_events LEFT JOIN normalized_posts`，优先 `canonical_text` 与 `normalized_text_hash`。缺库记 `finagent_unavailable`，`file:...?mode=ro`，不写库、不改状态、不读 `portfolio.sqlite`。
  - `build_sector_panel.py`：无 `--auto-sync` 时落后仍 fail-closed，保留原有 prose，并追加 `local_latest_date`、`expected_as_of`、`recommended_cmd`、`sync_attempted: false`。`--auto-sync` 在远端行业请求之前，经 `_duckdb_lock.run_hithink_cmd("data", "sync", require_env_file=True, duckdb_timeout=180)` 同步。没有 CLI `--sync-cmd`。失败保留脱敏退出码并 `sync_attempted: true`。本地日期超前不自动同步。
  - `right_side_bull_alignment.py`：`cluster_summary` 先从 `catalog_industry.json` / `catalog_cn_concept.json` + `constituents_*.json` 建代码反查，再叠加可选 `code_sector_map.json` 与 `--sector-map`。只输出 `eligible_count > 0` 的行业和概念各 Top 15。`sample_count` 不含前置排除和 `insufficient_data`。单股 `evaluate()` 字段不变。`--self-test` 与 `--sector-map` 互斥。
- **自查**：配额只在送达入账；紧急事件穿透；持仓满 6 后真实催化和切灯仍可占用保底 2 条；雷达缺文件退出 0 并写缺口，非法 `--as-of` 退出 2，单测不打开用户默认 finagent 库；同步不接受任意命令，与查询共用 `_duckdb_lock`；集群字段为追加项。测试与文档只用合成代码，不写真实账户或持仓。
- **验证**：`/opt/homebrew/bin/python3.11` 下 `a-share-intraday-analysis/tests` 174 项、`quant-stock-selection/tests` 33 项；隔离 `HOME` 下 `tests/skill_harness` 66 项全绿。`registry validate` `error_count=0`（3 条既有未登记 warning）、`lock check` `diff_count=0`、`profile resolve project/modeskills` 7 个技能 / 7787 tokens。2026-12-28 只读 dry-run：`market_context_missing` 消失，涨停题材桶 28 个非空，生产文件 mtime 未变。GitHub Actions 与 `mergeStateStatus` 见本 PR，未合并。
- **限制**：保底 2 条给非持仓常规事件（催化、耗配额切灯、以后的板块事件），不依赖不存在的 `board_rapid_move` 生产者。雷达不替代 90 行业 MA20 门禁，也不做可买性过滤。`--auto-sync` 默认关闭。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/{runtime_intraday_sentinel.py,runtime_counter_trend_radar.py},tests/{test_runtime_intraday_sentinel.py,test_runtime_counter_trend_radar.py},SKILL.md,README.md}`、`skills-unified/01-investment/quant-stock-selection/{scripts/{build_sector_panel.py,right_side_bull_alignment.py},tests/{test_build_sector_panel.py,test_right_side_bull_alignment.py},references/{right-side-bull-alignment-v1.md,sector-relative-strength-v1.md},SKILL.md,README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(a-share-intraday-analysis): 盘中哨兵 T+1/左侧 MA10 纠偏、跨日移动止盈与时间止损

- **需求**：2026-12-29 盘中零 LLM 哨兵暴露三处缺口：买在 MA10 下方或当日 T+1 新仓被反复报 `trend_below_ma10`；`position_peak_pnl_pct` 随按日 `sentinel_state` 清零，没有跨日高水位、分批止盈和移动止盈；趋势破 MA10 没有 `14:30` 前观察 / 尾盘确认分层，也没有按真实交易日计的 3/5 日时间止损只读巡检。
- **实现**：
  - `runtime_intraday_sentinel.py`：`qty>0` 且 `available_qty`/`sellable_qty==0`，或当日 `open` 契约 `effective_date==today`，标 `t_plus_1_locked`。止损类卡片只写「当日 T+1 不可卖，仅列明日开盘/尾盘预案」，并抑制非紧急 `trend_below_ma10`。成本低于有效 MA10（无成本时回退契约 `entry_zone` 上沿，除权未复权均线不计）为 `left_rebound`，MA10 记为上方反抽压力，防守取契约失效位与分轨硬止损中更严者（主板 `-6%` / 20cm `-8%` / 北交 `-10%`）。
  - 运行目录新增 `position_highwater.json`（`os.replace` 原子写，与按日状态解耦）。清仓删除；无除权时成本相对变动 `>3%` 或 `decision_id` 变更重置并写原因；除权日把峰值换到除权价且不发分批/移动止盈。黄/红灯或无灯（`regime_fallback`）浮盈 `+5%`、绿灯 `+8%` 一次性 `profit_take_partial`。峰值浮盈达主板 `5%` / 20cm `7%` / 北交 `9%` 后，从峰值回撤主板 `3.5%/5%`、20cm `4.5%/7%`、北交 `6%/8.5%` 触发 `trailing_profit_stop`。同层去重；尾盘确认与清仓档用独立升级键，避免被早盘观察冷却吞掉。硬止损全时段 `hard_stop_immediate` 且为紧急事件。全部事件保持 `local_chat_only` 与 `allow_feishu=False`。
  - `runtime_trade_lifecycle.py` 新增只读子命令 `check-time-stops`：用 `runtime_calendar` 缓存计持有交易日（含生效日；活跃默认 3、趋势默认 5），浮盈未达 `+2%` 或无行情列入 `time_stop_due`，不改账本、不下单。
- **盲审拔刺**：修正既有 PR-2 用例在硬止损升为紧急事件后先引用未赋值 `ev2` 的问题，并把损坏账本渲染指回持仓事件；硬止损行情的 `prev` 必须与 `prev_close_for_ex_div` 对齐，否则 `>=1%` 缺口被当成除权并屏蔽止损；左侧反抽只抑制独立 `trend_below_ma10`，曾有浮盈再跌回 `+0~2.5%` 的 `profit_protection` 仍保留；主板 `-6%` 硬止损改为紧急事件后不再占日配额，相关认领顺序与配额用例按新严重度更新；分批/移动止盈在 T+1 下不再把「建议减半/清仓」拼进同一句。
- **盲审第 1 轮**：
  - `left_rebound` 改为持久化 `ever_above_ma10`：只有当前与历史都没站上过有效 MA10 才算左侧；右侧盈利后 MA10 抬过成本，高位再破 MA10 仍发 `trend_below_ma10`。当日上影不记为站上。
  - `first_profit_alerted` / `trailing_alerted_tier` 只在 `ack status=delivered` 时写入。入队只靠未完结队列去重。高水位在哨兵锁内重读后只单调合并峰值与 `ever_above_ma10`。
  - 除权日同时屏蔽未复权 `contract_invalidation_price` 与 `entry_zone`，不抹当日盘中高点；下一非除权日清 `ex_dividend_shield` 与 `reset_reason`。
  - 当日新仓（含 `intraday_added` 且无成交价的 override 新仓，记 `t_plus_1_locked` / `intraday_override_added`）峰值只用现价；跨日老仓才用全日最高价。
  - 避让窗不再放行非紧急 `intraday_watch`。日配额用例恢复「超过 8 条常规告警时最低危被截断」。`deep_loss_alert(emergency)` 排在 `hard_stop` 之前；同档硬止损 24h 不重复，更深的 `-10%` 仍升级。
  - 分批止盈只认 T-1 状态链或新鲜 `regime_context.market_light`。缺灯、陈旧或只有 `personal_style_fit` 时回退 `+5%` 并设 `regime_fallback`。`trailing_warn`、`trailing_clear` 与 `close_confirm` 使用独立升级键。左侧反抽下破 MA10 不触发 `profit_protection`。
  - `check-time-stops` 接受 `positions` 列表；输出 `count_basis=inclusive_of_effective_date`；缺年历标 `calendar_incomplete` 且 `degraded`；账本 `unreadable` 退出码 1，`corrupt_partial` 为 `degraded`。
  - 高水位改用 `aux_dir/.highwater.lock`（先哨兵锁再高水位锁）。损坏 JSON 备份为 `.corrupt` 并计入降级。飞书隐私门禁补上本 PR 的价格与止盈字段及对应中文短语。
- **验证**：`/opt/homebrew/bin/python3.11` 下 `a-share-intraday-analysis/tests` 164 项；隔离 `HOME` 下 `tests/skill_harness` 66 项；`registry validate` 0 错误（3 条既有未登记技能 warning）；`lock check` 0 差异；`profile resolve project/modeskills` 通过（7 skills / 7708 tokens）。GitHub Actions 与 `mergeable_state` 见本 PR，未合并。
- **限制**：哨兵下午窗口止于 `14:50`，`close_confirm` 实际可触发到该时刻；`check-time-stops` 缺覆盖年日历时标 `calendar_incomplete`，不回退自然日；不修改本机 `~/.local/share/modebot-intraday/`、宿主技能目录，也不合并本 PR。测试只用合成数据。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/{runtime_intraday_sentinel.py,runtime_trade_lifecycle.py,runtime_feishu_deliver.py},tests/{test_runtime_exit_lifecycle.py,test_runtime_intraday_sentinel.py},SKILL.md,README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(finagent-monitor): v3-ingest 非交易时段重点博主白名单 x-authors 兜底回补

- **需求**：给 `v3-ingest` 补开重点博主（含 `@livermoerR`）非交易时段 `x-authors` 兜底回补，且严格避开 A 股交易时段与汇报高峰，防止全量放开作者同步、长文深取或异常拖挂主采集。
- **实现**：
  - 新增 `scripts/ops/finagent-offhours-author-backfill.py`：独立开关 `FINAGENT_ENABLE_OFFHOURS_AUTHOR_BACKFILL`（默认 `false`）与白名单 `FINAGENT_AUTHOR_BACKFILL_LIST`；按 `Asia/Shanghai` 对齐 PR #223 禁止工作日 `09:00–15:30`（覆盖 `09:15–11:35` / `12:55–15:05`），避让 `07:20–07:40` 与 `19:50–20:10` 汇报高峰；持久化游标每轮最多轮转 `FINAGENT_AUTHOR_BACKFILL_MAX_AUTHORS`（默认 2）位、每位最多 `FINAGENT_AUTHOR_BACKFILL_PER_AUTHOR_LIMIT`（默认 50）条；`fcntl.flock` 单进程锁、冷却 ≥3600s、单博主串行超时（默认 180s）、连续失败熔断（默认 3 次 / 6 小时）；输出 `AUTHOR_BACKFILL_SKIP/DONE` 含 skipped_reason、扫描数、新增/去重跳过/失败数与耗时；失败不影响主退出码。
  - `scripts/ops/finagent-monitor-v3-ingest-only.sh` 主列表采集成功后以 `|| true` 调用上述回补；主采集继续硬关 `FINAGENT_ENABLE_AUTHOR_SYNC=false` 与 `FINAGENT_ENABLE_LONGFORM=false`，回补子进程强制 `FINAGENT_X_CROSS_CHANNEL_DEDUP=true`、关闭链接抓取/OCR/长文并复用既有 `source_post_id` 幂等去重；`kaze` 后端安全跳过 `unsupported_backend`。
  - 更新 `references/com.nexalpha.finagent-monitor-v3-ingest.plist` 模板（含 `livermoerR` 白名单示例与上限配置）、`README.md`、`SKILL.md`、`AGENTS.md`、`scripts/v3/README.md`、`references/配置说明.md`，并新增离线测试 `scripts/v3/tests/test_offhours_author_backfill.py`。
- **验证**：`/opt/homebrew/bin/python3.11` 下通过 `finagent-monitor/scripts/v3/tests`（173 项）、`dashboard/tests`（54 项）、`tests`（8 项）；`python3`（PyYAML）通过 `scripts/tests`（55 项，含 2 项既有跳过；`python3.11` 无 PyYAML 时对应 4 项环境失败）；`bash -n`、`py_compile`、`plutil -lint` 通过；隔离 `HOME` 下 `deploy_skills.py` dry-run、`registry validate`（0 错误）、`lock check`（0 差异）、`profile resolve project/modeskills` 与 `tests/skill_harness`（66 项）全绿。GitHub Actions CI 与 mergeable 状态见 PR。
- **限制**：默认关闭，需宿主显式配置开关与白名单后生效；长文深取保持关闭；不修改宿主 `~/.finagent` 或 launchd。
- **交付**：`skills-unified/01-investment/finagent-monitor/{scripts/ops/{finagent-offhours-author-backfill.py,finagent-monitor-v3-ingest-only.sh},scripts/v3/tests/test_offhours_author_backfill.py,references/com.nexalpha.finagent-monitor-v3-ingest.plist,README.md,SKILL.md,AGENTS.md,scripts/v3/README.md,references/配置说明.md}`、`CHANGELOG.md`。

### feat(a-share-intraday-analysis): 交易生命周期闭环、冷静期派生、显式买入闸门与周审三指标（PR-2）

- **需求**：在 PR-1 哨兵行动卡片基础上落地本地唯一交易生命周期账本（`trade_lifecycle.jsonl`），覆盖开仓契约、3 交易日冷静期派生、下单前显式人工闸门、周五 3 指标审计（含 4 项 EGM 口径修正）、哨兵只读附带提示与隐私闸门收窄同步。
- **实现**：
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_trade_lifecycle.py`（新增，纯 stdlib，复用 `runtime_calendar.py` 原子写/日历缓存与 `runtime_private_holdings._normalize_thscode`）：
    - `0700/0600` + `fcntl.flock` + Git 仓库拒写，仅存 `entry_contract` / `cooldown_exit` 结构化事件与可选 `decision_id` / `thesis_id` 引用；
    - CLI 子命令：`plan-add` / `plan-close` / `plan-list` / `cooldown-add` / `cooldown-list` / `derive-cooldowns` / `pre-trade-check` / `audit-week`；
    - `derive-cooldowns` 严格仅在净仓位归零（`plan_clear`）或亏损卖出（`sell_price < T-1 cost`，`loss_sell`）时派生 +3 交易日冷静期，缺成本标 `cost_unknown`，主动降仓/部分止盈输出 `skipped_non_loss_partial`；
    - `pre-trade-check` 为显式人工闸门（`manual_explicit_check`，非自动拦截器），核查开仓契约与冷静期高价买回阻断/低价观察并附静态提示「全轨道默认禁做日内倒 T」；
    - `audit-week` 实现 4 项 EGM 口径修正：实收 `fee_total > 0` 与估算费用分层单列、按 `(date, code, side)` 拆单聚合配对并标 `direction_order_unknown=true`、卖后 3 交易日高价买回走交易日历并扣除同日已配对股数、`effective_from` 前历史成交标 `pre_contract_baseline` 不污染上线后占比。
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_intraday_sentinel.py`：
    - `claim_event()` 与 `render_position_action_card()` 可选只读附带 `lifecycle_overlay`（契约状态/破失效位、倒 T 静态约束、`cur > exit_price` 冷静期提示），缺文件或损坏优雅降级，不新增消耗配额的事件类型；卡片文案将 `防守位` 同步为 `持仓防守位`。
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_feishu_deliver.py`：
    - `PRIVATE_FIELDS` 与 `STATIC_FORBIDDEN_TOKENS` 补齐 `entry_zone`、`invalidation_price`、`max_weight_pct`、`exit_price`、`entry_contract`、`cooldown_exit`、`trade_lifecycle`、`lifecycle_overlay`、`contract_id`、`contract_status`、`cooldown_id`、`cooldown_exit_price`、`cooldown_until_trade_date`、`t_trading_ban`、`open_contract_ids`、`active_cooldown`；`CHINESE_PRIVATE_PHRASES` 将通用词 `防守位` 收窄为 `持仓防守位` 并补齐 `契约状态`、`开仓契约`、`已破契约失效位`、`冷静期提示`、`上次退出价`。
  - 盲审加固（`egm-zoom-out` + `egm-codebase-details` 双路只读盲审，清零全部 P0/P1）：
    - `observed_snapshots` 强制走 `portfolio-sync` 质量门（`provenance`/`date_confirmed`/`completeness`/`reconciliation`），并按 `(date, source_time, run_id)` 排序；
    - `_norm_code` 仅透传规范交易所 `SH/SZ/BJ`，忽略数字市场码（如 `17`/`33`/`151`）统一回退 6 位代码推断；
    - `derive-cooldowns` 与 `audit-week` 按 `account` 维度隔离（新增可选 `--account`），防止未同步账户误判清仓与跨账户假配对；
    - `plan_close` 与 `derive_cooldowns` 读-改-写全程收进同一 `flock` 临界区且遇 `corrupt_partial`/`unreadable` 写路径 fail-closed；
    - `audit-week` 修复回看期买入未消耗卖单、统一 `same_day_*` 与 `rebuy_*`/`unplanned_*` 的 `effective_from` 隔离口径并标注 `trade_unit` / `fee_model.unit`、校验锚点年份日历缓存并按 ISO 自然周聚合、`cancelled`/`closed` 缺 `close_date` 不再永久放行；
    - 哨兵叠加层补 `math.isfinite` & `>0` 脏价过滤、按脚本目录导入回退、`error_kind` 诊断与 `corrupt_partial` 卡片提示。
  - 文档与测试：新增 `tests/test_runtime_trade_lifecycle.py`，扩充 `tests/test_runtime_feishu_deliver.py` 与 `tests/test_runtime_intraday_sentinel.py`，更新 `README.md`（含收盘后 `refresh-ma-cache --trade-date <T+1>` 建议用法），同步 `control-plane/{registry.json,skills.lock.json}`。
- **验证**：已过 EGM 盲审（`egm-zoom-out` + `egm-codebase-details` 双路只读盲审，拔刺 10 条 P0/P1 及高价值 P2，清零全部 P0/P1）；`/opt/homebrew/bin/python3.11` 下通过 `a-share-intraday-analysis/tests` 全量单测（138 项）、`tests/skill_harness`（66 项，隔离 `HOME`）、`registry validate`（0 错误）、`lock check`（0 差异）与 `profile resolve project/modeskills` 全绿。
- **限制**：`pre-trade-check` 与哨兵附带行均为只读人工提示，不实现无数据源的 `>=1.5%` 净价差实时计算，不包装成实时执行拦截器；测试均使用合成数据与临时目录。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/{runtime_trade_lifecycle,runtime_intraday_sentinel,runtime_feishu_deliver}.py,tests/{test_runtime_trade_lifecycle,test_runtime_intraday_sentinel,test_runtime_feishu_deliver}.py,README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(quant-stock-selection): 新增纯 K 线右侧初筛策略 `right-side-bull-alignment-v1`（右侧多头并进）

- **需求**：在 `quant-stock-selection` 既有单股 `evaluate(payload)` 策略契约下新增不强绑市值/板块/基本面的纯前复权日线 K 线初筛策略，识别短中期均线多头顺排、斜率向上、重心抬高且近 5 日存在放量推升的右侧标的，同时避免因强卡 `MA60` 漏杀底部刚拐头样本，并支持经本地 DuckDB `v_daily_qfq` 串行只读全市场扫描。
- **实现**：
  - `skills-unified/01-investment/quant-stock-selection/scripts/_duckdb_lock.py`（新增）与 `scripts/build_sector_panel.py`：抽离同技能共享的纯 stdlib `fcntl.flock` 文件锁与 `hithink-finance` CLI 调用底座（默认 `~/.cache/hithink-finance-db.lock`、同线程安全重入、`<=3` 次瞬态锁退避重试、捕获 `TimeoutExpired`/`OSError`），由 `build_sector_panel.py` 与 `right_side_bull_alignment.py` 共同复用，消除锁表割裂与重复代码。
  - `skills-unified/01-investment/quant-stock-selection/references/right-side-bull-alignment-v1.md`（新增）：定义策略定位、6 项核心条件阈值与权重表（满分 100）、5 种状态枚举（`eligible` / `no_match` / `invalidated` / `insufficient_data` / `invalid_input`）、`ma5_bias_pct` / `strict_non_chasing`（`<= 8.0%` 默认打标不静默丢弃主池，CLI/批量层支持 `--max-ma5-bias` 后置过滤）与 `ret_20d_pct` 分档（`early_stage <= 35%` / `accelerating > 35%`）、`ma60_status` / `ma60_aligned_info` 参考字段、失效规则、未回测/后视/幸存者与 `--exclude-st` 时点前视偏差警告及 CLI 用法。
  - `skills-unified/01-investment/quant-stock-selection/scripts/right_side_bull_alignment.py`（新增）：纯 stdlib 实现单股 `evaluate(payload)`（零外部 I/O、严格前复权 `adjust="forward"`、校验 `data_cutoff >= as_of`、剔除未来 K 线防前视、至少 40 根有效日线、放量基准严格取 `i-20..i-1` 避免自包含偏差、不要求 `amount`、所有策略指标统一收敛在 `metrics`）；外层提供 `apply_ma5_bias_filter()` 与可选 `--as-of` 批量扫描（`report_type="BatchScanReport"`，SQL/CSV 不静默丢弃坏 OHLCV 行、停牌缺当日 bar 不误报缺成交额、`--exclude-st` 采用 NFKC + 除权/全角/退市正则防 `TCL*` 误杀并显式标注时点前视与缺失简称、`--codes` 完整回显缺失/前置过滤标的）。
  - `skills-unified/01-investment/quant-stock-selection/tests/test_right_side_bull_alignment.py`（新增）与 `scripts/validate_skill.py`：新增 22 项离线单测覆盖正例、`MA10` 走平边界、`MA60` 未拐头与各状态一致性、空头排列负例、无量阴涨、放量窗口防自包含、低点未抬高、三条独立 `invalidated` 路径、缺 bar、未来日期防前视、坏 `data_cutoff`/`amount`、`ma5_bias` 分档与后置过滤、共享文件锁/重试/超时与 DuckDB 批量扫描全边界；`SKILL.md` 仅在 Canonical references 列表追加 1 行链接；同步 `control-plane/registry.json` 中 `mode/quant-stock-selection` 的 `metadata_hash` 并刷新 `control-plane/skills.lock.json` 顶层 `registry_hash`。
- **验证**：已过 EGM 盲审（`egm-zoom-out` + `egm-codebase-details` 双路独立审查，拔刺 12 项 P0/P1/P2）；`/opt/homebrew/bin/python3.11` 下通过 `quant-stock-selection/tests`（29/29）、`right_side_bull_alignment.py` / `breakout_retest.py` / `ma20_pullback_continuation.py` / `build_sector_panel.py` 全部 `--self-test`、`validate_skill.py`、`tests/skill_harness`、`registry validate`、`lock check` 与 `profile resolve project/modeskills` 全绿；2026-12-25 真实前复权日线验证 6+2 锚定样本（命中 5 只：`002268.SZ`/`300017.SZ`/`688155.SH`/`301513.SZ`/`301662.SZ`；`603232.SH` 因 `ma10_slope_up=False` 拦截为 `no_match`；`688519.SH`/`301251.SZ` 均 `no_match`）及全市场 5,585 只初筛（`eligible=220`，其中 `early_stage=174`、`accelerating=46`、`strict_non_chasing=197`）。
- **限制**：本策略为研究启发式初筛，尚未做样本外正期望回测与滑点/成本校验，不生成买卖指令；本地 `v_daily_qfq` 不含历史退市股，且 `--exclude-st` 使用当前态简称，历史日期复盘存在幸存者与 Point-in-Time 前视偏差。
- **交付**：`skills-unified/01-investment/quant-stock-selection/{SKILL.md,references/right-side-bull-alignment-v1.md,scripts/{_duckdb_lock.py,build_sector_panel.py,right_side_bull_alignment.py,validate_skill.py},tests/test_right_side_bull_alignment.py}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(a-share-intraday-analysis): 盘中哨兵持仓行动卡片、减回撤防线、机会成本对照与 EGM 盲审加固（PR-1）

- **需求**：为 `a-share-intraday-analysis` 盘中零 LLM 哨兵升级持仓行动卡片与减回撤规则（`profit_protection` / `-8%` 预警与 `-10%` 紧急深亏 / `portfolio_negative_alpha` 组合失血提醒）、在私域持仓视图补齐可选机会成本对照（`--with-opportunity-cost`），将常规日配额扩至 `8`（保留 `2.5%` 活跃轨回撤敏感度），并全量修复盲审发现的参考价位倒挂/零宽区间、隐私门禁漏字段、`render_position_action_card` 未接通、刚建仓微盈误报盈利保本及已清仓标的冷却残留问题。
- **实现**：
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_intraday_sentinel.py`：
    - 持仓事件 `position_defense` 补齐行动卡片结构化字段（市值、`weight_basis="holdings_mv_only"` 权重与 `>50%` 超重预警、浮盈亏、当日盈亏、同批 `sh000300` 零额外 RTT 相对 Alpha、`vs_ma10_pct`/`vs_ma20_pct`、纯规则 `reference_only` 防守位/反抽减仓区/破位失效位），以及减回撤规则（`profit_protection`、`-8%` 常规预警与 `-10%` 紧急升级 `deep_loss_alert`）与组合级 `portfolio_negative_alpha`（`-2pp` 180m 冷却与单日最多一次 `-3pp` 升级）；全部事件按严重度+亏损额排序保护配额并硬锁 `delivery_channel="local_chat_only"` 与 `allow_feishu=False`。
    - 将 `DAILY_QUOTA_LIMIT` 扩至 `8`（保留 `DRAWDOWN_ALERT_THRESHOLD_PCT = 2.5`）；修复 `_compute_defense_levels()` 强制全局不变量 `invalidation_line < cur`、`invalidation_line <= defense_line <= cur` 与 `rebound_trim_zone` 严格高于 `cur`（无上锚返回 `None`，绝不输出 `[cur, cur]` 零宽区间或深亏倒挂价位）。
    - `claim_event()`（含 CLI `claim`）为 `position_defense` 与 `portfolio_negative_alpha` 事件自动附加 `rendered_card`（由 `render_position_action_card()` 渲染，空价位展示 `--`），非持仓类事件保持向后兼容不附加。
    - `profit_protection` 强制要求 `prior_profit_recorded is True`（仅采信当日/缓存内峰值 `position_peak_pnl_pct >= 2.5%` 或非当日加仓持仓昨收 `>= cost * 1.025`，并在条件中显式标注 `peak_pnl_scope: "intraday_cache_only"`），杜绝刚建仓微盈 `+0.3%` 回落误报。
    - 新增 `clear_position_state()` 与 `run_precheck()` 自动清理机制，清仓后即时清理 `pos:<code>` 冷却键、`upgrade_cooldowns`、当日峰值缓存与未消费 `pending` 防守事件，防止同日重新建仓被旧冷却静默吞掉。
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_feishu_deliver.py`：
    - `PRIVATE_FIELDS` 补齐 `position_market_value`、`weight_pct`、`unrealized_pnl`、`unrealized_pnl_pct`、`day_pnl`、`portfolio_day_pct`、`portfolio_day_pnl`、`total_holdings_mv`、`defense_levels`、`top_draggers`；`CHINESE_PRIVATE_PHRASES` 补齐 `浮盈亏`、`持仓行动卡片`、`组合负 Alpha`、`组合当日加权`、`防守位`、`反抽减仓区`、`破位失效位`，确保哨兵载荷与渲染卡片均被飞书隐私门禁拦截且零公开盘面误杀。
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_private_holdings.py`：
    - 新增 `extract_hs300_pct()`、`compute_portfolio_day_performance()`、`build_opportunity_cost_summary()` 及 `--with-opportunity-cost` 选项（单批顺带 `sh000300` 零额外 RTT，过滤 `:18975` 一字封死板块并在异常/超时/HTTP 错误/`stale`/`warming` 下优雅降级为 `boards_status="unavailable"`）；`override --action clear` 联动调用 `clear_position_state()` 即时清理哨兵状态。
  - 测试、文档与控制面：扩充 `tests/test_runtime_intraday_sentinel.py`、`tests/test_runtime_feishu_deliver.py`、`tests/test_runtime_private_holdings.py`，同步 `README.md` 与 `control-plane/{registry.json,skills.lock.json}`。
- **验证**：已过 EGM 盲审（首轮拔刺 6 项 + `egm-zoom-out` / `egm-codebase-details` 双路复核拔刺 9 条，合计清零全部 P0/P1）；`/opt/homebrew/bin/python3.11` 下通过 `a-share-intraday-analysis/tests` 全量单测（129 项）、`tests/skill_harness`（66 项，含干净临时 `HOME` 下注册规划检查）、`registry validate`（0 错误）、`lock check`（0 差异）与 `profile resolve project/modeskills` 全绿。
- **限制**：本次仅覆盖 PR-1（哨兵行动卡片与减回撤加固），不引入 `trade_lifecycle.jsonl` / `pre-trade-check` / `audit-week`（归 PR-2）；未修改本机运行态或宿主技能目录；测试全部使用合成数据与临时目录。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/{runtime_intraday_sentinel,runtime_feishu_deliver,runtime_private_holdings}.py,tests/{test_runtime_intraday_sentinel,test_runtime_feishu_deliver,test_runtime_private_holdings}.py,README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### fix(a-share-intraday-analysis): 对齐盘中哨兵 `:18975` 新鲜度阈值至 `360s` 并动态格式化滞后原因

- **需求**：`sector-heatmap (:18975)` 按 5 分钟（`300s`）周期采集一轮（实测单轮采集耗时约 `17s`），而 `runtime_intraday_sentinel.py` 原硬编码 `HEATMAP_MAX_STALE_AGE_SEC = 180.0`，导致哨兵在刷新前 `3–5.2` 分钟窗口内连续误判 `sampled_at_lag_gt_180s` 并降级请求 `hithink-finance`。
- **实现**：
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_intraday_sentinel.py`：将 `HEATMAP_MAX_STALE_AGE_SEC` 从 `180.0` 对齐至 `360.0`（覆盖 5 分钟采集周期与约 1 分钟采集耗时/抖动余量）；将对应降级原因字符串从写死的 `sampled_at_lag_gt_180s(...)` 改为动态格式化 `sampled_at_lag_gt_{int(HEATMAP_MAX_STALE_AGE_SEC)}s(...)`。
  - `skills-unified/01-investment/a-share-intraday-analysis/tests/test_runtime_intraday_sentinel.py`：同步更新陈旧样例并新增 `test_heatmap_stale_age_threshold_360s_boundary`，覆盖 `age_sec = 290s` / `360s` 不降级与 `age_sec = 370s` 触发 `sampled_at_lag_gt_360s(370.0)` 降级边界。
  - `control-plane/{registry.json,skills.lock.json}`：同步 `mode/a-share-intraday-analysis` 受影响哈希以满足 `test_intraday_analysis_registration.py` 与 `lock check` 约束。
- **验证**：`/opt/homebrew/bin/python3.11` 下通过 `a-share-intraday-analysis/tests` 全量单测（115 项）、`tests/skill_harness`、`registry validate`、`lock check` 与 `profile resolve project/modeskills` 全绿。
- **限制**：本次仅调整 `:18975` 新鲜度阈值与动态原因文案；不改动 `stats.triggered`（按预检触发轮次）与 `daily_quota_used`（按已投递常规事件条数）既有统计口径，亦未触碰本机运行状态或宿主技能软链。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/runtime_intraday_sentinel.py,tests/test_runtime_intraday_sentinel.py}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(douyin-parser): 接入 Gemini Developer API 语音转写作为默认优先后端

- **需求**：解决阿里云百炼 DashScope 返回 `code=Arrearage` 欠费导致的抖音视频转写 `partial_success` 问题，在零新增重型 SDK 依赖前提下接入 Google Gemini API，并保留 `auto` / `gemini` / `dashscope` 可配置路由与 DashScope 回退。
- **实现**：
  - `skills-unified/02-content-extraction/douyin-parser/video_parser/gemini_asr.py`（新增）：复用 `requests` + stdlib 接入 Gemini Developer API `v1beta`（局部 IPv4 优先建连适配器 + IPv6 回退、5s 建连超时，避免 Google IPv6 黑洞导致 2m+ 超时；鉴权仅走 `x-goog-api-key` 请求头，杜绝 Key 进 URL/日志/异常）；支持按 环境变量 > skill `.env` > `~/.config/agents/env`（只读单键不污染 `os.environ`）解析 `GEMINI_API_KEY`；移动端 UA 流式下载、`ffmpeg -nostdin -vn -ar 16000 -ac 1 -b:a 48k` 音频提取（无 `ffmpeg` 时仅透传纯音频否则明确报错）；`<=12MB` 走 `inline_data`，更大音频走 Files API Resumable Upload 并在 `finally` 无条件删除远端文件；过滤 `thought: true` 思考片段；转写 Prompt 要求简体中文、结合上下文纠正常见同音错别字与技术术语、避免繁简混排且严禁脑补；实测 `gemini-2.5-flash*` 返回 404 且 `gemini-3.5-flash-lite` 中文同音错别字较多后，默认采用 `gemini-flash-latest` -> `gemini-3.5-flash-lite` -> `gemini-flash-lite-latest` 降级链（可用 `GEMINI_ASR_MODEL` 或 `--model` 覆盖）。
  - `skills-unified/02-content-extraction/douyin-parser/video_parser/{core,douyin_processor,skill_runner,cli}.py`：新增 `DOUYIN_ASR_PROVIDER` 与 `--provider`（`auto`/`gemini`/`dashscope`），`auto` 默认优先 Gemini、失败可回退 DashScope，支持按 `--model` 前缀推断后端；输出保持既有 JSON 契约并新增 `asr_provider` 字段；DashScope 遇 `Arrearage`/`overdue`/`AccessDenied` 立即快速失败，不再重复重试或空跑模型列表；`load_env_file` / `_load_local_dotenv` 复用 `parse_env_assignment` 兼容 `export` 与引号。
  - `skills-unified/02-content-extraction/douyin-parser/{tests/test_gemini_asr.py,tests/test_douyin_http.py,.env.example,SKILL.md,README.md,skill.json}`：新增 Gemini 与路由/回退/欠费快速失败离线单测并隔离既有 `test_douyin_http.py` 的宿主机 `GEMINI_API_KEY` 读取；补齐 `.env.example` 与使用文档。
- **验证**：已过 EGM 盲审（首轮拔刺 10 条 + R2 增量 `egm-zoom-out` / `egm-codebase-details` 双路拔刺 8 条）；仓内与本机 `~/.agents/skills/douyin-parser/.venv` 离线单测均 32/32 全绿；真实抖音链接 `https://v.douyin.com/N1JOAiHaFKY/` 经 `uv run --env-file .env douyin-skill --mode auto` 端到端通过（总耗时从 2m19s 降至 **16.52s**，分段 `parse=0.53s` / `download=2.11s` / `ffmpeg=0.34s` / `gemini=19.22s`，`status=success`、`transcribe_status=success`、`asr_provider=gemini`、`model=gemini-flash-latest`、`text_len=688`，零密钥泄露；5/6 原错词精确修正，单处「闭源」采样为「开源」已如实记录）。
- **限制**：`ffmpeg` 为从视频流提取音频的前置依赖；`transcribe_douyin_live` 直播实时转写仍沿用 DashScope。
- **交付**：`skills-unified/02-content-extraction/douyin-parser/{video_parser/{gemini_asr,core,douyin_processor,skill_runner,cli}.py,tests/{test_gemini_asr,test_douyin_http}.py,.env.example,SKILL.md,README.md,skill.json}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(a-share-intraday-analysis): 盘中零 LLM 事件哨兵、三段式防竞态队列与当日持仓 `override` CLI

- **需求**：在 `a-share-intraday-analysis` 运行底座内落地零 LLM 盘中事件哨兵（持仓防线击穿、盘中切灯突变、FinAgent 突发催化与离线自检）以及当日临时持仓覆盖 CLI，解决 T-1 持仓滞后、除权日误报破成本、早盘 U 型换手误升格、队列双消费/提前锁冷却、WAL 未 checkpoint 不可见与隐私外泄风险。
- **实现**：
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_private_holdings.py`：
    - 新增原子子命令 `override --action clear|add|update|list [--code] [--qty] [--cost] [--trade-date] [--overrides-path]`，写入 `~/.local/share/modebot-intraday/intraday_position_overrides.json`（`0700/0600` + `fcntl.flock` + `os.replace`），绑定 `trade_date` 次日自动失效、绝不修改 `portfolio.sqlite`；读取持仓视图（`intraday`/`prepost` 及哨兵复用）自动合并当日有效 override 并标 `override_applied: true`；`add` 尝试单票补刷 `ma_cache`（失败记 `gaps` 不崩溃）。
    - 扩展腾讯实时行情解析提取真实涨停价 `f[47]`、跌停价 `f[48]`（北交所 `-1` 等 `<=0` 严格回退 `None`）与流通市值 `f[44]`，停牌/未开盘 `cur<=0` 严格置 `None`；新增 `detect_ex_dividend_gap` 除权跳空检测（`XD`/`XR`/`DR` 前缀与 `prev` 相对昨收跳空），检出时标 `cost_unadjusted_ex_dividend: true` 并强制抑制破成本误报。
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_intraday_sentinel.py`（新增）：
    - `refresh-ma-cache`：经 `runtime_duckdb_lock.py` 只读查 `v_daily_qfq` 严格过滤 `bar_date < trade_date` 并校验 `prev_trade_date` 新鲜度，结合腾讯流通市值计算送转不变的 `avg_turn_5d` 完成静态定轨（`>=5%` 活跃轨 / `<5%` 趋势轨）与 `MA10` 落盘；
    - 三段式防竞态队列 `precheck` → `claim` → `ack` + `heartbeat`：零网络交易日历/时段门禁（非交易日/盘前/午休/盘后 0 网络请求直接 `exit 1`），外部 I/O 独立短超时 `<=3s`、总预算 `<=10s`；15m TTL 清理、10m 租约 + `lease_token` 防双消费与迟到 ack 误杀、最多重试 1 次、仅 `ack --status delivered` 写 120m 冷却与日配额 4；所有事件物理硬锁 `delivery_channel="local_chat_only"` & `allow_feishu=False`，`sentinel_stats_YYYY-MM-DD.json` 与 `heartbeat` 严格纯整型零隐私；
    - 三类事件精确口径：事件 1（板块分级 ±4%/±6%/±8%、腾讯真涨跌停价、双轨防线仅实际累计换手实破 `>=8%` 升格且保留 MA10 检查、同票合并只扣 1 次配额、`ma_cache_missing` fail-loud 急救）；事件 2（优先 `:18975` 且绝不因 `membership_partial=true` 降级，仅在失败/缺字段/覆盖`<95%`/陈旧/滞后`>180s` 降级复用 `hithink` 分页宽度并检 `valid>=4000`，仅允许 `yellow->red` 连续 2 轮或 P90 单轮急救快通、`red->yellow_intraday_repair` 连续 2 轮，严禁盘中产出正式绿灯）；事件 3（标准只读 URI `mode=ro` 无 `immutable=1` 实时读 WAL、naive UTC 对齐、先 `LIMIT 200` 再 LEFT JOIN `fact_signals`/`normalized_posts`、60m/6h 双时间窗、通用行业词硬剔除、主题 30m `>=2` 独立作者或硬催化动词、联动 `source_ledger.jsonl` 红旗、`finagent_offline` 45m 离线自检单日上限 1 次）；4 档避让窗抑制常规事件且不吞 FinAgent 游标，仅 `limit_down`/`P90`/`ma_cache_missing` 豁免。
  - 离线测试、文档与控制面：新增 `tests/test_runtime_intraday_sentinel.py` 并扩展 `tests/test_runtime_private_holdings.py`（完整覆盖 7 条反常识验收硬红灯与全部 EGM 盲审回归）；更新 `SKILL.md`、`README.md` 与 `control-plane/{registry.json,skills.lock.json}`。
- **验证**：已过 EGM 盲审（`egm-zoom-out` + `egm-codebase-details` 双路独立审查，拔刺 16 条 P0/P1/P2）；`/opt/homebrew/bin/python3.11` 下通过 `a-share-intraday-analysis` 114 项离线单测、`tests/skill_harness` 全套测试及 `registry validate` / `lock check` / `profile resolve project/modeskills` 全绿。
- **限制**：测试全部使用合成证券代码与临时目录/临时 SQLite，未触碰本机 `~/.local/share/modebot-intraday/`、`~/.finagent/` 或真实私域持仓；未改动 Orca 自动化或 LaunchAgents。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/{runtime_private_holdings,runtime_intraday_sentinel}.py,tests/{test_runtime_private_holdings,test_runtime_intraday_sentinel}.py,SKILL.md,README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### fix(finagent-monitor): 根修快班分析器 `KeyError: 'accepted_research'`、打分三处缺陷与盘中自适应频控

- **需求**：解决 `finagent-invest-analyze-fast.sh` 与大班 `flock` 撞班时的 `KeyError: 'accepted_research'` 崩溃、修复 `scoring.py` 中 A 股核心主线漏杀/正则死代码/加权溢出 `80+` 通胀三处缺陷，并落地 launchd `WorkingDirectory` 路径无关性与交易时段自适应频控门禁。
- **实现**：
  - `skills-unified/01-investment/finagent-monitor/scripts/fact_signal_invest_analyzer.py` & `scripts/finagent-invest-analyze.sh`：`flock` 持锁冲突（`exit 2`）返回完整零值统计字段的稳定 busy JSON 契约；包装脚本显式识别 `status="busy"` 记录 `ANALYZE_BUSY` 并跳过 `verify` 干净退出 `0`，对非 busy 契约缺键记录 `missing_keys` 报错退出 `1`（避免裸 `.format(**d)` 抛未捕获 `KeyError`）。
  - `skills-unified/01-investment/finagent-monitor/scripts/v3/finagent_monitor_v3/analysis/scoring.py`：扩充 `INVEST_CATEGORIES["sectors"]` 及对应 `SECTOR_KEYWORDS`/`THEME_KEYWORDS` 覆盖机器人/人形机器人/灵巧手/具身/减速器/丝杠/国产算力/算力/光模块/CPO/PCB/铜缆/液冷/半导体/存储/光刻/工业母机/商业航天/固态电池/核聚变，并在 `<40` 字过滤中放行明确 A 股公司简称避免短研判误杀；将含 `|` 与正则元字符的噪声规则改为预编译 `re.compile(..., re.I)` + `.search()`（带词边界防 `grant`/`warrant`/`guarantee` 与正常 `"This is ..."` 误伤）；将 `base_score` 权重严格归一化为 `1.00`（`OBJECTIVE_SCORE_WEIGHTS` / `LEGACY_SCORE_WEIGHTS`），消除高热度水贴 `80+`/`100` 通胀并保留下游 `60/70/75/90` 阈值语义。
  - `skills-unified/01-investment/finagent-monitor/scripts/ops/finagent-monitor-v3-ingest-only.sh`、`scripts/finagent-runtime-paths.sh` 与 `references/com.nexalpha.finagent-*.plist`：确保入口路径解析与 `WorkingDirectory` 完全解耦；在纯采集入口新增显式 `Asia/Shanghai` 交易时段自适应频控（工作日 `09:00-15:30` 每轮放行且严禁开启 `author_sync`/`longform`；非交易时段通过标准只读 URI `file:<db>?mode=ro` 查询 `ingestion_runs` 最近 `status='success'` 的 `ended_at`，`<25m` 打印 `INGEST_SKIP` 退出 `0`，异常/缺库打告警并保守放行；支持 `FINAGENT_INGEST_FORCE=1` 与测试注入 `FINAGENT_DB_PATH`/`FINAGENT_NOW_EPOCH`）；同步更新 4 份仓内 plist 模板 `WorkingDirectory=@DATA_DIR@`，并将 `v3-ingest.plist` 调整为 `StartInterval=900` + `RunAtLoad=true`。
  - 离线测试与控制面：扩充 `scripts/tests/test_analyze_verify_wrapper.py`、`scripts/tests/test_research_ingest.py`、`scripts/v3/tests/test_scoring.py`，修复 `scripts/v3/tests/test_prefilter_gate.py` 过期硬编码日期，新增 `scripts/v3/tests/test_ingest_only_gate.py`（覆盖 WAL 未 checkpoint 可见性与任意 cwd 运行）；刷新 `control-plane/skills.lock.json` 中 `finagent-monitor` 哈希。
- **验证**：`/opt/homebrew/bin/python3.11` 下通过 `scripts/v3/tests`（162/162）、`dashboard/tests`（54/54）、`tests`（8/8）、`scripts/tests` stdlib 子集（20 项，含 2 项既有跳过），含 PyYAML 的 `python3` 通过 `scripts/tests` 全量（55 项，含 2 项既有跳过）；4 份 plist 通过 `plutil -lint`；`skill_harness` `registry validate` / `lock check` / `profile resolve project/modeskills` 与 `tests/skill_harness` 全绿。
- **限制**：仓内无 `watch-services.py` 文件（仅存在于本机 `~/.finagent/bin/`，未触碰）；本变更未修改本机 `~/.finagent` 或 `~/Library/LaunchAgents`；测试全量使用合成样例与临时 SQLite DB。
- **交付**：`skills-unified/01-investment/finagent-monitor/{scripts/{fact_signal_invest_analyzer.py,finagent-invest-analyze.sh,finagent-runtime-paths.sh,ops/finagent-monitor-v3-ingest-only.sh,v3/finagent_monitor_v3/analysis/scoring.py,tests/{test_analyze_verify_wrapper.py,test_research_ingest.py},v3/tests/{test_scoring.py,test_prefilter_gate.py,test_ingest_only_gate.py}},references/com.nexalpha.finagent-*.plist}`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### feat(a-share-intraday-analysis): Stage B-1 `MarketRegimeContract` 核心引擎、盘中/盘后口径硬隔离与持仓盘前盘后对齐

- **需求**：基于 Stage B-0 实测历史分位标定基线，落地 `close_only` 的 `MarketRegimeContract` 核心引擎与 8 指数离线历史缓存（同步打通 `runtime_research_ledger.py evaluate-theses --index-cache-dir`），并在盘中公共盘面采集与本地私域持仓视图中实现严格的盘中/盘后防前瞻隔离与精准前置风险预警。
- **实现**：
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_regime_context.py`（新增）：实现 `close_only` 市场状态契约生成器与原子落盘（`regime_context_YYYY-MM-DD.json`，`0700/0600` 权限，落盘前必过 `scan_privacy` fail-closed 拒写，附 `survivorship_note` 与 `is_stale_for_trade_date`）：
    - 串行增量维护 8 指数离线缓存（`883417.TI`/`883418.TI`/`000300.SH`/`000015.SH`/`000852.SH`/`399006.SZ`/`000688.SH`/`899050.BJ`）至 `<runtime_dir>/index_history_cache/<CODE>.json`，100% 兼容 `runtime_research_ledger.py::_load_index_history_bars`；
    - 经 `runtime_duckdb_lock.py` 串行只读查询 `v_daily_qfq` 盘后宽度与量能（无量纲 `le_minus_5_ratio` 替代固定 `>=1000` 家，去趋势 `turnover_ratio_ma20_prev` 与 `sc_bj_delta_pct_prev`，滞后或有效样本 `<4000` 时禁止跨日混拼标签）；
    - 收敛风格状态机：2 正交主轴（`300-1000` 大小盘、`双创等权-上证红利` 成长防御附 5–7 月除息季说明）+ 独立微盘踩踏风险标记（`883417-883418`），非核心 `899050.BJ` 缺失不瘫痪核心轴；采用无状态 `EMA_3d` + 严格 `<= t-1` 500d 滚动 `P25/P75`（`<250d` 自动回退静态标定基线并标 `recalibration_due: "2027-03-31"`）叠加零滞后直通（`raw_20d` 越 `P10/P90` 或同向双周期共振 `raw_20d` 越 `P25/P75` 且 `raw_5d` 越 `P10/P90`，显式输出 `trigger_reason`，严禁 `P50` 退场），配 `5d` 战术预警与确定性 `personal_style_fit`；
    - 正交只读 `market_tags`（`extreme_panic_tag`、`weak_repair_tag`、`microcap_stampede_risk`、`sc_bj_flow_tag`）及零跨口径 320 行业轮动/象限汇总（锚定 `snapshot_id`、显式绕开 60 日空返的 `observations`、严格 `as_of` 与未来点截断，可选 `--sector-panel-json` 独立输出 `ma20_scope: "ths_industry_l2_90"`）。
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_public_market.py` & `runtime_state_chain.py`：盘中模式（`--mode breadth`）仅只读加载 `date <= prev_trade_date` 且严格 `< trade_date` 的 `regime_context_*.json` 缓存（严禁盘中调 DuckDB、`index history` 或读当日收盘缓存），输出 `regime_context_summary`（`volume_baseline_session: "close_only_not_applied_intraday"`、零额外网络实时宽基价差、防截断样本误报的实时 `extreme_panic_tag` 与 T-1 风格标签），无缓存优雅降级 `missing_cache` + `gaps`；`--mode close` 遇落后缓存标 `loaded_stale`；`runtime_state_chain.py` 白名单同步保留清洗后的 `market_tags` 与 `regime_context_summary`。
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_private_holdings.py`：新增 `--mode {intraday,prepost}`（默认 `intraday` 完全向后兼容且零象限/风格刷屏）；仅 `prepost` 模式叠加新鲜 `regime_context` 与 `sector-heatmap` `stock-boards` + `/api/rotation/quadrant`，对双创/北证高弹或高换手活跃轨持仓精准输出 `style_headwind_alert`（不误报主板大盘防守票）及主二级 `881*.TI` 行业 `strong_improving -> strong_weakening` 单次钝化预警（同步记录 `884*.TI`，遇 `warming`/`partial`/`membership_stale`/`stale`/4xx-5xx/`null` 均标 `unverified`），全程维持 `previous_known`、`cash_unavailable: true` 且仅发纯证券代码。
  - 离线测试、文档与控制面：新增 `tests/test_runtime_regime_context.py` 并扩展 `test_runtime_public_market.py` 与 `test_runtime_private_holdings.py` 覆盖 5 条反常识验收硬红灯及 EGM 盲审回归；更新 `SKILL.md`、`README.md` 与 `control-plane/{registry.json,skills.lock.json}`。
- **验证**：经 `egm-zoom-out` + `egm-codebase-details` 双路盲审完成 10 组 P0/P1/P2 拔刺；真实本机 `2026-12-25` 实盘回放 0 gaps 通过（`mid_small_cap` / `dividend_defense` / `microcap_stampede_risk` / `extreme_panic_tag=true` / `headwind` 全部命中且与 Stage B-0 小数点后 4 位一致）；`/opt/homebrew/bin/python3.11` 下 `a-share-intraday-analysis` 97 项单测、`quant-stock-selection` 7 项单测与 `skill_harness` 全量检查全绿。
- **限制**：本机 DuckDB `v_daily_qfq` 不含历史退市股；线上 4+4 自动化配置未提前改动（留待 Stage B-2）；测试全量使用脱敏/合成数据，未触碰任何真实私域持仓。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/{runtime_regime_context,runtime_public_market,runtime_private_holdings,runtime_state_chain}.py,tests/{test_runtime_regime_context,test_runtime_public_market,test_runtime_private_holdings}.py,SKILL.md,README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(handoff-compact): 新增压缩前记忆检查点门禁、摘要显式标记与截断不压缩防护 ([#220](https://github.com/modeyang/modeSkills/issues/220))

- **需求**：借鉴 Hermes agent 长对话机制（`memory_manager.py` 的 `on_pre_compress` 检查点协议、`compression_marker.py` 的非散文标记防模仿、`context_compressor.py` 的截断/拒绝防护），补齐 `handoff-compact` 在压缩前未校验交接文件是否真实落盘/完整、交接内容缺少显式「非原始记录」标记以及截断/空段时仍触发压缩的缺口，同时保持 `handoff-<YYYYMMDD>.md`、固定五段与 `HANDOFF_READY <path>` 对外契约不变。
- **实现**：
  - `skills-unified/03-agent-framework/handoff-compact/references/handoff-compact.ts`：导出纯函数 `validateHandoffContent`、`validateHandoffFile`、`extractHandoffReadyPath` 与常量 `REQUIRED_SECTIONS`、`SUMMARY_MARKER_COMMENT`（`<!-- handoff-compact: summary (not original transcript) -->`）、`SUMMARY_MARKER_CALLOUT`（`> [交接摘要 · 非原始记录]`）；升级 `/handoff-compact` 提示词要求顶部带显式非原始记录标记、事实附来源且未写完/缺标记/截断禁止回复 `HANDOFF_READY`；新增 `message_end` 监听提取 `HANDOFF_READY <path>` 与 `stopReason=length` 截断信号；在 `agent_settled` 触发 `ctx.compact` 前强制校验本轮已收到 `HANDOFF_READY <path>` 回执（无回执直接取消压缩、绝不回退校验当日已有文件），并对回执路径执行检查点校验（存在、为普通文件、非空、含显式非原始记录标记、五段标题齐全且每段有实际内容，允许「无」，拒绝纯 `- ...` 占位符、代码块内假标题、未闭合代码围栏及截断残留标记），任一不通过则**取消压缩**并通过 `ctx.ui.notify(..., "warning")` 指明缺项；保留 `event.aborted` 静默跳过。
  - `skills-unified/03-agent-framework/handoff-compact/SKILL.md`：升级版本 `1.0.0` → `1.1.0`，完善通用 4 步流程中的「未落盘/无回执不压缩」硬门禁、显式非原始记录标记强制校验与事实来源规范、截断禁止输出回执与压缩规则、Hermes 借鉴设计说明、Node 单测命令与本机 Pi 扩展同步方式；同步更新 `skills-unified/README.md` 与 `control-plane/{registry.json,skills.lock.json}`。
  - `skills-unified/03-agent-framework/handoff-compact/tests/handoff-compact.test.mjs`（新增）：零第三方依赖 Node 内置测试套件（20 项），覆盖不存在文件、目录路径、空文件、缺段、空段/占位符、仅标记缺段、无显式摘要标记文件拒绝、未闭合代码围栏/截断标记、代码块内假标题、合法闭合代码块、带显式摘要标记五段通过、缺失回执/`stopReason=length` 拦截、当日已有有效文件但本轮无 `HANDOFF_READY` 回执不回退不压缩及 `event.aborted` 静默跳过。
- **验证**：Node v24.15.0 下 `node --test skills-unified/03-agent-framework/handoff-compact/tests/handoff-compact.test.mjs` 20/20 全绿；`/opt/homebrew/bin/python3.11` 下 `scripts/skill_harness.py registry validate`（`ok: true`, `error_count: 0`）、`lock update --write` 后 `lock check`（`ok: true`, `diff_count: 0`）、`profile resolve project/modeskills`（`ok: true`）。
- **限制**：本 PR 仅改动仓库内 `references/handoff-compact.ts` 权威副本，未直接修改本机 `~/.pi/agent/extensions/handoff-compact.ts` 或主仓工作区 `~/opensrc/modeSkills`；待 PR 合并到 `main` 后，主仓拉取即可同步 `~/.agents/skills/handoff-compact` 软链，Pi 用户按 `SKILL.md` 复制 `references/handoff-compact.ts` 到 `~/.pi/agent/extensions/handoff-compact.ts` 并执行 `/reload-runtime` 生效。
- **交付**：`skills-unified/03-agent-framework/handoff-compact/{SKILL.md,references/handoff-compact.ts,tests/handoff-compact.test.mjs}`、`skills-unified/README.md`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`（关联 Issue [#220](https://github.com/modeyang/modeSkills/issues/220)）。

### feat(a-share-intraday-analysis,quant-stock-selection): Stage A 盘中底座止血、三池同口径修复与外源研究 4 短板确定性闭环

- **需求**：解决多技能并发访问本地 DuckDB 冲突、三池 ST/新股跨口径失配与上午假红灯、绿灯主线宽度缺失、`scan_privacy` 假阳性、`weekly-audit` 15:00 收盘冲抵 09:26 缺档假满额，并补齐外源投资研究的结构化卡/T2 EGM 盲审硬闸门、作者信誉积分卡、零未来函数双桶观点账本与 `v_daily_hfq` 后复权评估闭环。
- **实现**：
  - `a-share-intraday-analysis/scripts/runtime_duckdb_lock.py`（新增）与 `quant-stock-selection/scripts/build_sector_panel.py`：新增纯 stdlib `fcntl.flock` 跨进程+同线程安全重入文件锁（默认 `~/.cache/hithink-finance-db.lock`，≤3 次短退避重试），精准仅串行化本地 DuckDB `db`/`data` 子命令（纯远端 `special`/`index`/`market` 零阻塞）；`build_sector_panel.py` 显式输出 `ma20_scope: "ths_industry_l2_90"` 并改为原子写缓存与显式命令超时。
  - `a-share-intraday-analysis/scripts/runtime_public_market.py` 与 `runtime_state_chain.py`：对齐 SOUL.md 三灯红灯（取消单条件 `break_rate > 0.35` 红灯，统一为 `red_breadth_hit` 或非 provisional 槽位 `promotion_2plus_rate < 0.20 and break_rate > 0.35`，`10:30`/`11:30` 标 `promotion_2plus_provisional: true`）；实现三池统一 `ex_st_new` ST/退市/新股过滤（含上交所 `退市XXX`、除权 ST、`N/C+中文` 且零误杀 `TCL科技`/`XD*`/`-U`/`-W`）、T-1 涨停池缓存与 `--date-ms` 回补、零分母返回 `null + empty_prev_pool`、零额外请求 `yesterday_limit_up_median_pct`；改从 `sector-heatmap` `view=matrix&limit=400` 并发分离超时提取 `mainline_breadth_ratio`（`membership_partial=true` 或覆盖率 `<80%` 或盘前 `prev_session_expected` 标 `unverified`），降级采样上限提至 400 行业；统一 3 日绿灯为「连续 2 日中位数 `>+0.5%` + 放量 + 主线连续 3 日单日上涨宽度均 `>60%`」（严格收盘/尾盘样本，缺失或 `unverified` 返回 `unverified`）；修复北交所 `920xxx` 代码映射。
  - `a-share-intraday-analysis/scripts/runtime_feishu_deliver.py`：移除裸英文词 `\b(raw|cost|profit|cash|broker)\b` 假阳性，升级为结构化 JSON key + 15 条高置信中文私域短语 + 大小写不敏感动态账号/持仓上下文窗口指纹（支持 `slot="close"` 与 `"9:26"`）。
  - `a-share-intraday-analysis/scripts/runtime_flywheel.py`：`weekly-audit` 改按显式盘中 4 档（`09:26`/`10:30`/`11:30`/`14:40`）核验、收盘 `15:00` 单独统计不冲抵缺档，并输出 `decisions` / `external_theses` 独立双账本（严禁混凑 `N>=10`）；`monthly-backtest` 支持自动接本地 DuckDB `v_daily_hfq` 回算收益（保留 `--returns` 兼容、区分深市主板个股与指数缓存缺失、同日同标的去重防虚增样本）。
  - `a-share-intraday-analysis/scripts/runtime_research_ledger.py`（新增）：实现 `write-card`（YAML frontmatter + T2 未过 EGM 盲审物理拒写 `03_memory/signals/` 返回退出码 `2` + 拒绝升格 `falsified`/`noise`）、`record-source` / `author-scorecard`（枚举校验 + `N<10` 不报虚假胜率）、`record-thesis`（双桶隔离 + 盘后/休市强制 `next_open` 零未来函数 + 禁静态 `qfq` + `thesis_id` 去重）、`evaluate-theses`（单次 `v_daily_hfq` 带日期上界查询、停牌顺延、`T+0_intraday`、`excess_vs_all_a_median`、离线指数缓存诚实标注与幸存者偏差声明）；物理隔离私域持仓，零 `finagent` 调用。
  - 文档与控制面：同步更新两技能 `SKILL.md` / `README.md`（明确命名隔离 `market_light` / `market_tags` vs `sector_stage`）及 `control-plane/{registry.json,skills.lock.json}`。
- **验证**：经 `egm-zoom-out` + `egm-codebase-details` 双路盲审并完成全部 11 组 P0/P1 拔刺；`/opt/homebrew/bin/python3.11` 下通过 `a-share-intraday-analysis` 90 项单测（含 5 条反常识验收硬红灯与盲审回归）、`quant-stock-selection` 7 项单测与自检、`hithink-finance symbol list` 全量 5,589 只 A 股 ST 正则零误杀复核与 `2026-12-25` 跌停池全部 24 只 ST 股检出复核，以及 `skill_harness` `registry validate` / `lock check` / `profile resolve` / `tests/skill_harness` 全绿。
- **限制**：本机 DuckDB `dim_symbol.name` 当前 5,593 行全为 `NULL`，全市场简称校验改用 `hithink-finance symbol list --exchange SH,SZ,BJ`（5,589 条非空）实测；离线测试全量使用合成/脱敏数据，未触碰真实私域持仓或升级本机 `hithink-finance`（保持 `0.1.13`）。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/{runtime_duckdb_lock,runtime_public_market,runtime_state_chain,runtime_feishu_deliver,runtime_flywheel,runtime_research_ledger}.py,tests/{test_runtime_public_market,test_runtime_state_chain,test_runtime_feishu_deliver,test_runtime_flywheel,test_runtime_research_ledger}.py,SKILL.md,README.md}`、`skills-unified/01-investment/quant-stock-selection/{scripts/build_sector_panel.py,tests/test_build_sector_panel.py,SKILL.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### fix(quant-stock-selection): 修复本地 DuckDB `v_daily_qfq` 停更阻塞、补充 `data sync` 报错指引并兼容最新已完成交易日复盘 ([#215](https://github.com/modeyang/modeSkills/issues/215))

- **需求**：自 `2026-11-13` 起本机 DuckDB `v_daily_qfq` 停更逾 6 周，导致 `build_sector_panel.py --as-of 2026-12-25` 因 `local qfq bars end at 2026-11-13; expected 2026-12-25 before scanning` 硬失败；此外 `hithink-finance` v0.1.13 同步入口为 `data sync`（非 `db sync`），原报错缺少可执行同步恢复指引，且 `--as-of` 入口仅允许当天自然日、无法在周末/节假日或下一交易日收盘前针对最新已完成交易日组装面板。
- **实现**：
  - **本机同步链路修复与补齐**：定位到 `~/Library/LaunchAgents/com.mode.market-sync.plist` 与 `com.mode.market-sync-retry.plist` 仍指向已迁移移除的旧路径 `~/opensrc/wealth-workbench-main` 且未加载至 `gui/501` launchd 域；已修正为 `~/opensrc/wealth-workbench` 与 `/opt/homebrew/bin/python3.11`，通过 `launchctl bootstrap` 重新加载并 `kickstart` 验证日志写入 `outcome=current`（`20261225`）；执行 `hithink-finance data sync --format json` 将本地 `v_daily_qfq` 从 `2026-11-13`（`10,426,256` 行）补齐至 `2026-12-25`（`10,481,506` 行，`quality.ok=true`）。
  - `skills-unified/01-investment/quant-stock-selection/scripts/build_sector_panel.py`：保留 `latest_day != as_of.isoformat()` 防过期硬校验（包括 `None`/空库与本地库超前两类失败保护），在落后报错中补充 `hithink-finance data sync --format json`（注明非 `db sync`）、`db query` 核验 SQL 与 `com.mode.market-sync` 定时任务日志排查入口；`_validate_as_of()` 在当日直通基础上，对非未来日期通过 `hithink-finance market calendar` 校验允许“当前最新已收盘交易日”（`15:00` CST 口径），继续硬拦截更早历史回测日期与未来日期；缓存新鲜度参考日对齐 `max(as_of, today)` 以确保周末同日重跑正常命中 TTL 缓存。
  - `skills-unified/01-investment/quant-stock-selection/references/sector-relative-strength-v1.md`：补充本地 `v_daily_qfq` 日期检查与 `hithink-finance data sync --format json` 命令说明，明确 `--as-of` 最新已完成交易日约束。
  - `skills-unified/01-investment/quant-stock-selection/tests/test_build_sector_panel.py`（新增）：覆盖落后硬失败与 `data sync` 指引、空值 `unknown`、超前硬失败、交易日当天/周末/周一收盘前与收盘后 `--as-of` 边界、周末同日二次运行缓存命中及 CLI 退出码 `2` 离线单测。
- **验证**：`/opt/homebrew/bin/python3.11` 下 `build_sector_panel.py --self-test`、`sector_relative_strength.py --self-test`、`validate_skill.py` 与 `tests/test_build_sector_panel.py`（6 项）全绿；实跑 `build_sector_panel.py --as-of 2026-12-25` 正常退出（0），导出 `572,330` 条 `v_daily_qfq` 前复权日线与 90 个 `881*.TI` 行业指数生成有效 `SectorPanel` JSON，并经 `sector_relative_strength.py` 复核（90 行业 / 87 可评估 / 16 只右侧领涨候选，0 数据质量错误）；仓库 `registry validate`、`lock check`、`profile resolve project/modeskills` 与 `tests/skill_harness` 全绿。
- **限制**：`LaunchAgents` plist 属于本机宿主运行态修复，不在本仓库跟踪；宿主 `~/.agents/skills/quant-stock-selection` 待本 PR 合并后按统一部署流程同步。
- **交付**：`skills-unified/01-investment/quant-stock-selection/{scripts/build_sector_panel.py,references/sector-relative-strength-v1.md,tests/test_build_sector_panel.py}`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### fix(a-share-intraday-analysis): 增加 `sector-heatmap` 轮动快照交易日与新鲜度硬门禁（#216）

- **需求**：修复 `runtime_public_market.py` 直接透传本机 `sector-heatmap` `/api/rotation/summary` 响应、未校验 `snapshot_time` / `provider_observed_at` / `benchmark.observed_at` 对应的 `Asia/Shanghai` 日期及 `stale` / `collection_state` 状态，导致上游滞留历史快照（如 `2026-12-08` 误报 `stale: false`、`collection_state: "ready"`，详见 `modeyang/sector-heatmap#69`）在 `--mode close --slot 20:00` 下被当作当日有效 `sectors.rotation` 透传且未标记 `degraded` 与 `gaps` 的缺陷（[#216](https://github.com/modeyang/modeSkills/issues/216)）。
- **实现**：
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_public_market.py`：新增 `_parse_shanghai_date()`、`_validate_rotation_summary()` 与 `_sanitize_gap_text()`；将 `snapshot_time`、`provider_observed_at`、`benchmark.observed_at` 统一转换为 `Asia/Shanghai` 日期与目标 `trade_date` 严格比对，任一日期落后或非目标交易日、`stale == true`、`freshness` 显式陈旧、`collection_state != "ready"`、缺少/损坏可核验时间戳或轮动接口请求失败时，均置 `sectors.rotation = None`（保留同源有效 `industry`/`concept` 板块数据）、标记 `degraded = True`，并在 `gaps` 写入含 `snapshot_id`、实测观测日期与目标交易日的可读告警（同时过滤可能误触下游飞书隐私门禁的词元）；`collect_public_market()` 与 CLI 新增可选 `--trade-date` 参数（默认当前 `Asia/Shanghai` 日期，保持向后兼容）。
  - `skills-unified/01-investment/a-share-intraday-analysis/tests/test_runtime_public_market.py`：新增 4 组（含子用例）离线单元测试，覆盖 `stale: false` 但日期滞后（`2026-12-08` vs `2026-12-25`）、单字段/UTC 跨日边界与未来日期错配、`stale: true`、`collection_state != "ready"`、全缺失/损坏时间戳、HTTP 报错词元清洗、正常当日快照通过，以及下游 `runtime_state_chain.py` 与 `runtime_feishu_deliver.py --dry-run` 联合兼容性断言。
- **验证**：在 `/opt/homebrew/bin/python3.11` 下通过 `a-share-intraday-analysis/tests` 全套 78 项离线单测；同步至本机 `~/.agents/skills/a-share-intraday-analysis` 后，针对本机滞留 `2026-12-08` 的 `:18975` 实测确认已拦截（`sectors.rotation: null`、`degraded: true`、`gaps` 明确标出 `2026-12-08` 与目标交易日），并通过本地回环新鲜快照模拟验证无陈旧数据时下游状态链与飞书干跑完全正常；`registry validate`、`lock check`、`profile resolve project/modeskills` 与 `test_intraday_analysis_registration.py` 全绿。
- **限制**：本修复为消费端防污染门禁，本机 `sector-heatmap` 后台轮动采集器停更根因由上游 `modeyang/sector-heatmap#69` 独立跟进。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/runtime_public_market.py,tests/test_runtime_public_market.py,README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`（关联 Issue [#216](https://github.com/modeyang/modeSkills/issues/216)）。

### feat(agent-archive): 新增 `orca` 原生来源适配器并落盘非对话活动层设计文档

- **需求**：Orca 管理的 Antigravity（agy）会话位于 `~/Library/Application Support/orca/agy-sessions/<hash>/brain/<conversation-id>/.system_generated/logs/transcript.jsonl`，不在 `~/.gemini/antigravity-cli` 中，既有每日归档未覆盖；另需针对 git 提交、改动文件、Orca Item 与自动化运行记录产出非对话活动层设计文档（不实施）。
- **实现**：
  - `skills-unified/03-agent-framework/agent-archive/scripts/agent_archive/orca_adapter.py`：新增 `OrcaAgyAdapter`，默认根 `~/Library/Application Support/orca/agy-sessions`，支持 `--native-root orca=PATH`；仅沿固定路径层级定位 `transcript.jsonl`（跳过无关 `skills/`、`scratch/` 运行时软链，路径上任何逃逸 symlink 仍 fail-closed）；按 `Asia/Shanghai` 半开窗口过滤并跳过无/无效时间戳记录计入 gap；对窗口内带 `truncated_fields` 的记录按行号核验 `step_index` 与 `created_at` 后从 `transcript_full.jsonl` 补齐（未恢复则保留紧凑版并报 gap）；排除 `media` 中的 `data:` URI；只读增强元数据（`<hash>/conversation_summaries.db`、`agent-session-domain.db` 的 `agent_session_records`、`bot-items.sqlite` 的 `items`、`~/.orca/bots/*/bot.json` 仅在默认根下读取 `id`/`name`，不读 `journal_items`、歧义不猜、缺失写 `null`）。
  - `scripts/agent_archive/{native_adapter.py,cli.py,writer.py}`：注册 `orca` 到 `APPROVED_NATIVE_SOURCES` 与默认 roots（不加入 JSONL walker）；`session_markdown` 支持可选会话头字段（`session_title`、`bot`、`bot_id`、`agent_name`、`parent_conversation_id`、`orca_session_id`），全部走既有脱敏规则。
  - `docs/NON_CONVERSATION_ACTIVITY_LAYER_DESIGN.md`：落盘部分 B 四类非对话活动层设计文档（含已核实/未核实数据源清单、候选仓库体量、推荐 `activity` layer、隐私边界与 qmd 体量估算）。
  - 精简 `SKILL.md` 以维持 `agent/global` profile metadata token 预算 ≤ 8000；同步更新 `README.md`。
- **验证**：新增纯合成测试 `tests/test_orca.py`，与现有测试合共 52 项全绿；对 `2026-12-23` 真实 `agy-sessions` 目录在临时目录实测 `--dry-run --json`（15 会话 / 2,291 记录，与独立扫描一致，770 个 truncated 字段全部恢复、0 未恢复、10 会话含标题、4 会话含 bot 归属）、写入 12.65 MB、`--verify-checksums` 通过、二次运行 checksum 全一致；临时目录已用 `trash` 清理，未写入 `~/.agent-dailogues`。
- **限制**：未修改 `~/.pi/agent/state/scheduler/tasks.json`；部分 B 仅落盘设计文档未实施；未提交推送/建 PR。
- **交付**：`skills-unified/03-agent-framework/agent-archive/{scripts/agent_archive/orca_adapter.py,scripts/agent_archive/native_adapter.py,scripts/agent_archive/cli.py,scripts/agent_archive/writer.py,tests/test_orca.py,docs/NON_CONVERSATION_ACTIVITY_LAYER_DESIGN.md,SKILL.md,README.md}`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### feat(daily-market-briefing): 早盘严格 Schema、确定性采集器与 ChatGPT 调研任务收敛（PR-B）

- **需求**：根治早盘 Sidecar JSON 字段漂移导致的空壳/大面积 `—` 渲染缺陷，补齐 07:30 确定性盘前数据采集器，避免公网隐私门禁对 2–3 位持股数量误杀公开盘面数字，并将自 12-20 停更的原 ChatGPT 固定会话高价值调研维度收敛进早盘单一主流程。
- **实现**：
  - `scripts/schema.py`：保留空数组及历史合法变体兼容，对非空数组实施元素级必填键校验并显式拦截已知漂移错键（`label`/`value`、`last`/`change_pct`、`turnover_yuan`/`breadth.note`、`sector`/`trend`、`item`、`key_points`、`kb_check.note`、`anomalies` 的 `sector`/`fact`/`judgement`、`sector_directions.condition`、`company_events` 的 `name`/`event`、`conditions` 的 `name`/`failure` 等），约束 `meta.chatgpt_consistency.status` 枚举与必填 `summary`。
  - `scripts/pre_market_renderer.py`：在 KPI 市场宽度副行与第 2 节宽度面板补充渲染红涨绿跌 `breadth.median_pct`；将列表形态 `overseas.macro_events` 默认 `source_tier` 改为 `media`；`nbs_metrics`/`pboc_ops` 支持 `nbs_tier`/`pboc_tier` 覆盖；省略 `meta.chatgpt_consistency` 时不再渲染空抽屉；`--self-check` 新增空 `.fact-text`/`.kpi-name`/`口径警示：` 及非休市指数表全行 `—` 结构性红灯；`_get_css(public_safe=True)` 同步剔除 `--ledger` 变量。
  - `scripts/public_privacy_gate.py`：对 1–3 位纯整数持仓数量（如 `200`/`300`/`600`）增加 ±12 字符持仓语境词/后缀单位门控，保留 `>=4` 位与小数精确指标全窗口拦截，消除对 `沪深300`/`200亿`/`300只` 的误杀。
  - `scripts/pre_market_collector.py`（新增，纯 Python 3 标准库）：物理隔离 `portfolio.sqlite`，不输出 `executive_summary.kpis`；四腿采集涵盖 `runtime_calendar.py` 子进程（含 `calendar_<year>.json` 回退与 `>=09:15 CST` 防混口径门禁）、严格串行 `hithink-finance`（6 大核心指数+腾讯降级、全 A 宽度与中位数、全量行业/概念 Top 10、两日同口径三池与零重叠断言及交集 2+ 板晋级率）、隔夜外围三源（腾讯美股陈旧/滞后过滤、Yahoo Chart 串行防 429 + `^TNX` 基点 bp + 周一防电子盘污染、东财全球/A50/离岸人民币）与 `finagent_overnight_export.py` 优雅降级。
  - `SKILL.md` & `references/pre-market-schema-contract.md`（新增）：清理已废弃的 2026-05/06 韭研公社旧流程，固化 4 步确定性早盘流水线与唯一 Schema 契约，收敛原 ChatGPT 硬科技/AI 生物医学/估值容忍度/利率流动性/海外财报日历分析框架并移除外部抓取停更会话步骤。
- **验证**：`/opt/homebrew/bin/python3.11` 运行 `daily-market-briefing` 31 项全离线单测全绿（`test_pre_market_renderer.py` 15 项、`test_public_privacy_gate.py` 8 项、`test_pre_market_collector.py` 8 项）；历史 `--validate-only` 回放 `2026-12-21`/`2026-12-22` 为 `ok: true`、`2026-12-24` 旧漂移稿拦截为 `ok: false`；`2026-12-24` 实机演练端到端采集耗时 `23.45s`，公网渲染 `--self-check` 0 红灯且 `public_privacy_gate.py`（含动态指纹）零违规通过；与 PR #211 的 `runtime_calendar.py`、`finagent_overnight_export.py` 只读联合冒烟通过；仓库 `registry validate`、`lock check`、`profile resolve project/modeskills` 与 `tests/skill_harness` 全绿。
- **限制**：`daily-market-briefing` 未注册于 `control-plane/registry.json`，本次未改动 `control-plane/` 文件以与 PR-A 保持零冲突；`2026-12-24` 实机验收为盘中演练模式（`--allow-intraday-rehearsal`），不覆写生产 `INVESTRAG` 归档，也不直接修改线上自动化配置。
- **交付**：`skills-unified/01-investment/daily-market-briefing/{scripts/{schema,pre_market_renderer,public_privacy_gate,pre_market_collector}.py,tests/{test_pre_market_renderer,test_public_privacy_gate,test_pre_market_collector}.py,references/pre-market-schema-contract.md,SKILL.md}`、`CHANGELOG.md`。

### fix(a-share-intraday-analysis,finagent-monitor): 根治日历缓存滞后与跨年截断并新增 FinAgent 隔夜脱敏薄导出

- **需求**：修复 `runtime_calendar.py` 因滚动日历缓存滞后导致次日误判非交易日、及按年份截断导致元旦首周抛错且无法推算前两交易日的线上 Bug；新增零第三方依赖、纯只读且硬隔离持仓隐私的 FinAgent 隔夜信号薄导出 CLI。
- **实现**：
  - `skills-unified/01-investment/a-share-intraday-analysis/scripts/runtime_calendar.py`：`refresh_calendar()` 保留 `hithink-finance` 返回的完整跨年有序 `rolling_dates_iso`（同时保留当年 `dates_iso`/`dates_compact`/`count` 向后兼容，当年无交易日时允许空列表不抛错）；`load_cached_calendar()` 兼容读取 `rolling_dates_iso` 与旧字段；`check_trading_day()` 在缓存缺失、缺少 `rolling_dates_iso` 或 `day_iso > max(all_dates)` 且 `fetched_at[:10] < day_iso` 时自动刷新（保留 `--no-refresh` 行为），并新增返回严格 `< day_iso` 的 `prev_trade_date` 与 `prev2_trade_date`。
  - `skills-unified/01-investment/finagent-monitor/scripts/finagent_overnight_export.py`：新增纯标准库只读 CLI（SQLite `?mode=ro` + `PRAGMA query_only = ON`），支持 `--db`/`--trade-date`/`--prev-trade-date`/`--start-cst`/`--end-cst`/`--limit`；SQL 粗筛结合 Python 精确 UTC→CST 边界过滤（含 `created_at IS NULL` 回退 `fetched_at`），`fact_signals` 按 `MAX(id)` 去重，探测 `sqlite_master` 后可选 `LEFT JOIN content_assessments` 取 `$.summary`；SQL 物理不查询 `evidence_json` 且输出前执行递归键名反泄漏校验（剔除含 `portfolio`/`matched_positions`/`exposure_score`/`account_id`/`rzrq` 键），DB 缺失或异常时优雅返回 `ok: false` 与退出码 `0`。
- **验证**：在 `/opt/homebrew/bin/python3.11` 下通过 `a-share-intraday-analysis/tests`（74 项，含滞后缓存刷新、跨年首周、`--no-refresh`、旧版缓存升级）与 `finagent-monitor/scripts/tests/test_finagent_overnight_export.py`（6 项，含 `evidence_json` 反泄漏红灯、1:N `MAX(id)` 去重、UTC→CST 边界与 `NULL` 回退、缺表兼容、缺失 DB 优雅降级、排序与限流）；本机只读冒烟与 `registry validate`、`lock check`、`profile resolve project/modeskills` 及 `tests/skill_harness` 全绿。
- **限制**：`finagent_overnight_export.py` 默认读取 `~/.finagent/finagent_monitor_v3.db`，仅输出脱敏公开字段且全部标记 `source_tier: "unverified"`，不接入持仓匹配。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/runtime_calendar.py,tests/test_runtime_calendar.py}`、`skills-unified/01-investment/finagent-monitor/scripts/{finagent_overnight_export.py,tests/test_finagent_overnight_export.py}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(a-share-intraday-analysis,portfolio-sync,a-share-auction-analysis): 收敛盘中运行底座、飞书幂等投递与 T-1 持仓视图（Item 250 / PR-2）

- **需求**：不新建第 3 个盘中技能，将盘中日历预检、公共盘面并发采集、防污染状态链、飞书幂等投递、本地 T-1 持仓视图与双节奏飞轮审计统一收敛至 `a-share-intraday-analysis/scripts/runtime_*.py`；同步收敛 `a-share-auction-analysis` 回执目录并修复 `portfolio-sync/scripts/get_latest_holdings.py` 质量门与脱敏缺陷，同时保持既有 4 个离线分析脚本与单测契约 100% 不变。
- **实现**：
  - `a-share-intraday-analysis/scripts/runtime_calendar.py`：年度交易日历本地缓存与零网络 `--check-today` 预检（`0` 交易日 / `1` 非交易日 / `2` 日历不可用），默认落 `~/.local/share/modebot-intraday/`（拒绝 Git 仓库内、`0700/0600` 原子写）。
  - `a-share-intraday-analysis/scripts/runtime_public_market.py`：物理隔离 `portfolio.sqlite` 的纯公共盘面并发采集器（宽度三腿 failover 过滤 `None`/停牌后再算 `flat`/`median_pct`/`ge_plus_5`/`le_minus_5`/`down_ratio`、主源 `offset` 翻页校验、腾讯第三腿代码去重、6 指数统一 Schema 含北证50、涨跌停/炸板池翻页聚齐与 `break_rate`/连板高度、本机 `sector-heatmap` 4s 优先降级 `hithink` 板块目录、客观红灯布尔位且不伪造绿灯或晋级率）。
  - `a-share-intraday-analysis/scripts/runtime_state_chain.py`：`fcntl.flock` + 原子写 `YYYY-MM-DD.jsonl`、严格 allowlist 禁私域、跨午休同源同模式且样本飘移 ≤5% 才算 Δ、降级记录不污染并自动回溯正常基线、3 日绿灯直读近 3 日 `.jsonl`（不双写 `rolling_close_3d.json`）。
  - `a-share-intraday-analysis/scripts/runtime_feishu_deliver.py` 与 `a-share-auction-analysis/scripts/deliver.py`：新增公共卡片隐私门禁（`PRIVATE_FIELDS` + 静态禁词 + 可选只读动态指纹且不回显原文）、`intraday-YYYYMMDD-HHMM` 幂等投递与 `--dry-run`；将 `a-share-auction-analysis` 默认 `RECEIPT_DIR` 迁移至 `~/.local/share/modebot-intraday/auction-delivery` 并支持 `INTRADAY_RECEIPT_DIR` 覆盖。
  - `portfolio-sync/scripts/get_latest_holdings.py` 与 `a-share-intraday-analysis/scripts/runtime_private_holdings.py`：补齐与 `portfolio_collector.py::latest` 一致的质量门（未通过返回 `unverified`，支持 `--allow-last-complete` 显式回溯并标 `stale_newer_unverified`）、`Decimal` 安全解析、`infer_exchange`（`92/4/8->BJ`、`6/9->SH`、`0/2/3->SZ`）、默认剥离 `account_id`、取消静默 CWD 旧文件回落；新建仅限本地 Orca Chat 的 T-1 持仓视图（含集中度/换手分轨/高点回撤/涨跌幅告警、持仓前复权 MA 缓存、强制 `previous_known`/`cash_unavailable: true`/无 VWAP 边界）。
  - `a-share-intraday-analysis/scripts/runtime_flywheel.py`：实现 `record-decision`、`weekly-audit`（缺档率/降级率/隐私拦截硬红灯/可选只读同票双向成交事实次数/人工介入预留/≤2 条候选不自动建工单）与 `monthly-backtest`（`N < 10` 拒出胜率与超额收益）。
- **验证**：在 `/opt/homebrew/bin/python3.11` 下通过 `a-share-intraday-analysis`、`a-share-auction-analysis`、`portfolio-sync` 及 `tests/skill_harness` 全套离线单元测试（含反常识红灯测试，纯合成数据）；`registry validate`、`lock check`、`profile resolve project/modeskills` 与 `agent/global`（token 预算 ≤ 8000）全绿。
- **限制**：未接入真实飞书群发送或真实持仓库；`a-share-intraday-analysis` 原有 4 个离线分析脚本与 `snapshot_store.py` 契约未改动。
- **交付**：`skills-unified/01-investment/a-share-intraday-analysis/{scripts/runtime_*.py,tests/test_runtime_*.py,SKILL.md,README.md}`、`skills-unified/01-investment/a-share-auction-analysis/{scripts/deliver.py,tests/test_delivery.py}`、`skills-unified/01-investment/portfolio-sync/{scripts/get_latest_holdings.py,tests/test_get_latest_holdings.py,README.md}`、`control-plane/{registry.json,skills.lock.json}`、`CHANGELOG.md`。

### feat(daily-market-briefing,finagent-monitor): 全公网 HTML 隐私闸门、早盘渲染器双轨物理脱敏与 finagent-x-fetch 接 twittercli（Item 249）

- **需求**：为所有发布到公网分享页（`share.orca.dev`）的 `07:30 / 15:00 / 20:00` 自包含 HTML/JSON 建立强制发布前隐私闸门；为 `pre_market_renderer.py` 增加源码级物理脱敏模式 `--public-safe`（覆盖 Sidecar JSON 与 Markdown 兜底双轨）；修补 `finagent-x-fetch.py` 使 `--backend` 支持 `twittercli` 并在 `thread` / `article` 模式下对齐 `twittercli` 优先路由。
- **实现**：
  - `skills-unified/01-investment/daily-market-briefing/scripts/public_privacy_gate.py`：新增零外部依赖公网隐私闸门 CLI（支持 `--portfolio-db` / `--no-dynamic` / `--json`），提供静态结构与禁词层（拦截 `#sec-6`、`id="sec-6"`、`b-ledger`、`portfolio-sync`、`class="...sensitive..."`、`data-privacy`、`privacyBtn`、`rzrqFundKey`、`fund_key`、`account_id`，避免误伤研报英文 `cost`/`quantity`）和只读 SQLite 动态指纹层（读取 `observed_snapshots` 最新快照的 `account_id` 及持仓代码/名称与精确 `quantity`/`cost`/`value` 或中文持仓敏感词 ±120 字符共现；DB 缺失或关闭时显式标记 `dynamic_checked: false` 与 `reason`）；命中即非零退出码（`2`）且严禁在 stdout/stderr/JSON 中回显原文或指纹值。
  - `skills-unified/01-investment/daily-market-briefing/scripts/pre_market_renderer.py`：新增 `--public-safe` 参数，开启时在 Sidecar JSON 轨移除持仓 KPI 5、跳过第 6 节渲染、剔除 `#sec-6` 导航与 `privacyBtn`/`data-privacy`/`b-ledger`/`.sensitive` 样式脚本并剥离顶层 `portfolio`/`holdings`；在 Markdown 兜底轨物理跳过第 6 节（含 `6.`/`六、`+持仓/账本/账户及 `sec-6`）与带 `sensitive` 标记区块；`audit_rendered_html(..., public_safe=True)` 适配无 `data-privacy="off"` 并直接复用 `public_privacy_gate` 静态规则校验；未传 `--public-safe` 保持既有行为 100% 兼容。
  - `skills-unified/01-investment/finagent-monitor/scripts/finagent-x-fetch.py`：`--backend` 新增 `"twittercli"` 选项；`thread` 分支按 `_capability_order` 路由 `twittercli` → `bird` → `opencli`（保留显式 backend 固定与兜底）；`article` 分支在 `auto`/`twittercli` 下优先走 `twittercli.fetch_article` 并保留 `opencli` 兜底。
- **验证**：在 Python 3.11 下新增并运行 `tests/test_public_privacy_gate.py`（7 项，含正向英文 `unit cost`/`quantity growth`、公开股价分析、静态 12 类硬红灯与动态合成 SQLite 账户/持仓指标/中文暴露词拦截及零回显断言）、扩展 `tests/test_pre_market_renderer.py`（12 项全绿，含既有 9 项兼容回归 + 双轨 `--public-safe` + `--self-check` + `public_privacy_gate.py --no-dynamic` + 私有 HTML 反向红灯）、新增 `finagent-monitor/tests/test_finagent_x_fetch_cli.py`（6 项全绿，离线 mock 验证 `twittercli` 参数解析与全分支路由/兜底/红灯报错）；`finagent-monitor` 既有 `test_content_cli.py` 与 `test_twittercli_adapter.py`、仓库 `registry validate`、`lock check`、`profile resolve` 与 `tests/skill_harness` 全绿。
- **限制**：本次仅按协调器决策刷新 `control-plane/skills.lock.json` 中因 `mode/finagent-monitor` 目录哈希更新产生的单行 `registry_hash`（`control-plane/registry.json` 保持零改动）；测试均使用合成数据与离线 mock，不访问真实账户数据或外部网络。
- **交付**：`skills-unified/01-investment/daily-market-briefing/scripts/{public_privacy_gate.py,pre_market_renderer.py}`、`skills-unified/01-investment/daily-market-briefing/tests/{test_public_privacy_gate.py,test_pre_market_renderer.py}`、`skills-unified/01-investment/finagent-monitor/scripts/finagent-x-fetch.py`、`skills-unified/01-investment/finagent-monitor/tests/test_finagent_x_fetch_cli.py`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### feat(handoff-compact): 将 Pi handoff-compact 扩展沉淀为跨 agent 通用技能（Item 236）

- **需求**：把 `~/.pi/agent/extensions/handoff-compact.ts`（110 行，Pi 专属扩展）做成任何 agent 都能照着做的通用 skill，覆盖上下文压缩前固定五段交接落盘、`HANDOFF_READY <path>` 回执、`focus` 保留重点与宿主压缩触发，并为 Pi 用户保留扩展说明与源码副本。
- **实现**：新增 `skills-unified/03-agent-framework/handoff-compact/SKILL.md`（通用 4 步流程 + `handoffDir()` 解析优先级 + 固定五段模板 + Pi 扩展命令/事件钩子/迁移说明 + 与 mattpocock `handoff` 的区别对比表），附原样拷贝的 `references/handoff-compact.ts`（SHA-256 与原文件一致）；补 `skills/handoff-compact` 相对路径双轨软链与 `~/.agents/skills/handoff-compact` 宿主软链（不动 `global.json` profile）；注册到 `control-plane/registry.json`（`mode/handoff-compact`）、`control-plane/skills.lock.json` 与 `skills-unified/README.md`（03-agent-framework 表格）。
- **验证**：`registry validate` 返回 `error_count=0`、`ok=true`（3 条既有无关 warning）；`lock update --write` 后 `lock check` 返回 `diff_count=0`、`ok=true`；`tests/skill_harness` 66 项全绿（174.704s）；原扩展源码 SHA-256 与 `references/handoff-compact.ts` 一致且未修改原文件；未改 `~/.agents/skills/handoff` 与 `global.json`。
- **限制**：本次仅产出 skill 文档、扩展参考副本、控制面登记与软链；未实际触发上下文压缩，未运行 `deploy_skills.py`，未修改 `control-plane/profiles/agents/global.json`。
- **交付**：`skills-unified/03-agent-framework/handoff-compact/{SKILL.md,references/handoff-compact.ts}`、`skills/handoff-compact`、`~/.agents/skills/handoff-compact`、`control-plane/{registry.json,skills.lock.json}`、`skills-unified/README.md`、`CHANGELOG.md`。

### feat(oss-eval): 新增开源项目验证、8 步评估与测试案例生成技能（Item 230）

- **需求**：把三篇已沉淀方法论（`verify-open-source-claims`、`open-source-project-evaluation-8step`、`local-capability-evaluation`）串成可执行 skill：输入 GitHub 仓库 → 宣称验证 → 8 步评估 → 自动生成测试案例 →（授权后）隔离试装 → 四维评分报告，默认只出方案不自动安装。
- **实现**：新增 `skills-unified/03-agent-framework/oss-eval/SKILL.md`（不复制三篇 playbook 全文，以表格引用并提炼 5 阶段输入/动作/输出/停止条件、硬边界与最终报告模板），内置 CLI/库/MCP/Skill/桌面工具 5 套分类测试案例模板（每类 ≥3 案例：官方宣称复现/边界失败/本机真实场景，含目标/前置/命令或操作/预期输出/通过标准/失败信号 6 字段）；补 `skills/oss-eval` 相对路径双轨软链，并注册到 `control-plane/registry.json`、`control-plane/skills.lock.json` 与 `skills-unified/README.md`（03-agent-framework 表格）。
- **验证**：`registry validate` 返回 `error_count=0`、`ok=true`（3 条既有 warning 与本次无关）；`lock update --write` 后 `lock check` 返回 `diff_count=0`、`ok=true`；`tests/skill_harness` 66 项全绿；软链可解析、YAML frontmatter 与 3 个 playbook 引用路径均已核验；未运行 `deploy_skills.py`。
- **限制**：本次仅产出 skill 文档与控制面登记，未实际安装或试装任何开源项目，未运行测试案例，未部署到 `~/.agents/skills/oss-eval`。
- **交付**：`skills-unified/03-agent-framework/oss-eval/SKILL.md`、`skills/oss-eval`、`control-plane/{registry.json,skills.lock.json}`、`skills-unified/README.md`、`CHANGELOG.md`。

### feat(flow-agent-video): 从 ~/.agents/skills 迁入 Flow 多镜头成片技能

- **需求**：把已固化的 Google Flow 网页流程技能纳入 modeSkills 单一源头管理，`~/.agents/skills/flow-agent-video` 改为指向仓库的软链。
- **实现**：新增 `skills-unified/04-content-creation/flow-agent-video/SKILL.md`（内容与原技能一致），补 `skills/flow-agent-video` 双轨软链，注册到 `control-plane/registry.json` 与 `skills-unified/README.md`。
- **验证**：`registry validate` error_count=0；`lock check` 在 `lock update --write` 后 diff=0；根 `tests/skill_harness` 相关测试通过；宿主软链可解析且内容一致。
- **限制**：仅迁移技能声明，未触发 Flow、未使用 credits、未改 SKILL.md 内容。
- **交付**：`skills-unified/04-content-creation/flow-agent-video/SKILL.md`、`skills/flow-agent-video`、`control-plane/{registry.json,skills.lock.json}`、`skills-unified/README.md`、`CHANGELOG.md`。

### feat(daily-market-briefing): 落地每日早盘财经汇总双轨单文件 HTML 渲染器（Item 225）

- **需求**：按定稿设计规格改版每日早盘财经汇总 `pre_market.html`，采用「Sidecar JSON (`pre_market_data.json`) 优先 + 纯 Markdown 兜底降级」双轨单文件模板渲染器，解决文字密密麻麻、嵌套方括号 Markdown 链接失效、第 7 节观察条件被压成单段等缺陷，内置暖纸浅色 / 深石板暗色一键切换与持仓脱敏开关。
- **实现**：在 `skills-unified/01-investment/daily-market-briefing/scripts/` 新增零外部依赖纯 Python 3 标准库实现（`schema.py`、`md_parser.py`、`pre_market_renderer.py`）：
  - `schema.py`：实现规格 5.1 节 `pre_market_data.json` Schema 校验与分类归一化，兼容非交易日/隐私脱敏持仓/部分数据源缺省时的安全降级。
  - `md_parser.py`：实现支持任意层级嵌套方括号与 URL 平衡括号的链接解析器（修复 `[公开市场业务交易公告[2026]第243号](...)` 裸露缺陷）、拦截不安全协议、保留 `*ST` 股票代码不误判斜体、拆分第 7 节有序列表及表格为独立观察条件卡片、分离事实/研判块与 5 档可信度徽章并折叠审计抽屉。
  - `pre_market_renderer.py`：实现单文件自包含 HTML 渲染器与 CLI（`--md`/`--data`/`--mode auto|json|markdown`/`--out`/`--validate-only`/`--self-check`），内联暖纸浅色 + 暗色（`data-theme="dark"` + `localStorage`）CSS 变量、内联 SVG 柱状图（全量消费 CSS 变量且避免非法 `height="auto"` 属性）、三态阅读视图、持仓脱敏开关、第 2 节板块 Tab、第 5 节公司事件筛选、375px 移动端零横向溢出与持仓表首列粘性冻结。
- **验证**：新增自包含单元测试 `tests/test_pre_market_renderer.py`（9 项全绿，覆盖嵌套方括号链接、第 7 节有序列表与表格卡片化、Sidecar JSON 校验与零外链渲染、纯 Markdown 兜底、非交易日与缺失字段安全降级、非法 JSON 自动回退、CLI `--validate-only`/`--self-check` 及浅/暗主题 WCAG AA ≥ 4.5:1 对比度）。基于 `2026-12-21` 与 `2026-12-16` 真实 `pre_market.md` 实测双轨输出，经无头 Chrome CDP 在 `1440x900`（浅色/暗色切换、SVG 暗色变量、三态阅读、脱敏模糊、Tab/事件筛选、抽屉展开）与 `375x812`（零页面级横向溢出、`sticky-first` 粘性列）验证通过且零 runtime errors；仓库 `registry validate`、`lock check` 与 `tests/skill_harness` 通过。
- **限制**：本次不直接覆写线上 `~/INVESTRAG/01_sources/research/daily/2026-12-21/pre_market.html`，也不修改线上 Orca automation (`9125aa9b-2a78-4e3a-b821-652f16341838`) 配置；已安装副本（`~/.agents/skills/daily-market-briefing`）待合并部署后生效，定时任务需按接入建议补充 Sidecar JSON 落盘与渲染调用段落。
- **交付**：`skills-unified/01-investment/daily-market-briefing/scripts/{__init__.py,schema.py,md_parser.py,pre_market_renderer.py}`、`skills-unified/01-investment/daily-market-briefing/tests/test_pre_market_renderer.py`、`skills-unified/01-investment/daily-market-briefing/SKILL.md`、`CHANGELOG.md`。

### fix(news-aggregator): 区分华尔街见闻网络失败和空结果

- **需求**：网络失败不可伪装为正常空源，避免误判资讯缺失及跳过告警或回退。
- **实现**：将 requests、HTTP 状态及响应解析异常包装为带来源和异常链的 FetchError；CLI 继续抓取其他源，stdout 保留新闻数组，stderr 在失败时输出各源状态 JSON 并以退出码 1 表示部分或全部失败，不保存不完整报告。
- **验证**：离线 mock 覆盖连接、DNS、超时、HTTP 错误、非法响应、正常空结果、单源及多源 CLI；6 项测试通过，registry 与 lock 检查通过。
- **限制**：并发简报沿用现有记录失败后继续的行为；CLI 仅在 FetchError 时汇报状态，其他来源既有吞错未改，未访问真实服务。
- **交付**：`skills-unified/02-content-extraction/news-aggregator-skill/scripts/fetch_news.py`、`skills-unified/02-content-extraction/news-aggregator-skill/tests/test_wallstreetcn.py`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### fix(finagent-monitor): 两周期巡检判定与成功空批口径

- **需求**：区分成功查询但没有新帖、采集进程失败和计划未运行，为 900 秒巡检提供可证的两周期判定；不把人工补采或长运行当成正式周期成功。
- **实现**：X List 后端成功返回空列表时记录后端成功并返回空批，通道全部失败仍非零退出。候选纯函数按半小时日历班次判定，默认来源未验证为 `unknown`，不允许自愈；仅调用方确认计划身份及完整覆盖后才计算漏班、连续失败、空批成功和未完成状态，排除明确标记的人工及恢复记录。计划假设及待验证的来源边界见 [候选契约](skills-unified/01-investment/finagent-monitor/docs/ingest-watch-candidate.md)。
- **验证**：合成事件覆盖巡检相位偏移、跨时区及跨日宽限边界、两次漏班、双失败、漏班后失败、空批、人工记录、进行中和身份不明；纯状态测试覆盖告警去重、单次自愈、重新武装与运行中禁止自愈。验证仅为隔离测试，不连接生产或真实通知。
- **限制**：现有 `~/.finagent/bin/watch-services.py` 的 900 秒 watcher 未接管；launchd 日志无法证明计划身份，单纯在同一 label 的入口标记 scheduled 也不能区分 kickstart。候选缺可信来源、部署接线、覆盖验证及持久状态/命令/通知隔离验收，不可启用线上自愈；迁移和回滚需另行批准。
- **交付**：`skills-unified/01-investment/finagent-monitor/{scripts/v3/finagent_monitor_v3/adapters/x_twitter.py,scripts/v3/finagent_monitor_v3/ingest_watch.py,scripts/v3/finagent_monitor_v3/ingest_watch_state.py,scripts/v3/tests/test_kaze_ingest.py,scripts/v3/tests/test_ingest_watch.py,scripts/v3/tests/test_ingest_watch_state.py,README.md}`、`CHANGELOG.md`。

### feat(wechat-local-export): 新增微信本地导出技能（签名判定 + GUI 采集）

- **需求**：微信官方发行版（hardened runtime、无 get-task-allow）下 `task_for_pid` 恒失败，取钥不可行；需要把「先判能不能解密、不能就 GUI 采集」沉淀成可调用技能，避免每次重新踩坑。
- **实现**：新增 `skills-unified/06-utilities/wechat-local-export/`：30 秒前置判断（`codesign -dv` 看 `flags=0x10000(runtime)` + 内核 `macOSTaskPolicy` 日志）、wx-cli 4.x 数据布局与 init/doctor/key extract 差异、GUI 采集流程（`cgx scrollpix` 像素滚动、逐屏截图、剪贴板取全分辨率原图并 `shasum` 去重）、六条坑单；随技能附带 `assets/cgx.c`（CGEvent 点击/拖拽/line 滚动/像素滚动/按键）与 `assets/wxclip-save`（osascript 取剪贴板 PNG）。注册到 `control-plane/registry.json` 与 `skills-unified/README.md`，并补 `skills/` 双轨软链。
- **验证**：`registry validate` error_count=0；`lock check` 在 `lock update --write` 后 diff=0；根 `tests/skill_harness` 66 项全绿（含双轨软链镜像测试）。
- **限制**：GUI 采集依赖辅助功能授权与窗口前置，坐标按屏幕分辨率写死需当次确认；技能不含解密路径（不重签官方 app）。
- **交付**：`skills-unified/06-utilities/wechat-local-export/{SKILL.md,assets/cgx.c,assets/wxclip-save}`、`skills/wechat-local-export`、`control-plane/{registry.json,skills.lock.json}`、`skills-unified/README.md`、`CHANGELOG.md`。

### feat(investrag-workflow): 手建正式 Signal 门禁入口（push_signal.py）

- **需求**：Orca item 81 要求给已手建的合规正式 Signal 一个受控推送入口：路径/类型严格边界、复用现行 pusher 的评级准入/锁内重读/持久化、正式模式不重发、坏配置 fail-closed、强制干跑零副作用，并把结果与审计 `decision_id` 结构化输出。
- **实现**：新增 `scripts/harness/adapters/push_signal.py`：只接受 `$INVESTRAG_KB_ROOT/03_memory/signals` 顶层 `.md`（相对路径以 KB 根为基准），拒绝 `_archive`/`_machine`、链接逃逸；frontmatter 可省略 `type` 或写 `signal` / `投资信号`，仅显式拒绝 `readme` / `committee_analysis` 等已知非信号类型；评级是否存在沿用 `build_signal_context` 的 `signal_tier > rating > grade` 解析，三者全缺给 input_error，B/C/D 仍走门禁否决。在 runtime 下建独占 `TemporaryDirectory` 写入 KB 相对路径的 `step5_signal.json`，调用现行 `feishu_signal_pusher`，退出自动回收临时目录。`feishu_signal_pusher.py` 增加显式 `--dry-run` 与配置错误 shadow 保护：坏配置正式运行仍落 `gray` + `price_status_source: fail_closed` 且 rc=1；坏配置 + 强制干跑 rc=1 但只写审计，不改 frontmatter、不写 sidecar/step6、零外发；干跑不取 Signal 锁（不串行化，并发重复审计行可接受），评级准入不变。stdout 输出 `verdict/shadow_verdict/final_verdict/pushed/reason/decision_id/decision_log/manual_verify/dry_run`，区分门禁影子结论、生效动作与真实外发结果；`decision_id` 按本次唯一 `run_id` 从审计日志精确定位；`send_failed:*` 可重跑，飞书受理但写回失败或结果不可解析时 `manual_verify: true` 且不自动重发；业务 veto/defer/skip 默认 rc=0，输入/配置/执行/审计错误与 `--require-push` 未真发非零。fail_closed 产生的 gray 不增加清除开关，文档明确走裁决器或人工核对后修字段。
- **验证**：新增 `tests/harness/test_manual_push_signal.py` 23 项（路径/类型拒绝、无 type / `投资信号` / `chain_signal` 接受、`readme`/`committee_analysis` 拒绝、缺评级 input_error、真实 Signal 形态隔离 dry-run 字节一致、评级否决、require-push、正常干跑零副作用、坏配置两模式、veto/defer 重跑新 decision_id、成功后不重发、明确未送达可重试、受理未写回人工核验、审计定位、临时目录回收、formal 取锁/干跑不取锁），全程 mock transport；`python -m unittest discover -s tests/harness` 104 项全绿。真实 KB（无 `type`、`rating: B+` 的历史 Signal）用隔离 runtime 执行 `--dry-run`：文件 sha256 前后一致、零飞书外发、结构化 verdict 返回 rc=0。`registry validate` error_count=0、`lock check` diff_count=0、根 `tests/skill_harness` 66 项通过。
- **限制**：只服务已手建的合规正式信号；正式 workflow 的 `SIGNAL` 命令未配置、FinAgent 显式 `NO` 两处业务缺口未改。强制干跑仍会拉行情只读数据；入口把 pusher 的 `send_failed:*` 视为明确未送达（通道级超时无法与拒收区分），送达不明兜底只看“已受理未写回/结果不可解析”。#201 的 runtime 路径迁移未复制，合并性已在临时 worktree 验证。
- **交付**：`skills-unified/01-investment/investrag-workflow/scripts/harness/adapters/{push_signal.py,feishu_signal_pusher.py}`、`tests/harness/test_manual_push_signal.py`、`SKILL.md`、`CHANGELOG.md`。

### fix(investrag-workflow): 统一 runtime root 并验证 Signal 推送链路

- **需求**：修复默认 runtime 数据仍指向历史 `.hermes` 目录的问题；在隔离副本运行真实 extracted 来源，确认正式 workflow 到 pusher 的实际边界且零外发。
- **实现**：默认 DB、push gate 与 step-command env 统一使用 `~/.local/share/investrag-workflow/data`；push gate 检出旧 `.hermes/workspaces/investrag-workflow/data` 时向 stderr 告警并改用新默认，避免新日志/锁/配置写入历史树。Workflow bridge 将所选 ledger DB 父目录作为子进程 runtime root，并读取 `INVESTRAG_KB_ROOT`，支持隔离 KB；step command 经 `shlex` 解析为 argv 后无 shell 启动，并同步更新命令契约。另修正 `failed_report` 返回类型标注。
- **验证**：隔离副本真实 extracted 文件哈希一致；完整 harness ledger run succeeded；step1–6 产物链见 [`ISOLATED_SIGNAL_WORKFLOW_VALIDATION_20261203.md`](skills/investrag-workflow/docs/ISOLATED_SIGNAL_WORKFLOW_VALIDATION_20261203.md)。信号步骤实际 skipped、未产 Signal artifact；pusher 确实执行并返回 `no signal artifact, skipped`，发送函数计数为 0，`gate_decisions.jsonl` 未生成。业务测试 85 项通过；`lock check` 在重算 registry hash 后通过。旧 `.hermes` 数据只读核实为 22,335,488 bytes、2,745 runs，未迁移或改写。
- **限制**：verify、knowledge、signal 命令未配置，因此本次不能证明真实 Signal 生成后的门禁判定；需补齐 signal 产物后才能验证决策日志字段与 verdict。`finagent-workflow-runner.py` 使用 DB 父目录传 runtime root，且其独立流程的 signal_push 明确跳过。
- **交付**：`skills/investrag-workflow/scripts/harness/{models.py,bridges/workflow_steps.py,adapters/push_gate.py,adapters/investrag-step-commands.env}`、命令契约、测试、验证报告、`skills/finagent-monitor/scripts/finagent-workflow-runner.py`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### fix(investrag-workflow): kb_root 持久化与重试语义（master 复审项）

- **需求**：master 复审 task 5b7a2f8a8a77：FinAgent runner 把已验证的 kb_root 传给 RunRequest 与 retry_run；ledger 持久化新 run 的规范化 kb_root（旧库迁移兼容），重试默认用记录值；无记录的旧 non-manual run 必须显式声明且给清晰错误、绝不回退生产根；有记录时拒绝指向不同根的覆盖（防跨库重放）。
- **实现**：`runs` 表新增 `kb_root` 列（CREATE TABLE 含新列 + ensure_schema 对旧库 PRAGMA 探测后 ALTER 迁移）；`create_run` 持久化 realpath 规范化根；orchestrator `retry_run` 解析顺序＝记录值优先 → 覆盖必须与记录一致（不一致抛 `kb_root override ... does not match ... refusing cross-knowledge-base replay`）→ 旧记录为空时必须显式传入（否则抛 `no recorded kb_root ... refusing to fall back to the production knowledge base`），显式传入后回写记录（`set_run_kb_root`），manual 来源不受约束；CLI retry 捕获 ValueError 返回 `retry_refused` exit 1；FinAgent runner 的 run/retry 均显式传 `kb_root=str(root)`。
- **验证**：investrag-workflow 94 项全绿，新增 `test_kb_isolation.py` 的持久化/重试语义/旧库迁移 10 项（含真实 CLI retry、旧库 ALTER 迁移、跨根覆盖拒绝后原 run 仍可在正确根重试）；另新增 `test_step_commands_pin_branch_adapters_for_log_and_signal_push`——log 与 signal_push 两步都钉到被测分支适配器路径（探针阻断真实外发并记录模块 `__file__`），证明运行的是分支文件而非部署副本；隔离验证语义与可复现命令写入 `docs/STEP_COMMAND_CONTRACT.md` §8 与 `docs/HARNESS.md`（env 加载器不展开 `${...}`，一律字面路径）；旧 run 即使 retry 返回 `no retry needed` 也会回写显式 kb_root（orchestrator 注释与本文均已注明）。finagent-monitor 43 项全绿，新增真实 runner 集成测试 `RunnerKbRootAndSyncIntegration`——临时 KB+本地裸远端跑真实 `finagent-workflow-runner.py`（--library 指仓内 investrag-workflow）：run 后 `runs.kb_root == realpath(kb)`、sync 推送的 commit 文件集恰等于实际产出（01_sources 产物 + log.md，seed 文件不在内）、retry 复用记录值且 sync NOOP 不产生空提交、全程生产 `~/INVESTRAG` 的 HEAD+`git status --porcelain=v1 -uall` 逐字节不变。遗留调用核查：直接调 `retry_run`/`RunRequest` 的仅 harness cli.py 与 finagent-workflow-runner.py（均已更新）；`fact_signal_invest_analyzer.py` 经 runner CLI 调用，无需改动（其对旧 run 的 retry 会显式传根并被回写记录）。
- **限制**：已安装副本（`~/.agents/skills`、`~/.hermes`）在技能重新部署前仍带旧行为；生产 retry 旧 run 第一次仍需 runner 显式传根（已传，无需人工介入）。
- **交付**：`scripts/harness/{orchestrator,ledger,cli}.py`、`scripts/harness/storage/migrations.py`、`scripts/harness/adapters/log_writer.py`、`tests/harness/test_kb_isolation.py`、finagent-monitor `scripts/finagent-workflow-runner.py`、`scripts/tests/test_workflow_sync.py`。

### fix(investrag-workflow): 非 manual 运行必须显式声明 kb_root（隔离门禁）

- **需求**：master 指令（task 060583846794）：隔离验证把 PROCESSED 条目写进了生产 `~/INVESTRAG/log.md`（18:13，来源 /tmp 沙箱），要求修掉写穿隔离的漏洞并加断言。
- **根因**：基类 `WorkflowStepBridge._resolve_kb_root` 对非 manual 来源在 context 无 `kb_root` 覆盖时静默回退到硬编码生产根 `KNOWLEDGE_BASE_ROOT=/Users/yanggenxing/INVESTRAG/`（models.py），并把该路径经 `INVESTRAG_KB_ROOT` 传给外部 log 步骤命令（log_writer.py）——验证沙箱（临时 KB+DB）因此把 log 写进了生产库。FinAgent runner 自身全量覆写 execute() 用自己的 --kb-root，未受影响；洞在共享 bridge 的回退逻辑。
- **实现**：`_resolve_kb_root` 对非 manual 且无显式 `kb_root` 一律 fail-closed（抛 ValueError，不再回退生产根）；`RunRequest` 新增 `kb_root` 字段，orchestrator 把它透传进步骤 context，`retry_run`/CLI `run`/`retry` 均支持 `--kb-root` 显式声明；manual 来源仍用 run_dir 内 mock root，生产 FinAgent runner 行为不变。顺手修 log_writer.py：log.md 不存在时 `bak_path` 未初始化的 NameError（正是泄漏链路上的写入函数）。
- **验证**：新增 `tests/harness/test_kb_isolation.py` 3 项——①非 manual 无 kb_root 必须失败且生产 `git rev-parse HEAD`+`git status --porcelain=v1 -uall` 快照前后逐字节不变；②带 `--kb-root` 的隔离全链路只写临时 KB（来源路径落在临时目录、不含生产根），生产快照逐字节不变；③manual mock root 行为保持。investrag-workflow 全套 84 项全绿，finagent-monitor 定向 5 项全绿。
- **限制**：已安装副本（`~/.agents/skills/investrag-workflow`、`~/.hermes/skills/investment/investrag-workflow`）仍带旧回退逻辑，需 PR 合并后重新部署技能才生效；临时 KB 的 log 断言若与生产 launchd 并发写撞车会误报，失败时先分辨写入方。
- **交付**：`scripts/harness/bridges/workflow_steps.py`、`scripts/harness/models.py`、`scripts/harness/orchestrator.py`、`scripts/harness/cli.py`、`scripts/harness/adapters/log_writer.py`、`tests/harness/test_kb_isolation.py`。

### feat(investrag-auto-github): 入库后白名单同步与脏状态巡检

- **需求**：INVESTRAG 入库完成后仅同步本次实际产物；同步失败不阻断入库并留下重试清单；提供只读工作树巡检。
- **实现**：FinAgent runner 在 `log` 成功后从各步骤 workflow JSON 读取 raw/extracted/source_index 三件套及 log 步骤产物，调用 `scripts/sync_github.sh <commit-msg> <path...>`；失败写 `outputs/finagent_sync_retry.jsonl`。生产符号链接指向 modeSkills main，PR 合并后接线方生效。
- **验证**：INVESTRAG `tests.test_sync_github` 与 `tests.test_kb_dirty_check`；modeSkills `scripts.tests.test_workflow_sync`。真实链路、隔离 clone 推送与 launchd 安装尚待验收/审批。
- **限制**：生产链路不会在 PR 合并前启用；同步失败记录留给人工/后续重试，不自动重放；launchd plist 未安装。
- **交付**：INVESTRAG `scripts/{sync_github.py,sync_github.sh,kb-dirty-check}`、对应 tests、`.gitignore`；modeSkills `finagent-workflow-runner.py`、定向测试与本 CHANGELOG。



### feat(investrag-workflow): 回放离线分析①覆盖率缺口 + ②阈值敏感性（只读统计，master 先审）

- **需求**：基于已合并 signal_replay（main bbe8ac6）两项纯离线分析：①对 216 条 parse_failed 只读统计「正文点名了公司但 targets 未落代码」的三类分布（正文 6 位代码 / KB 卡名匹配 / 纯主题），为未来补全抽取决策提供输入；②用 185 条可判定样本 targets_metrics 离线复算阈值分位与敏感性矩阵。不碰生产 KB/配置/调度，不实现 A 方案正文抽码。
- **实现**：新增 `scripts/analyze_coverage_gap.py`（读 replay_decisions.jsonl + KB signals 只读 + 02_knowledge/companies 卡名，复用 push_gate 的 frontmatter/代码正则）与 `scripts/analyze_threshold_sensitivity.py`（复用 push_gate.classify_snapshot 判定，对 20cm chg 10–14 / 10cm chg 5–8 / v20 1.5–3.0 / vr 1.5–2.5 单维扫描，信号级三态=最强态）；报告落 `docs/replay/SIGNAL_COVERAGE_GAP_20261204.md` 与 `docs/replay/THRESHOLD_SENSITIVITY_20261204.md`。
- **验证**：新增 `tests/harness/test_replay_offline_analysis.py` 15 项全绿（三类分类、日期/非法前缀剔除、扫描阈值翻转计数、分位函数、metrics 重建快照）；复算基态 68/21/96 与回放报告 §2 完全一致；`lock check` ok；全程零网络零 KB 写入。
- **限制**：①B 类按 KB 卡名精确子串匹配，同名歧义与 KB 外公司（如全信股份）不计入 B；②为单维扫描，未做组合扫描与滚动窗口分布。
- **交付**：`skills-unified/01-investment/investrag-workflow/scripts/{analyze_coverage_gap,analyze_threshold_sensitivity}.py`、`tests/harness/test_replay_offline_analysis.py`、`docs/replay/{SIGNAL_COVERAGE_GAP,THRESHOLD_SENSITIVITY}_20261204.md`、`CHANGELOG.md`。

### feat(investrag-workflow): 推送门禁 v1——可配置骨架 + 实盘缺陷收敛（master 先审）

- **需求**：owner 在 Orca item 81 确认验收标准并授权 v1。把 v1.2 推送闸抽成可拆卸/可配置骨架，收敛三处实盘缺陷，保持 `>=B+` 准入不可旁路、dry-run 零副作用、默认行为与 v1.2 等价（仅获批差异单列）。基线 `main` `76cb53f4b`（含已合并 #194）。
- **实现**：新增扁平两模块 `scripts/harness/adapters/market_data.py`（动态 n 根腾讯日 K + 盘中主备 `tencent_qt`/`eastmoney_f50`，5 日量比与 1 日 `v/pv`、20 日 `v20` 严格分口径）与 `push_gate.py`（共享 `build_signal_context` 四种 targets fallback、评级准入、有序门禁链 `veto>defer>allow` 聚合、≤40 行 JSON 配置内置 v1.2 等价默认、`DecisionLogger` 写 `gate_decisions.jsonl`）。改造 `feishu_signal_pusher.py` 与 `gray_adjudicator.py` 共用二者；删除已抽离的 `price_status_writer.py`。获批差异：补 `A+`、兼容 `grade`（`signal_tier>rating>grade`）、复用 #191 `lark-cli` 降级、`companies` fallback、动态 K 线根数、按实际已收盘交易日判超时（修周末/长假误杀）、`gray_vr_chg_le=null` 修 20cm `(5%,7%]` 非单调、`unknown`/非法值区分。配置损坏 fail-closed 落盘 gray 并 exit 1；补推失败可重试、成功后复跑不重发。飞书首行格式不变（`price_status` 展示 deferred 待 v2）。
- **验证**：investrag harness 业务测试 70 项全绿（`python -m unittest discover -s tests/harness`，含高低评级/缺失/grade 回归、干跑/禁用不旁路、两入口解析一致、交易日与完整 bar 校验、5日/1日/20日口径与 20cm 非单调边界、T0→T1→补推失败→重试→成功不重发端到端、dry-run 逐字节零外发、配置损坏可裁决、v1.2 vs v1 固定批次对照仅获批差异）；新增 `.github/workflows/investrag-workflow-ci.yml` 把业务测试接入 PR CI。根 harness 66 项全绿、`registry validate`/`lock check` ok（无漂移，锁文件未变）。隔离副本真实腾讯日 K 复核：600519.SH 2026-12-03 +0.2173%、v/pv 0.7491、v20 0.7356 → unreacted，禁用外发（`scripts/real_kline_recheck.py`）。三处实盘缺陷（评级漏判/非单调/周末长假误杀）各有回归测试。
- **限制**：盘中主备源与灰度对比为 v2 范畴，v1 默认 `closed_bar_only`；T+3 回填与离线贝叶斯复盘为 v3，未实现；真实外发验证未做（按 owner 要求禁用），飞书通道仅以 mock 与 lark-cli 降级单测覆盖。合并与上线留待本 PR 审查完成后的明确授权。
- **交付**：`skills-unified/01-investment/investrag-workflow/scripts/harness/adapters/{market_data,push_gate,feishu_signal_pusher,gray_adjudicator}.py`、`scripts/real_kline_recheck.py`、`tests/harness/{test_market_data,test_push_gate,test_gray_adjudicator,test_pusher_e2e,test_v12_baseline_comparison}.py`、`docs/DESIGN_PUSH_GATE_BAYESIAN_20261203.md`、`.github/workflows/investrag-workflow-ci.yml`、`CHANGELOG.md`。

### feat(finagent-monitor): X 主采集通道切换为 twitter-cli，补齐 preflight 与失败降噪

- **需求**：bird 0.8.0 已 deprecated 且无 X Article 能力；kaze search 实测不可用；需要把 X 采集主通道换成 twitter-cli（`jackwener/twitter-cli` v0.9.0），bird/opencli 保留为兜底，并补 preflight 探活与失败日志降噪。
- **实现**：新增 `adapters/twittercli.py`（`FINAGENT_TWITTERCLI_BIN`，默认 `~/.local/bin/twitter`；`twitter ... --json` 子进程调用；输出归一成 bird 契约：`author.screenName→author.username`、`createdAtISO→createdAt`、`media[].url→media_url`、`urls→entities.urls`、`id→source_post_id`；`nextCursor` 仅在单次调用内分页，管道游标仍是 ID 水位线）。`x_twitter.py` 改为按能力路由：search/list/authors `twittercli→bird→opencli`（`auto`/`twittercli` 同链），Article `twittercli→kaze site_run twitter article→opencli`（`kaze.py` 抽出 `_call_site` 并新增 `fetch_article`）；`utils/backend_health.py` 提供每轮 `PREFLIGHT twittercli=… bird=… kaze=…` 一行、失败按 30s→1m→2m→5m 退避且每小时最多一条、状态翻转必写；每条入库数据 `raw_json.via` 记录命中通道。
- **验证**：新增 `test_twittercli_adapter.py` 12 项（用真实样本 fixtures 断言字段映射、分页、三类错误、降级与降噪）。真实跑两轮（隔离库）：`FINAGENT_X_BACKEND=twittercli` → `PREFLIGHT twittercli=ok bird=ok kaze=ok`，x-list `fetched=200 inserted=200 signals=200`、x-search `fetched=10 inserted=10 signals=10`，`raw_json.via` 全为 `twittercli`；把二进制指到不存在路径 → `PREFLIGHT twittercli=down bird=ok kaze=ok`，x-list/x-search 全部 `via=bird` 且 run 成功（降级不中断）。连续 3 次制造 twittercli 失败只写 1 条 WARN（streak=3）。`lock update --write` 整体重算后 `lock check` ok:true；`tests/skill_harness` 66 项全绿；v3 测试 117 项仅 3 项 `test_prefilter_gate` 失败——在 `origin/main` 干净 worktree 上同一命令同样 7 项 3 失败（fixtures 硬编码 `created_at 2026-11-28` 撞 `julianday('now','-2 days')`），属既有失败、与本 PR 无关。
- **限制**（已同步写进 SKILL.md「已知限制（采集通道）」）：pipeline 没有 bookmarks/news 源，收藏与热榜的路由未接线；kaze 探针只做「launcher 存在且未关闭」的文件级判断（真实 MCP 调用会拉起 Electron 应用），故 `kaze=ok` 不代表 search 可用；`twitter feed` 未接入 timeline；Article 的 kaze 分支对纯长注返回的 `(Note Tweet)` 标题置空。
- **交付**：`skills-unified/01-investment/finagent-monitor/scripts/v3/finagent_monitor_v3/adapters/twittercli.py`、`adapters/x_twitter.py`、`adapters/x_runtime.py`、`utils/backend_health.py`、`config.py`、`pipeline.py`、`analysis/longform.py`、`scripts/finagent-monitor-v3.py`、`scripts/finagent-monitor-v3-scheduler.sh`、`scripts/ops/finagent-monitor-v3-ingest-only.sh`、`references/com.nexalpha.finagent-monitor.v3.plist`、`scripts/v3/tests/test_twittercli_adapter.py`（+fixtures）、`adapters/kaze.py`、`SKILL.md`、`control-plane/skills.lock.json`。

### feat(finagent-monitor): analyze 前置 System One 预筛（定时采集+判断筛选成链）

- **需求**：把「定时采集」与「判断筛选」串成自动工作流——每次 analyze 之前先用 System One 压缩近 N 天 pending，避免把 commentary/noise 送去评估。
- **实现**：`finagent-invest-analyze.sh` 在 analyzer 之前调用 `v3/ops/prefilter_gate.py --days ${FINAGENT_PREFILTER_DAYS:-2} --limit ${FINAGENT_PREFILTER_LIMIT:-200} --apply`；预筛**失败不阻断** analyze（只记 `PREFILTER_FAILED exit=…`）与 verify；成功记 `PREFILTER_DONE elapsed=… processed=… research=/commentary=/noise=/jev_ok=/flash_used=`。
- **验证**：wrapper 单测 7 项通过（新增「预筛先于 analyze」与「预筛失败不影响 analyze/verify」两条）；真实库试跑 `--limit 1` 返回 candidates 0（近 2 天已判完），耗时 0.13s。
- **限制**：预筛范围固定近 2 天，历史积压不动；阈值 jev 0.5 / flash 0.7；单次上限 200 条，超出的等下一轮。
- **交付**：`skills-unified/01-investment/finagent-monitor/scripts/finagent-invest-analyze.sh`、`scripts/tests/test_analyze_verify_wrapper.py`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### feat(finagent-monitor): pending 队列 System One 预筛（jev 主用 + flash 兜底）

- **需求**：1.8 万 pending 积压待分流；owner 定「低置信全保留」，且只处理近 2 天（历史积压不动）。
- **实现**：新增 `scripts/v3/ops/prefilter_gate.py`，只读 DB 取 `--days` 内 pending，调 System One 判 purpose；`research` 且置信≥0.5 放行、`commentary`/`noise` 且≥0.5 归档（写 `last_error` 原因）、**置信<0.5 一律保持 pending**；结果落 `prefilter_results`（含 `backend` 列）与 `prefilter_daily_state`。`--min-confidence` 下限锁死 0.5，不提供放宽开关。默认 dry-run，`--apply` 才写。
- **兜底**：System One 不可用（402/5xx/超时/解析失败）时自动降级到 `auto/qwen3.8-flash`（`/v1/chat/completions`，temperature 0，严格 JSON），**flash 阈值提高到 0.7**——实测 flash 自报置信度无区分度（模糊条目也报 0.60–0.82），沿用 0.5 会让「低置信保留」失效。
- **验证**：`pytest scripts/v3/tests/test_prefilter_gate.py` 7 项通过（分类规则、幂等、错误重试不改队列、dry-run 不写库、阈值不可放宽、flash 阈值、jev 失败自动降级）。真实库近 2 天 660 条实跑：单批 200 条约 116 秒，分类分布 research 119 / commentary 89 / noise 18（首批 226 条累计），误判率按本次抽样 12/12 与 jev 一致。
- **限制**：未接入定时调度（本次为一次性分流）；flash 兜底单条约 15 秒，显著慢于 jev 的毫秒级；`prefilter_results` 只记判定与原因，不改动原评估数据结构。
- **交付文件**：`skills-unified/01-investment/finagent-monitor/scripts/v3/ops/prefilter_gate.py`、`skills-unified/01-investment/finagent-monitor/scripts/v3/tests/test_prefilter_gate.py`、`CHANGELOG.md`。

### fix(harness): 补齐迁移技能的镜像与重算 lock 指纹
- 需求：`e44fc75` 迁入 investrag-workflow、daily-market-briefing、investrag-source-ingest 后，CI 的 5 项 harness 测试失败（`agent/global`、`agent/xiaoyuzhou-podcast` profile 哈希 mismatch、registry 哈希 mismatch、`skills/` 双轨镜像缺 3 条软链）。
- 实现：为三个技能补 `skills/<name>` → `../skills-unified/01-investment/<name>` 镜像软链；按最终文件集重跑 `scripts/skill_harness.py lock update --write` 重算全部 profile 与 registry 指纹。
- 验证：`lock check` 返回 ok；`python3 -m unittest discover -s tests` 52 项、0 failure（本地另有 6 项为调用方式导致的 import 错误，CI 不出现）。
- 限制：本次只修指纹与镜像，未改任何技能内容；`__pycache__` 仍未纳入忽略规则。
- 交付：`control-plane/skills.lock.json`、`skills/investrag-workflow`、`skills/daily-market-briefing`、`skills/investrag-source-ingest`、`CHANGELOG.md`。

### feat(finagent-monitor): analyze 后顺序运行信号核验
- 需求：将 `verify_signals.py` 接入现有 `com.nexalpha.finagent-invest-analyze` 调度，由 analyze 成功后顺序执行；失败跳过核验，核验异常不改变 analyze 成功的 job 结果。
- 实现：analyzer exit 0/2 均继续核验（exit 2 单列 `retry=N`），仅其他非零退出跳过；入口日志分开记录 `ANALYZE_DONE`、`VERIFY_DONE`、`VERIFY_FAILED` / `VERIFY_TIMEOUT`；核验单次 Kaze 调用限时 60 秒、整段限时 30 分钟并终止超时子进程；日志包含核验四档分布。未改 plist、调度时间、数据库结构或凭据配置。
- 验证：隔离 wrapper 测试 5 项、信号核验单测 5 项通过；生产库手工实跑 analyzer 224 秒（`retry=8`）+ verify 84 秒（共 308 秒），核验 100 条分布为 `verified_primary=0`、`verified_secondary=26`、`corroborated=2`、`unverified=72`；此前 100 条均为 `unverified`，本轮新增 secondary 26 条、corroborated 2 条。唯一键重复数 0；总 evidence 从 148 增至 175。
- 限制：核验源暂为 X 收藏及 EchoPai 研报，非官方公告源；21:30 调度间隔 4 小时，手工总耗时约 5 分钟。
- 交付：`skills-unified/01-investment/finagent-monitor/scripts/finagent-invest-analyze.sh`、`scripts/v3/ops/verify_signals.py`、`scripts/tests/test_analyze_verify_wrapper.py`。

### fix(finagent-monitor): 指定研究队列事件
- 需求：只处理明确指定的原始事件，避免触及其他队列项。
- 实现：增加 `--only-ids`；仅查询现有待处理队列，不入队、不重新打开其他项目。
- 验证：隔离数据库覆盖指定 ID、预览和持久模式，技能脚本测试 21 项通过。
- 限制：调用者负责确定 ID 范围；单次最多 100 个。
- 交付：`scripts/fact_signal_invest_analyzer.py`、`scripts/tests/test_research_ingest.py`。

### fix(finagent-monitor): 核验坏卡缺口与模型不可用标记
- 需求：坏 frontmatter 不阻断其他卡片核验；模型失败与内容拒绝分开。
- 实现：verify 记录无法解析的路径、错误和受影响候选并保守保留 T3；模型不可用保持 pending 并标记 `model_unavailable`，purpose 枚举允许一次纠正，成功和 HTTP 错误响应写私有轮转日志。
- 验证：隔离测试覆盖损坏卡与有效卡共存、模型失败待审、purpose 纠正和日志权限；技能脚本测试 20 项通过，按最终文件重生成 registry 锁。
- 限制：跳过坏卡导致身份覆盖不完整；不得将其视为无相关知识或已核实事实。响应日志可能包含私有研究文本。
- 交付：`skills-unified/01-investment/finagent-monitor/README.md`、`scripts/investrag_workflow_bridge.py`、`scripts/v3/finagent_monitor_v3/analysis/content.py`、`scripts/v3/finagent_monitor_v3/analysis/llm_client.py`、`scripts/tests/test_research_ingest.py`。

### fix(finagent-monitor): 研究边界采用持久 UUID
- 需求：设备号跨重启变化时，固定边界仍能识别数据库并拒绝 ID 回退。
- 实现：数据库 UUID、SQLite user_version 与最大 ID 校验，旧边界迁移保留原边界并记审计。
- 验证：隔离数据库覆盖文件替换、UUID 不符、最大 ID 回退、旧格式迁移与队列边界；同步修复主干已有的 registry 哈希漂移以通过 CI。
- 限制：旧边界首次迁移无法独立证明同库；数据库克隆会复制 UUID，迁移前须人工核验并备份。
- 交付：`skills-unified/01-investment/finagent-monitor/README.md`、`scripts/fact_signal_invest_analyzer.py`、`scripts/tests/test_research_ingest.py`。

### feat(finagent-monitor): 信号核验与证据回写环节（#171）
- 需求：为 `content_assessments` 补齐基于 X 收藏推文与机构研报的外部证据核验环节，按四档分级回写，使 `signal_funnel` Top 反映真实核验命中。
- 实现：新增 `signal_evidence` 表（`(source, source_id)` 唯一键）、`verification.py` 抽取/匹配/分级/回写/90 天过期回落逻辑，以及 `ops/verify_signals.py`（对接 Kaze `twitter/bookmarks` 与 EchoPai 研报接口）。
- 验证：离线单测 5 项全绿（含幂等写回、两作者仅 `corroborated`、90 天过期回落、官方链接 `verified_primary`、缺失机构/全文不升格）；真实库 1461 条实测回写：`verified_primary=0`、`verified_secondary=341`、`corroborated=205`、`unverified=915`，其中 `accepted & verified_secondary=8`。
- 限制：近 7 天 `content_assessments` 无新增已评估行，默认 7 天漏斗 Top 仍为 0（35 天窗口 Top 为 5）；跨仓 `signal_funnel` Top 门槛收紧另在 ClawdInvestment 配套 PR 处理。
- 交付：`skills-unified/01-investment/finagent-monitor/scripts/v3/{finagent_monitor_v3/analysis/verification.py,finagent_monitor_v3/storage/schema.py,ops/verify_signals.py,tests/test_signal_verification.py}`。

### fix(finagent-monitor): 定时研究评估只处理新采集数据
- 需求：恢复评估调度时隔离历史积压，保留研究质量门槛。
- 实现：固定数据库 raw event ID 边界，约束入队、重开、选择与预览；新事件可跨次重试，定时入口不自动推送。
- 验证：隔离数据库队列测试覆盖固定边界、历史隔离及新事件重试。
- 限制：首次启动以前的事件不自动补评，数据库替换需人工核对；事实核验仍需独立环节。
- 交付：`skills-unified/01-investment/finagent-monitor/README.md`、`scripts/fact_signal_invest_analyzer.py`、`scripts/finagent-invest-analyze.sh`、`scripts/tests/test_research_ingest.py`。

### feat(finagent-monitor): Kaze 列表采集通道（#168）
- 需求：恢复定时 X 列表采集，默认不依赖 Chrome Cookie，保留显式 opencli 回退。
- 实现：通过 Kaze MCP `twitter/list-tweets` 读取列表，复用现有来源与数据库唯一键；空结果和错误分类返回失败，记录回退选择；修复中文标点紧邻 URL 导致解析异常和正文截断。
- 验证：隔离数据库与模拟 MCP 的 CLI 测试覆盖通道选择、重复采集、空结果和错误分类；完整结果见 PR。
- 限制：登录后真实隔离采集可用，相隔 1800 秒的周期仍待验证；采集窗口由列表抓取上限决定，既有死信不会自动重放。改动位于 `skills-unified/01-investment/finagent-monitor/`。

### fix(portfolio-sync): MCP 空持仓误判与时效告警（#164）
- 需求：避免上游错误空快照覆盖真实持仓，同时允许有清仓成交和首次无基线的情况。
- 实现：持仓与流水逐标的核对，异常整次暂存隔离并输出私有诊断；保留 lastSyncTime 和过期告警；记录 MCP 与浏览器参数差异及降级流程。涉及 `skills-unified/01-investment/portfolio-sync/{scripts,tests,references}` 和 `control-plane/skills.lock.json`。
- 验证：技能离线套件 116 项通过；MCP 定向套件 23 项通过；registry validate 通过。
- 限制：官方 MCP 服务端不在本仓，路由参数映射未证实；时效阈值未覆盖节假日，流水覆盖和完整性仍依赖上游。

### feat(to-ontology): P0 只读语义底座契约、跨本体索引、持仓穿透与纯度分桶矩阵（[#155](https://github.com/modeyang/modeSkills/issues/155) / [PR #163](https://github.com/modeyang/modeSkills/pull/163)）
- 需求：围绕 [Spec #155](https://github.com/modeyang/modeSkills/issues/155) 与 [ADR-0001](docs/adr/0001-to-ontology-readonly-contracts.md)，在不破坏 `to-ontology` 低频静态语义底座红线（零网络、零外部数据库直连、零私人持仓写盘、非投资建议）的前提下，打通证券标识与节点类型 Schema、三层纯度硬分桶对比、多本体联合加载反查、标准监控清单契约与无状态脱敏持仓穿透。
- 实现：
  - 领域术语与架构决策：新增 `skills-unified/01-investment/to-ontology/GLOSSARY.md` 与 `docs/adr/0001-to-ontology-readonly-contracts.md`。
  - Schema 与覆盖审计（[#156](https://github.com/modeyang/modeSkills/issues/156)）：节点支持可选 `node_kind`（`supply`/`sink`/`external`/`bridge`，缺省 `supply`），`coverage --json` 自动从 `unmappedNodes` 排除 `sink`/`bridge` 并将未映射 `external` 单列至 `externalUnmappedNodes`；公司卡向后兼容新增可选 `market`（含 `PRIVATE` 允许省略 `ticker`）与多地上市 `listings`（禁止重复 `(market, normalized_ticker)`）。
  - 三层硬隔离纯度对比与离线 HTML 矩阵（[#157](https://github.com/modeyang/modeSkills/issues/157)、[#159](https://github.com/modeyang/modeSkills/issues/159)）：新增 `ontology/purity.py`，`query --node <id> --pure-plays [--include-adjacent] [--json]` 与 `build` 生成的单文件离线 HTML（`GRAPH_DATA.nodePurityTiers` + `assets/explorer.js` 11 列三层表格及「仅看直接业务 / 含相邻」开关）共享 100% 一致的 `tier_1_verified_quantified` / `tier_2_unverified_estimated` / `tier_3_unquantified_or_disputed` 硬隔离分桶逻辑，Tier 3 固定按 `company_id`/`business_id` 升序且不参与纯度排序。
  - 多本体加载器、证券索引与 `lookup`（[#158](https://github.com/modeyang/modeSkills/issues/158)）：新增 `ontology/targets.py`、`ontology/securities.py`、`ontology/lookup.py`，统一支持 `--ontology`、`--investrag-root` + `--registry`、`--manifest`（相对路径防越界）、默认 fail-fast 与 `--skip-invalid` + `skipped_ontologies`；支持 A 股/港股/美股与多地 `listings` 确定性归一，裸码跨市场冲突显式返回 `ambiguous` + `candidates`，`--query` 支持 `PRIVATE` 实体，`legacy_only` 卡强制标注 `legacy: true` 与 `verification_status: "unverified"`。
  - 标准监控清单契约 `watchlist`（[#160](https://github.com/modeyang/modeSkills/issues/160)）：新增 `ontology/watchlist.py`，导出 `schema_version: 1` 只读 JSON，支持 `--node`/`--segment`/`--facet`/`--thesis`/`--market`/`--role`/`--include-external` 组合筛选，自动排除 `sink`/`bridge`、将 `external` 独立于 `external_items`，提供 `by_node`/`by_thesis` 反向索引、非投资建议声明与零宿主路径保证。
  - 无状态脱敏持仓穿透 `xray`（[#161](https://github.com/modeyang/modeSkills/issues/161)）：新增 `ontology/xray.py`，支持脱敏权重 JSON 与 `portfolio-sync` 管道输入（`--input -`），内存中执行白名单投影并静默丢弃且严禁回显 `account_id`/`name`/`quantity`/`cost`/`price`/`value`/`total_market_value`、零磁盘写入；输出 `weight_basis`、互斥可加总 `coverage`（`Portfolio Coverage`）、6 维 `non_additive: true` `Max Blast Radius`（`by_ontology`/`by_segment`/`by_node`/`by_global_alignment`/`by_customer_anchor`/`by_facet` + 可选 `revenue_weighted_exposure`、`adjacent_reference`）与扫描 `substitute_for` 边的 `substitution_risks` 替代风险雷达。
  - 文档与治理同步（[#162](https://github.com/modeyang/modeSkills/issues/162)）：同步更新 `SKILL.md`、`README.md`、`LIMITATIONS.md`、`references/{method,visualization,acceptance}.md`、技能与根级 `CHANGELOG.md`，清理过时的“独立 facet 筛选未实现”及旧版 `--pure-plays`/`node_kind` 描述，并同步更新 `control-plane/skills.lock.json`。
- 验证：
  - `to-ontology` 全量单元测试（`uv run --with pyyaml python -m unittest discover -s tests -v`）：**251 passed（2 skipped，系可选依赖 `networkx` 未安装）**，含全部 P0 CLI/隐私/浏览器矩阵断言与防漂移/发布包测试。
  - 发布包自检（`uv run --with pyyaml python scripts/acceptance.py`）：**0 failure(s)**（全文档存在、零宿主绝对路径、四套示例校验/覆盖键集/构建/安全转义/免责声明全部通过）。
  - 仓级治理检查：`python3 deploy_skills.py`（dry-run 计划通过、零写入）、`python3 scripts/skill_harness.py registry validate`（0 error / 0 warning）、`python3 scripts/skill_harness.py lock check`（`diff_count: 0`, `ok: true`）、`python3 scripts/skill_harness.py profile resolve project/modeskills`（`total_tokens: 7540 / 8000`, `ok: true`）。
  - `tests/skill_harness`：64/65 通过（`test_to_ontology_registration.py` 6 项全绿）；唯一 1 项失败为 `test_agent_contract_architect_registration.py::test_profiles_and_lock_consistency`（系 `main` 既有问题：`b6900aa` 在 `deploy_skills.py` stdout 增加 deprecation banner 导致该测试 `raw_decode` 在第 0 字符解析 JSON 失败，与 `to-ontology` 无关）。
- 限制：P0 仅为静态语义底座，不含实时行情、外部信号叠加（`build --overlay` 属 P1+）或直连私有数据库；`xray` 依赖调用方权重或管道输入（市值归一化仅含股票不含现金/衍生品），`Max Blast Radius` 恒为 `non_additive: true` 不可跨桶加总；Tier 3 未量化/争议/过期/遗留记录硬隔离且不参与纯度排序；替代风险雷达仅扫描已建模的 `substitute_for` 边，`tipping_point` 缺失时标 `null` 不作预测。
- 交付：关闭 [#156](https://github.com/modeyang/modeSkills/issues/156)–[#162](https://github.com/modeyang/modeSkills/issues/162)，关联 [#155](https://github.com/modeyang/modeSkills/issues/155) 与 [PR #163](https://github.com/modeyang/modeSkills/pull/163)；改动涵盖 `skills-unified/01-investment/to-ontology/{ontology,assets,tests,references,SKILL.md,README.md,LIMITATIONS.md,GLOSSARY.md,CHANGELOG.md}`、`docs/adr/0001-to-ontology-readonly-contracts.md`、`control-plane/skills.lock.json` 与根 `CHANGELOG.md`。
### douyin-monitor — HTTP / bsk 失败时通过 ego-browser 尽力采集可见作品
- **需求与实现**：Argus 拒绝 HTTP、bsk 浏览器签名通道不可用或未配置 Cookie 时，`auto` 模式追加 ego-browser 可见作品兜底；通过页面作品链接获取视频 ID，再调用现有解析器校验作者 ID 和发布时间，过滤图文链接与无法验证的视频。浏览器结果标为 `partial`，列明覆盖未核实；保留已采集视频用于检查和入库，但不更新“最新作品”检查点，避免把部分页面视为完整扫描。monitor 汇总增加单独的 `partial` 计数。
- **验证**：新增隔离测试覆盖浏览器结果 ID 去重、畸形 ID、数据校验、AUTO fallback 和 partial 不推进水位；技能全量 pytest 结果记录在最终交付说明。曾用真实 ego-browser 观察铭海阅读作品页（页面标示 110，能读取 71 个视频链接），但本次代码集成真实运行遇到本机浏览器代理连接失败，故没有端到端通过验收。
- **限制**：只采集当前 DOM 已渲染的作品；不滚动，无法证明分页完整，也不覆盖图文。页面登录、DOM 改版、浏览器控制服务及系统代理均可能使 fallback 失败；解析器逐条校验增加时延。自动扫描只有在可用 ego-browser 环境中执行时才会触发兜底。
- **交付**：`skills-unified/02-content-extraction/douyin-monitor/scripts/{ego_browser.py,douyin_client.py,monitor_service.py,models.py,cli.py}`、测试、`SKILL.md`、README/runbook。

### feat(a-share-auction-analysis): 持仓多维竞价与观察池、指数首报优化（#148）
- 需求：#148 规格要求首报卡片先给市场背景与持仓风险，指数简明且分口径、持仓逐只给多维竞价事实、观察池按用途呈现，缺数明确 `N/A`，完整证据留在底稿。
- 实现：`datasource` 新增 `index snapshot` 裁剪腿（`level/reference_close/pct`，禁止连续竞价字段）；`metrics` 新增 `indices_context`、`threshold_distance`、`watchlist_groups`、共用 `units` 只读核验；`holdings` 输出逐只 `items`、来源/发布时点与 `mismatch`；`universe` 只在 watchlist 显式提供时读取 `threshold/direction/condition`，不解析自由文本；`render` 卡片重排为预判 → 指数 → 持仓 → 观察池 → 09:35 复核点 → 缺口，底稿保留全部明细，卡片对绝对路径脱敏并给详情入口说明；契约升至 2.3（`schema_version` 仍 2，全部为向后兼容新键）。
- 验证：技能离线单测 219 项全绿；新增 2026-11-20 已授权竞价/指数快照离线回放（`tests/fixtures/replay_20261120/`）断言产物、卡片与缺口一致；`render.py --validate` 对 2.2 旧产物仍通过。
- 限制：真实交易日 09:26 网络延迟与飞书真实群渲染未实测；`auction_yesterday_ratio_pct` 缺供应商口径证据，保持 `N/A`；指数观测时间依赖供应商声明，未声明时仍为未知。
- 交付：关闭 #149–#153，关联 #148；改动集中在 `skills-unified/01-investment/a-share-auction-analysis/{scripts,tests,SKILL.md,OUTPUT_CONTRACT.md,CHANGELOG.md}`。

## Unreleased

### portfolio-sync — 配置 Pi Chat 与 Antigravity (AGY) 发现
- **需求与实现**：修复 AGY 无法发现 `portfolio-sync`：Pi 已通过 `~/.agents/skills` 的有效链接发现该技能；Harness 新增 `agy-user` 目标，部署到 AGY 官方全局目录 `~/.gemini/config/skills`，沿用 `agent/global` profile 与软链接策略。该 profile 中的现有技能若已指向相同源码会保持不变，只新增缺失链接；遇到路径冲突则拒绝部署、不覆盖。
- **验证**：`python3 scripts/skill_harness.py deploy plan --target agy-user` 无冲突，`deploy apply --target agy-user --execute` 成功建立 9 个软链接；`~/.gemini/config/skills/portfolio-sync` 与 Pi 的 `~/.agents/skills/portfolio-sync` 均解析到同一 canonical 目录且 `SKILL.md` 可读。`registry validate` 0 error / 0 warning；新增配置测试与 `test_deploy.py` 5 项通过。全量 `tests/skill_harness` 66 项中 4 项失败，均为工作区既有未提交技能内容导致的 `lock_check` 哈希漂移（改动前同样存在 4 项），本次未重建 lockfile 以免固化他人未提交改动。`/skills` 的 AGY 会话内端到端面板验证未完成，已按 AGY 官方文档与二进制内技能路径字符串核对全局目录。
- **限制**：目标针对本机 Antigravity/AGY 全局配置目录 `~/.gemini/config/skills`；已打开的聊天会话可能需要执行 `/skills reload` 或新建会话才能刷新技能列表。Harness 的 `agent/global` 会同时安装该 profile 中的其他 8 个技能，这是现有全局 profile 的整体行为；若只需 `portfolio-sync`，可另建窄 profile，但会增加 lockfile 条目。
- **交付文件**：`control-plane/deployments.json`、`tests/skill_harness/test_deploy.py`、`CHANGELOG.md`。

### fix(a-share-auction-analysis): 投递截止/并发、预算降级、盘前交接消费与观察池发布证据（PR #147 审查修复）
- 需求：对 PR #147 的独立 code review 发现 2 个 blocker 与 4 个 major——发送前未重查 09:30 截止、回执查重与发送无锁、基准/梯队等待无预算、盘前交接生成与消费未接通、无观察池/终态全缺时静默退出、仅 `created_at` 被当作发布证据，以及 `fetch_ms` 采样错位。
- 实现：`deliver()` 在查重后、调用 CLI 前按北京时间重查截止（目标日必须为当日且严格早于 09:30，否则 `skipped`+`past-deadline`），并用回执目录文件锁串行化查重→发送→回读→回执；`auction_engine` 基准/梯队改为后台并发 + `await_bounded` 预算限时降级，`fetch_ms` 在取数完成后采样；`premarket.prepare(..., source=...)` / CLI `--prefetch` 预取前一日基准与梯队存入交接，引擎按日期校验复用、过期重取；无观察池或终态 0 条时写本地 `diagnostic.json`（`delivery: disabled`，不发送、不出 `auction.json`），失败信封附 `gaps`；`universe.py` 要求 `published_at`/`frozen_at` 作为可证明发布时点，同日并列最新时点拒绝并列出冲突。
- 验证：`PYTHONPATH=.:../scripts python3 -m unittest discover -s tests -p 'test_*.py'` → 191 passed（原 176 + 新增 15）；`python3 -m unittest discover -s tests/skill_harness -p 'test_*.py'` → 65 passed；`registry validate`、`lock check`（锁已用 `lock update --write` 重生成）通过；`git diff --check` 通过。
- CI：SKILL.md 压缩并把盘前准备细节移入 `references/premarket.md`，使 `agent/xiaoyuzhou-podcast` 回到 8000 token 预算（7999）；该 profile 仅剩 1 token 余量，属既有结构性问题（父 profile 预算不随扩展增长），建议另开 issue 规范每人设 profile 预算。
- 限制：旧观察池若只写 `created_at`/`updated_at` 会被拒绝，需生产者补 `published_at`/`frozen_at`；`--prefetch` 的真实网络延迟、`observed_at` 恒为 `null`、飞书卡片 30KB 真实群渲染与 #146 真实交易日运行仍未实测；`skill_harness.py lock check` 的 `profile_budget_exceeded` 为 `main` 既有问题，本 PR 未改。
- 交付：`scripts/{auction_engine,deliver,premarket,universe}.py`、`OUTPUT_CONTRACT.md`、`SKILL.md`、技能 `CHANGELOG.md`、`tests/`。

### feat(a-share-auction-analysis): 分段时效观测与文档同步 (#146)
- 需求：#139 要求能定位 09:26 首报各环节耗时，并在真实交易日复核；超预算须如实标注而非掩盖。
- 实现：`timing` 新增 `stages`（`fetch_ms`/`render_ms`/`delivery_ms`），未投递该段为 `null` 而非 0；契约升至 2.2（向后兼容新增键，`schema_version` 仍为 2），校验器接受 `stages` 为对象或 `null`。
- 验证：新增分段耗时与超预算用例，全量 176 项通过；`skill_harness.py registry validate` 通过。
- 限制：**真实交易日只读运行尚未执行**，因此没有真实网络延迟样本；`lock check` 在未改动的 `main` 上即报 `profile_budget_exceeded`（10 个候选、8222 > 8000 token），属既有问题，本次未修。
- 交付：`scripts/auction_engine.py`、`scripts/render.py`、`OUTPUT_CONTRACT.md`、测试与变更记录。

### feat(a-share-auction-analysis): 盘前交接输入 (#141)
- 需求与实现：生成可跨进程复用的私有盘前交接，记录复盘、早报、观察池的来源哈希、时点、目标日及缺口；竞价引擎将交接缺口并入报告。
- 验证：技能离线单测覆盖完整、缺失、过期、版本冲突、新进程复用、隐私和引擎降级；全量结果见技能交付。
- 限制：来源主题和代码由使用者整理，新鲜度依据声明的目标日，未接入真实来源或验证实际定时运行。

### feat(a-share-auction-analysis): 契约 2.0 拆分五个时点并封住越窗发送 (#140)
- 需求：#139 规格要求把“响应组装时间”与“市场观测时间”分开，且 09:30 之后不得再出首报或补推缺口。
- 实现：`auction.json` 新增 `observed_at`（供应商未提供时为 null）、`assembled_at`、`artifact_ready_at`、`send_requested_at`、`server_confirmed_at`、`degraded_cause`、`report_kind`；删除语义含混的 `as_of`。09:30 改为严格截止（恰好 09:30 即越窗）。`deliver()` 在调用任何 CLI 前拒绝诊断产物，记 `skipped` + `past-deadline`。幂等摘要排除单次运行记账字段。
- 验证：`tests/test_timing_contract.py` 新增 6 项（09:30:53 组装回放零发送、观测时间不回填、09:29:59/09:30:00/09:30:01 边界、就绪越窗阻止发送、校验器重算、投递前拒绝）；既有 135 项单测全绿。
- 限制：观测时间取决于供应商是否提供，当前实际为 null；真实网络端到端耗时未测。
- 交付：`scripts/render.py`、`scripts/auction_engine.py`、`scripts/deliver.py`、`scripts/datasource.py`、`OUTPUT_CONTRACT.md`、`SKILL.md`、`tests/`。

# 项目变更记录

本文件记录技能功能的需求、实现及验证状态，便于从项目层追踪变更。详细设计和操作说明以对应 Issue、技能 `SKILL.md` 与技能目录内的变更记录为准；历史记录从本文件建立时开始维护，不代表此前变更的完整清单。

## 未发布

### investrag-workflow — 正式 Signal 历史回放 backtest（方案 B，Orca item 81 换源）

- **需求与实现**：master 审 #197 后判定换源，对全库正式 Signal 做历史回放。新增 `scripts/signal_replay.py`（collect/report 两段式）：只读扫描 signals 顶层 426 条，`push_gate.build_signal_context` 解析 + 只读扩展兜底（ticker/stock/stock_code/company/stocks 梯队/嵌套列表/名称_代码键/损坏 frontmatter 重建）；按 signal_date 以当日 15:10 已归档身份回放 `evaluate_push_gates`（强制 dry_run + collect_all，复用 #197 已认可骨架），同一批已收盘快照按 v1.2 旧规则（gray_vr_chg_le=5）与 v1 新规则（null）双判并逐条对照。腾讯日 K qfq 口径（缺失回退 day 逐行标注），除权日 FH 信息单列 ex_dividend 标记；周末/节假日信号回退前一交易日 bar；停牌/扩窗后仍缺窗口/非A股序列分类单列，不可判定不入三态。评级<B+ 单列 rating_below_threshold 不评价。限速 0.35–0.8s + 进程内/磁盘缓存 + 同接口备用域名回退（腾讯 WAF 间歇 501），断点续跑按 signal_id+内容指纹去重。
- **验证**：harness 81 项全绿（新增 11 项：零外发 mock 断言+调用计数、零 frontmatter/生产日志写入、哈希前后全等、v1.2 差异表、20cm (5,7] 取证、停牌/窗外/周末回退分类、断点续跑、限速、备用域名回退、损坏 frontmatter 只读重建）。全量真实回放：426 条 → 解析成功 210 → 可判定 185（reacting 68 / gray 21 / unreacted 96；10cm 31 / 20cm 45 / mixed 109）；v1.2 vs v1 信号级/标的级差异均 0 条，20cm (5,7] 44 条样本仅 1 条 vr>2 且两版同判 reacting，修复真实命中 0 条（逐条取证表见报告 §3.3）。10 条随机抽验（seed=20261203）114 个指标独立复算 0 不一致。signals 全目录 10132 文件前后 SHA-256 全等；飞书调用 0。
- **限制**：不可判定 11 条（缺日期 6、韩股/北交所无腾讯序列 3、新股窗外 1、停牌 1）；评级未准入 14 条单列。腾讯 WAF 间歇限流需多轮续跑，报告含运行记录。
- **master 审后补充（不改判定逻辑）**：①覆盖率结论置顶正文——185/426=43%，闸门对现存正式 Signal 只能管到 43%，另一半解析不出代码级标的，是比快速班零流量更根本的限制；②day（不复权回退）35 行单列说明（§5.1）：阈值边缘（chg 距 7%/12% ±1% 或 vr 距 2.0 ±0.2）**0 条**，取证余量 chg 最小距离 1.8228%、vr 最小距离 0.3344，day 回退不影响任何判定；新增覆盖率/day 边缘离线测试 1 项。
- **交付**：`investrag-workflow/scripts/signal_replay.py`、`tests/harness/test_signal_replay.py`、`docs/replay/SIGNAL_REPLAY_REPORT_20261203.md`（完整统计口径+分布+diff 表+抽验明细+零写入证据）、`docs/replay/signal_replay_report_20261203.json`、`docs/replay/signals_sha256_evidence_20261203.json`、`docs/replay/collect_summary_20261203.json`；`push_gate.py` 仅移植 #197 已认可的 collect_all/DecisionLogger.entry 骨架（默认行为不变）。

### sites — 同步 Kaze 浏览器站点画像（cls.cn、xueqiu.com）

- **需求与实现**：用户要求把 Kaze 浏览器里各站点的 `site.md` 同步进本仓。Kaze 画像位于 `~/Library/Application Support/Kite/agent/workspace/*.site.md`，实测共 6 份：`cls`、`iwencai`、`robo`、x.com（两份同内容）、`xueqiu`。其中 `x.com`、`iwencai.com` 与仓内既有版逐字一致，`robo.datayes.com` 仓内为更晚整理的精简画像，均不改动；本次新增 `sites/cls.cn/site.md` 与 `sites/xueqiu.com/site.md`，按 `sites/README.md` 的 profile 结构（frontmatter + `## Overview` / `Page map` / `How to` / `Endpoints` / `Where the data is` / `Pitfalls`，逐行标注 `(✓ 2026-11-16)`）重写，保留全部端点、参数契约、签名算法与踩坑项。同步时按仓规脱敏：删除 Kaze 原文中的登录账号名，`Cookie` 示例里被替换为占位符的 cookie 名统一还原为公开的 `xq_a_token`，不写入任何令牌、账户 ID 或用户数据。`sites/README.md` 画像表补两行。另按仓规将 `sites/x.com/site.md` 请求头示例里的 X Web 客户端公开静态 Bearer 常量换成 `{web_bearer}` 占位，并注明从浏览器 Network 面板的 GraphQL 请求头读取；该常量本就全网公开，属占位整理而非泄露修复。
- **验证**：`grep -rn "SECRET\|modeyangg" sites/` 无命中；两份新画像逐行对照 Kaze 原文核对端点与参数，未新增未经验证的事实（只做格式归并与同一事实的合并复述）。未运行站点实测，日期沿用 Kaze 原文的 2026-11-16 核验时间。
- **限制**：`cls_telegraph.js` 脚本仍在 Kaze 工作区，未复制入仓；`xueqiu` 的免登录 token 引导只保留逻辑说明，不含可直接运行的凭据。Kaze 工作区里只有这 6 个站点画像，`tzzb.10jqka.com.cn` 早已单独入库且 Kaze 侧无新版本。
- **交付文件**：`sites/cls.cn/site.md`、`sites/xueqiu.com/site.md`、`sites/iwencai.com/site.md`、`sites/robo.datayes.com/site.md`、`sites/x.com/site.md`、`sites/README.md`、`CHANGELOG.md`。

### agent-archive — 接入 Antigravity (`agy` CLI) 与 Gemini macOS app 采集

- **需求与实现**：用户要求该技能在既有 MemHub / Pi / Codex / Workbuddy / Qoder / Grok Bot 之外，增加对 `agy`（Antigravity CLI）与 Gemini app 的对话内容收集。新增 `scripts/agent_archive/gemini_clients.py`，含两个适配器并复用既有 manifest / checksum / 脱敏管线。①`AntigravityAdapter`：默认根 `~/.gemini/antigravity-cli`（同一目录结构也适用于 `~/.gemini/antigravity`、`~/.gemini/antigravity-ide`），按 `conversations/*.db` 只读打开每个会话库，把 `steps.step_payload` 的 protobuf 按已知字段解码成记录——用户提问（field 19/2）、助手回复与思维过程（field 20/1、20/3）、助手工具调用（20/7）、工具执行步骤（body 4/2、4/3）、子代理消息（field 114/2/10/1）；时间取 body field 1（秒+纳秒），项目名取 `conversation_summaries.db` 的 `workspace_uris` 末级目录。无法解码或无时间戳的步骤计入 `unrecognized_steps` / `unassignable_timestamp_count` 并写入 `coverage.gaps`，上游改字段时表现为缺口而不是静默丢内容。②`GeminiAppAdapter`：默认根 `~/Library/Caches/com.google.GeminiMacOS`，`Gemini/*/ChatInfo2.store` 的正文列 `ZENCRYPTEDPROTOBYTES` 为密文（4 字节魔数 + nonce + 密文，本地无密钥），因此只统计落在当日窗口的会话数与消息数，**不导出任何记录**，并在 gaps 中明写「正文加密、仅统计元数据」。CLI 侧新增 `--native-root agy=PATH`、`--native-root gemini-app=PATH`，二者与既有默认根一起参与裸跑，且被排除在 JSONL walker 之外（顺带消掉此前把 grokbot 目录再扫一遍产生的重复 `native_grokbot` 行）；`writer.py` 的 native 覆盖表补充 `unrecognized_steps` / `unreadable_conversations` / `messages_in_window` / `encrypted_message_bodies` 等计数列。
- **验证**：`uv run --with pytest pytest tests -q` → **42 passed**（新增 `tests/test_gemini_clients.py` 6 项（36 项既有测试无回归）：边界时刻、角色与思维/工具文本、Bearer 脱敏、不可解码步骤缺口、无正文的助手工具调用、缺失目录缺口、Gemini app 元数据与加密缺口）。真实数据（本机）：全量 35 个会话库 174 个步骤解出 user 13 / assistant 86 / tool 70 / agent_message 5，仅 2 个状态步骤（type 98、23）无正文；`--date 2026-11-13` 实跑写入 73 条记录 / 5 个会话，产物可读（用户原始提问、助手长回复、工具名与参数均在）。Gemini app 当日窗口统计到 11 个会话 / 29 条消息、35 条密文，导出 0 条并按设计报缺口。`--verify-checksums` 与 `ruff check` 通过。本改动新增技能目录文件会改变技能内容树，因此按合并后的内容树重建 `control-plane/skills.lock.json`：`lock check` diff_count 0，`registry validate` 0 error / 0 warning，`profile resolve project/modeskills` 通过，`tests/skill_harness` 65 项通过。
- **限制**：Antigravity 侧字段号来自本机样本逆向（未拿到官方 proto），上游改结构会让 `unrecognized_steps` 升高，需按缺口复核解码器；只读 `conversations/*.db` 与 `conversation_summaries.db`，未使用 `history.jsonl`（与 steps 重复）与 `brain/` 产物。Gemini app 正文在本地不可恢复，需在客户端内导出才能归档。本机两个 cron 任务（`agent-archive-daily-yesterday`、`daily-archive-retro-guard-verified`）的命令已加上两个新根路径，但属主机运行态、不入库；下一次定时运行尚未观测。
- **交付文件**：`skills-unified/03-agent-framework/agent-archive/scripts/agent_archive/gemini_clients.py`、`scripts/agent_archive/cli.py`、`scripts/agent_archive/native_adapter.py`、`scripts/agent_archive/writer.py`、`tests/test_gemini_clients.py`、`README.md`、`SKILL.md`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### to-ontology — 第二个真实主题示例：高速电互连产业本体（[规格 #133](https://github.com/modeyang/modeSkills/issues/133)）

- **需求与实现**：技能此前只有一个真实产业主题示例（PCB，按工序展开）。新增 `examples/high-speed-interconnect`：AI 服务器与数据中心高速电互连（背板连接器 / 飞线跳线 / 大 I-O）的未核验结构草图，5 环节 / 18 节点 / 18 条低置信度关系 / 4 族正交 facet（`form:` / `arch:` / `rate:` / `medium:`）。节点粒度改按**可竞争交付物**展开，与 PCB 示例的工序展开形成对照，便于验证“节点粒度不能从现成分层拷来”。一条 `substitute_for` 边（飞线跳线 → 背板连接器）故意不填 `tipping_point`，让 `coverage.missingTippingPoints` 显式报出可见缺口；概念卡包含公司候选发现队列（华丰科技 688629.SH 为溯源起点，安费诺/泰科/中航光电/鼎通科技/博威合金等），逐条写角色、现状与入库前缺口，且**不写任何 exposure**。示例未改引擎、适配器、CLI 或渲染器代码。
- **验证**：新增 `tests/test_interconnect_example.py` 断言结构契约、覆盖缺口（18 个未映射节点、18/18 缺证、唯一替代缺口索引 11）与产物安全（无外部资源、无宿主路径、含免责声明）；`scripts/acceptance.py` 示例清单扩为四套。技能离线测试 215 项全绿，`acceptance.py` 0 failure。
- **限制**：该示例仍为结构草图（来源缺失、无公司卡），不可当作业务映射版或产业事实；发现队列中的真实公司名与代码仅为研究待办，不是归属主张；百节点以上渲染性能仍未测试。
- **交付文件**：`skills-unified/01-investment/to-ontology/examples/high-speed-interconnect/`、`tests/test_interconnect_example.py`、`scripts/acceptance.py`、`SKILL.md`、`README.md`、`ACCEPTANCE.md`、`DATA-NOTICE.md`、`LIMITATIONS.md`、`CHANGELOG.md`、`references/{acceptance,method,visualization}.md`、根 `CHANGELOG.md`。
### agent-archive — 接入 Antigravity (`agy` CLI) 与 Gemini macOS app 采集

- **需求与实现**：用户要求该技能在既有 MemHub / Pi / Codex / Workbuddy / Qoder / Grok Bot 之外，增加对 `agy`（Antigravity CLI）与 Gemini app 的对话内容收集。新增 `scripts/agent_archive/gemini_clients.py`，含两个适配器并复用既有 manifest / checksum / 脱敏管线。①`AntigravityAdapter`：默认根 `~/.gemini/antigravity-cli`（同一目录结构也适用于 `~/.gemini/antigravity`、`~/.gemini/antigravity-ide`），按 `conversations/*.db` 只读打开每个会话库，把 `steps.step_payload` 的 protobuf 按已知字段解码成记录——用户提问（field 19/2）、助手回复与思维过程（field 20/1、20/3）、助手工具调用（20/7）、工具执行步骤（body 4/2、4/3）、子代理消息（field 114/2/10/1）；时间取 body field 1（秒+纳秒），项目名取 `conversation_summaries.db` 的 `workspace_uris` 末级目录。无法解码或无时间戳的步骤计入 `unrecognized_steps` / `unassignable_timestamp_count` 并写入 `coverage.gaps`，上游改字段时表现为缺口而不是静默丢内容。②`GeminiAppAdapter`：默认根 `~/Library/Caches/com.google.GeminiMacOS`，`Gemini/*/ChatInfo2.store` 的正文列 `ZENCRYPTEDPROTOBYTES` 为密文（4 字节魔数 + nonce + 密文，本地无密钥），因此只统计落在当日窗口的会话数与消息数，**不导出任何记录**，并在 gaps 中明写「正文加密、仅统计元数据」。CLI 侧新增 `--native-root agy=PATH`、`--native-root gemini-app=PATH`，二者与既有默认根一起参与裸跑，且被排除在 JSONL walker 之外（顺带消掉此前把 grokbot 目录再扫一遍产生的重复 `native_grokbot` 行）；`writer.py` 的 native 覆盖表补充 `unrecognized_steps` / `unreadable_conversations` / `messages_in_window` / `encrypted_message_bodies` 等计数列。
- **验证**：`uv run --with pytest pytest tests -q` → **42 passed**（新增 `tests/test_gemini_clients.py` 6 项（36 项既有测试无回归）：边界时刻、角色与思维/工具文本、Bearer 脱敏、不可解码步骤缺口、无正文的助手工具调用、缺失目录缺口、Gemini app 元数据与加密缺口）。真实数据（本机）：全量 35 个会话库 174 个步骤解出 user 13 / assistant 86 / tool 70 / agent_message 5，仅 2 个状态步骤（type 98、23）无正文；`--date 2026-11-13` 实跑写入 73 条记录 / 5 个会话，产物可读（用户原始提问、助手长回复、工具名与参数均在）。Gemini app 当日窗口统计到 11 个会话 / 29 条消息、35 条密文，导出 0 条并按设计报缺口。`--verify-checksums` 与 `ruff check` 通过。
- **限制**：Antigravity 侧字段号来自本机样本逆向（未拿到官方 proto），上游改结构会让 `unrecognized_steps` 升高，需按缺口复核解码器；只读 `conversations/*.db` 与 `conversation_summaries.db`，未使用 `history.jsonl`（与 steps 重复）与 `brain/` 产物。Gemini app 正文在本地不可恢复，需在客户端内导出才能归档。本机两个 cron 任务（`agent-archive-daily-yesterday`、`daily-archive-retro-guard-verified`）的命令已加上两个新根路径，但属主机运行态、不入库；下一次定时运行尚未观测。
- **交付文件**：`skills-unified/03-agent-framework/agent-archive/scripts/agent_archive/gemini_clients.py`、`scripts/agent_archive/cli.py`、`scripts/agent_archive/native_adapter.py`、`scripts/agent_archive/writer.py`、`tests/test_gemini_clients.py`、`README.md`、`SKILL.md`、`CHANGELOG.md`。

### portfolio-sync — 新增 Magpie hub 采集通道，修复无人值守取数不稳定

- **需求与实现**：用户报告「tzzb MCP 的 token 太容易过期」，持仓与成交在无人值守场景下时有时无。根因经实测确认有两条，都不是上游把有效期设得短这么简单：①账本 access token 确为 **299 秒**，且 refresh token **用一次即轮换**——技能原设计「只读别人 credential 文件、绝不刷新」因此在登录 5 分钟后必然报 `mcp_token_expired`（本机 `~/.pi/agent/mcp-auth.json` 的 `tokensExpireAt` 停留在登录时刻，文件自 11-17 17:10 起再未变过）；②浏览器兜底通道同时被上游 WAF 挡住（`stock_position` 返回 `403 Nginx forbidden`），OpenCLI 为 `browser_unavailable`，三条通道一起失效。而本机 Magpie hub（`http://127.0.0.1:3425/mcp/magpie/hub/pi`）自己维护账本登录、并把上游工具以 `tzzb__*` 暴露，会话一直可用。新增 `scripts/portfolio_hub.py`：以 JSON-RPC 调 hub 的 `tzzb__promptAccountSelection` / `tzzb__queryStockPosition` / `tzzb__queryMoneyHistory`，**直接继承** `portfolio_mcp.Channel`，归一化、市值自洽校验、成交身份认领与发布规则全部复用同一套代码，只有传输不同；默认只接受 loopback URL（`PORTFOLIO_HUB_URL` 可改指），沿用与账本 MCP 相同的传输约束（不走代理、拒绝重定向、系统信任库）。通道优先级改为 `hub → mcp → kaze → opencli`，`collect --channel` 增加 `hub`；仍保持「仅首次取数前可降级、单次采集不混通道、成功后一律 fail-closed」。`FETCH_CHANNEL in ('mcp','hub')` 统一走免上游 ID 的身份认领路径（否则 hub 会被当成浏览器通道而报 `trade_id_invalid`）。
- **验证**：`python3 -m unittest discover -s tests -t tests` → **110 项通过**（新增 `tests/test_portfolio_hub.py` 2 项：工具名 `tzzb__` 前缀、信封解析、继承的账户/持仓归一化与集合清仓剔除、上游错误与非 loopback URL 的 fail-closed；原 108 项无回归）。两个测试文件补上 `PORTFOLIO_HUB_URL` 指向不可达 loopback，使「通道不可用」的前置条件在任意机器上确定成立——此前 `test_portfolio_end_to_end` 的适配器失败分类用例依赖真实 token 恰好过期才通过，属环境耦合，现已去耦。主机真实采集：`collect --account <rzrq>` 返回 `status: complete`、`channel: hub`，当日持仓落库 002396 星网锐捷 3400 股 + 600206 有研新材 1400 股（总市值 142,134），`latest` 日期回到 2026-11-18；同日 23 笔成交全部入库；连跑两次 `observed_trades` 782→782、`publication_outbox` 802→802，幂等无膨胀；`trade_conflicts: 2` 为 11-17 既有存量，非本次新增。
- **限制**：hub 依赖 Magpie 常驻（未起时自动降级到 `mcp`/浏览器通道）；hub 通道与 MCP 通道同属「弱证据源」（无独立持仓时点、无上游成交 ID 与时分秒），`evidence_sha256` 覆盖的是归一化 payload 而非上游报文，复核须按 `channel` 区分。账本里存在无 `lastSyncTime` 的手工记账账户（本机「国金」）时，不带 `--account` 的全量采集仍会整次 fail-closed——这是既有原子性语义，未改动，已在 `references/operations.md` 明确要求生产调用固定传 `--account`。`~/.pi/agent/mcp-auth.json` 中 Pi 自有那条 tzzb 记录在排查过程中被一次手工 refresh 消费掉（refresh token 单次有效且不会回写磁盘），Pi 侧走的是 Magpie 会话不受影响，但**下次 Pi 内建 tzzb 连接需要重新 `pi mcp login tzzb`**。`control-plane/skills.lock.json` 的 `hash_mismatch`（`agent/global`、`agent/xiaoyuzhou-podcast`、registry）在本变更前已存在且来自工作区其他未提交改动，未运行 `lock update --write` 以免把他人在飞改动固化入库。未推送、未发布至远端。
- **交付文件**：`skills-unified/01-investment/portfolio-sync/scripts/portfolio_hub.py`（新增）、`scripts/portfolio_collector.py`、`tests/test_portfolio_hub.py`（新增）、`tests/test_portfolio_collector.py`、`tests/test_portfolio_end_to_end.py`、`SKILL.md`、`references/operations.md`、`CHANGELOG.md`。

### portfolio-sync — 内容级重复拦截 + 经代理隧道完成首次发布（[规格 #132](https://github.com/modeyang/modeSkills/issues/132)）

- **需求与实现**：两件事。其一，发布前按内容拦截重采的成交：上游 `oid`/`vid` 订单对标识不稳定，同一笔成交在下一次采集会拿到新对标识、生成新 `source_id`/`event_id`，而服务端 `publish()` 只按 `event_id` 幂等、不按内容去重，公开流又是 append-only 不可召回。`scripts/portfolio_sync.py` 增加发布前判定：内容签名 = 账户 + 上海时区来源日期 + 代码 + 方向 + 数量 + 价格 + 金额（`Decimal` 规范化使 `83.350000` 与 `83.35` 同身份；费用不纳入，因为重读时费用可能被事后补填）；**判定以一次采集运行（`fetched_at`）为单位**——同运行内同内容多行是真实的多笔成交，全部发布；跨运行再出现的同内容行才是重读，予以拦截。每个 `seq` 只判定一次并冻结写入新表 `publish_plan`（仅本地，不发布），逐批重算会让前一批自身发布成功后误扣后一批的真实成交。直连、`--emit-sql`（只读，不建表不写表）与 `--acknowledge` 三条路径共用同一判定。被拦事件仍计入游标推进，避免重复重试。其二，本机无 IPv6 路由而该 DB 主机只有 AAAA 记录，给发布加**显式 opt-in** 的 `PORTFOLIO_ROUTE=1`：只允许把 TCP 路由指向 `127.0.0.1` 的本地隧道，证书仍以钉死的真实主机名校验（`verify-full` + 项目 CA），主机/库/用户/端口/TLS 一律不变；不开 opt-in 时 `PGHOSTADDR` 仍被当作非法 `PG*` 变量拒绝。
- **验证**：新增 `tests/test_portfolio_suppression.py` 15 项（判定语义 10 + 路由守卫 3 + 临时 PostgreSQL 端到端 2）；技能全量 **108 项测试通过**，含既有 `PGHOSTADDR` 必须被拒的 fail-closed 测试。**实际发布已完成**：经 ClashMac HTTP CONNECT 隧道（`127.0.0.1:5432` → 固定直连主机）与 libpq `PGHOSTADDR` 路由，TLS 以真实主机名校验通过（非中间人，peer CN 与 issuer 符合项目 CA）；3 批 100+100+54 共 **254 行**推进，游标 418 → **772**，本地无剩余待发；`publish_plan` 判定 keep 187 / suppress 164。远端 events 由 429 增至 **608**，execution 覆盖 10-19…11-17、snapshot 覆盖 11-03…11-17，最新快照 2026-11-17 08:16:02+00（持仓 002396 星网锐捷 3400 股）。harness：`registry validate`、`profile resolve`、`tests/skill_harness` 65 项、`git diff --check` 通过，`lock check` 已用 `lock update --write` 重建至 `diff_count: 0`。
- **限制与更正**：公开流中"同内容多行"共 33 组 33 条，其中 26 条**本次发布前已存在**、7 条为本次新增；经逐组用持仓数量勾稽确认，这 7 条**不是重复发布，而是真实的多次独立成交**（如 11-17 301413 卖 100@80.02 出现 3 行而当日该股卖出总量正好 300 股；10-30 688716 卖 347@24.68 出现 2 行，而 10-29 当日买入 694 股＝2×347，两次卖出各对应一手；上游账本本身即如此返回）。**内容相同不等于重复**，本设计只拦"跨采集运行重读"，不拦同运行的合法多笔。采集侧 `oid`/`vid` 不稳定的根因未修（改用内容派生身份会改写历史事件身份，需单独对账与授权）；`publish_plan` 冻结了 164 条判定，可审计、可事后单独授权补发；发布库无撤回接口，误发不可召回。隧道为临时进程，不随技能常驻；无人值守发布仍需稳定路由。
- **交付文件**：`skills-unified/01-investment/portfolio-sync/scripts/portfolio_sync.py`、`scripts/portfolio_mcp.py`、`scripts/portfolio_collector.py`、`tests/test_portfolio_suppression.py`、`tests/test_portfolio_mcp.py`、`tests/test_portfolio_collector.py`、`SKILL.md`、`references/data-contract.md`、`references/operations.md`、`references/troubleshooting.md`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### portfolio-sync — 新增官方投资账本 MCP 采集通道（[规格 #132](https://github.com/modeyang/modeSkills/issues/132)）

- **需求与实现**：浏览器采集通道在主机上双双不可用（Kaze 取数返回上游 WAF `403 Nginx forbidden`，OpenCLI 因 Chrome 扩展未连接返回 `browser_unavailable`），而官方投资账本 MCP 可用。新增 `scripts/portfolio_mcp.py`：以固定字面 URL 直连 `https://tzzb.10jqka.com.cn/mcp`（流式 HTTP JSON-RPC，接受 SSE 或纯 JSON，有 `Mcp-Session-Id` 则沿用、无则按无状态调用），以只读方式复用客户端已持久化的 OAuth 凭据（`0600`、非符号链接、不在 Git 工作树内、目录不可被组/其他用户写入），**不刷新也不回写**（刷新令牌用一次即轮换，采集进程内刷新会使交互式客户端副本失效，因此过期报 `mcp_token_expired`）。采集通道优先级改为 `mcp → kaze → opencli`，可由 `PORTFOLIO_CHANNEL` 或 `collect --channel` 覆盖；仍保持“仅首次取数前可降级、单次采集不混通道”。MCP 响应归一化为与浏览器通道同形的 `accounts/positions/trades`，因此下游校验、入队与发布只有一套规则。因 MCP 不返回持仓时间戳、成交唯一 ID 与时分秒、分页总数，本地显式记录 `position_timestamp_proven: false`、`total_proven: false`，成交身份按「同账户同日同业务内容分组 + 组内序号」派生并优先**认领已有身份**（新增本地表 `mcp_identity_map`，不发布），当日新买入缺席 T+1 持仓时记为 `pending_settlement_codes`；持仓市值自洽性新增 `position_totals_mismatch` / `position_value_mismatch` 拦住脏数据。发布器、发布域、字段白名单与事件 ID 派生未改动。
- **验证**：`python3 -m unittest discover -s tests`：92 项通过（其中新增 `tests/test_portfolio_mcp.py` 18 项覆盖传输契约、归一化、分页、失败分类与身份认领；原 74 项无回归）。主机真实采集一次：`collect --account <rzrq>` 返回 `status: complete`、`channel: mcp`、`trade_conflicts: 0`；与采集前备份对比，新增 146 条执行事件、146 个互不相同的 `source_id`，且与游标前已发布事件的**业务内容交集为 0**（换通道未重复发布）。harness：`registry validate` 通过（0 warning）、`profile resolve project/modeskills` 通过（7398 tokens）、`deploy_skills.py` 干跑无写入、`tests/skill_harness` 65 项通过。`lock check` 一度和 `agent/global`、`agent/xiaoyuzhou-podcast`、registry 哈希不一致：用 HEAD 干净 worktree 对照确认那是**本变更造成的**（registry 哈希含技能目录内容树，新增 `portfolio_mcp.py` 及其测试使其变化），已用 `skill_harness.py lock update --write` 从当前源配置重建 `control-plane/skills.lock.json`，现 `diff_count: 0`；未手改 registry 或 profile。
- **限制**：MCP 与浏览器通道不是等价证据源（见 `references/data-contract.md`），复核须按 `channel` 区分；`evidence_sha256` 仍为 observed payload 摘要，但 MCP 通道不覆盖上游报文文本。采集默认回溯 30 天，本次因此首次入库了 2026-10-19〜10-30 成交（此前本地从未采集过该区间，也未发布过）；属新发现的历史覆盖缺口，仍待游标发布，需发布时单独确认。凭据过期使无人值守定时采集不可靠，技能自持凭据链（DCR + 浏览器授权）列为后续。本主机无 IPv6 路由，远端直连发布仍不可用，207+146 条事件仍待发布。基金账户不在本通道范围。未推送、未关闭 issue。
- **交付文件**：`skills-unified/01-investment/portfolio-sync/scripts/portfolio_mcp.py`、`scripts/portfolio_collector.py`、`tests/test_portfolio_mcp.py`、`tests/test_portfolio_collector.py`、`SKILL.md`、`references/operations.md`、`references/data-contract.md`、`references/troubleshooting.md`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### control-plane — 修复 PR #131 lockfile 漂移

- **需求与实现**：PR #131 的 `Skill Lifecycle & Harness Integrity` 因 `agent/global`、`agent/xiaoyuzhou-podcast` 及 registry 哈希与当前 registry/profile 输入不一致而失败。使用 `skill_harness.py lock update --write` 从当前源配置重建 `control-plane/skills.lock.json`，未修改 registry 或 profile。
- **验证**：`python3 scripts/skill_harness.py lock check` 返回 `ok: true`、0 diff；registry validate 保持通过。
- **限制**：锁文件为当前 registry/profile 的生成快照；未来源配置变更仍需同步刷新。
- **交付文件**：`control-plane/skills.lock.json`、`CHANGELOG.md`。

### agent-archive — 同步主机归档守护 quick reference

- **需求与实现**：更新 agent-archive 的本机 quick reference，引用已启用的 checksum + 复盘标题校验任务，并更正旧扁平脚本目录已删除的状态。此提交只更新技能说明；Pi scheduler 配置单独保存在主机运行态。
- **验证**：确认全局 skill symlink 指向本 canonical 目录、旧路径不存在，scheduler 中新 shell guard 已启用；归档 checksum 与复盘标题的手工验证通过。
- **限制**：说明描述当前主机配置，其他主机需按本地 scheduler 状态调整；新 guard 下一次定时运行尚未观察。
- **交付文件**：`skills-unified/03-agent-framework/agent-archive/SKILL.md`、`CHANGELOG.md`。

### agent-archive — Grok Bot 自动归档与双重复盘守护（[规格 #129](https://github.com/modeyang/modeSkills/issues/129)，[PR #130](https://github.com/modeyang/modeSkills/pull/130)）

- **需求与实现**：#129 所需的 Grok Bot `value.entries` 解析、凭据脱敏、原子归档与 checksum 验证已存在于 canonical skill；36 项合成测试覆盖该实现。本 PR 不改动归档代码或本机运行态配置，只核验并记录既有闭环：07:20 主任务 `agent-archive-daily-yesterday` 默认带入 Grok Bot `sand-client-persistence` 根目录、导出后执行 checksum 校验，并在 `successPrompt` 接线阶段一复盘；07:45 独立 `daily-archive-retro-guard` 在归档或复盘缺失时补齐，两者齐备时单行结束。复盘 playbook 已明确幂等追加、交易事实需核对账本/发布事件、工程交付需 Git/PR/CI 证据，归档需 manifest checksum 验证。全局软链指向本仓库 canonical skill；消费者知识库索引和 playbook 已指向 canonical 路径，消费者旧路径无源码，仅有的 `__pycache__` 已清理。
- **验证**：检查 scheduler 配置确认两个任务均启用，cron 分别为 07:20 和 07:45；主任务命令含 Grok Bot root 与 `--verify-checksums`，成功提示含阶段一复盘；guard 提示含缺档/缺复盘处理及齐备后单行退出。`PYTHONPATH=.:scripts uv run --with pytest pytest tests -q`：36 passed；registry validate：0 error / 0 warning；`git diff --check` 通过。`lock check` 仍报 registry、agent/global、agent/xiaoyuzhou-podcast 三项既有哈希差异。
- **限制**：主任务最近一次记录为 `Scheduled task was interrupted before completion`，当前 guard 尚未首次运行（runCount=0）；配置检查不能证明下一轮调度成功，须以后续真实运行及其 manifest/checksum/复盘文件核验。消费者旧脚本路径已确认不存在。
- **交付文件**：`CHANGELOG.md`；运行态配置位于本机 Pi scheduler，canonical 实现位于 `skills-unified/03-agent-framework/agent-archive/`。

### a-share-auction-analysis / to-ontology — CI 修复（[PR #128](https://github.com/modeyang/modeSkills/pull/128)）

- **需求与实现**：修复两个 CI 失败。① 竞价引擎 `budget()` 用 `int()` 向下取整，极快运行时 `elapsed_ms=0`，把 `BUDGET_MS` patch 为 0 的测试误判为未超预算；改用 `math.ceil()`，任何可测耗时至少 1ms，`render.validate_auction` 的 `elapsed_ms > budget_ms` 推导语义不变。② `to-ontology` 的 `test_browser_explorer` 在当前镜像中 Chromium 打印 DOM 后不退出，触发 60 秒 `TimeoutExpired`；两处 `--dump-dom` 调用包在 `try/except subprocess.TimeoutExpired` 中，超时按 `skipTest` 处理，浏览器可用时原有 returncode 与断言保持不变。
- **验证**：竞价技能离线测试 135 项通过；`to-ontology` 离线测试 210 项通过（本机 Chrome 正常退出，`test_browser_explorer` 实际执行并通过）；`git diff --check` 通过。
- **限制**：浏览器断言在 Chromium 不退出时降级为跳过，该环境下不再验证 DOM 断言；未改动任何断言或 returncode 语义。
- **交付文件**：`skills-unified/01-investment/a-share-auction-analysis/scripts/auction_engine.py`、`skills-unified/01-investment/to-ontology/tests/test_cli.py`、`CHANGELOG.md`。

### a-share-intraday-analysis — daily-flash 独立复核剩余问题（无独立 Issue/PR）

- **需求与实现**：按字段类型收紧 snapshot 标量 allowlist，类型错误拒绝 observation 且不改写现存文件；主题涨幅及公司数值指标的缺失/无效值输出字段级 gaps，非对象输入使用固定错误；持仓市值或风险代理运算溢出时输出 null 和 gaps 并保留其他持仓。同步修正持仓快照状态与主题输出契约文档，删除未被 allowlist 支持的收入金额声明，并写明主题判断状态条件。
- **验证**：技能完整离线测试 46 项通过；相关 harness registration 测试 6 项通过；`registry validate` 0 错误/0 警告、`lock check` 0 差异、`profile resolve project/modeskills` 通过（7 项、7398 tokens；保留 3 个未登记技能的 dropped 记录），`git diff --check` 通过。
- **限制**：只修改离线分析器、对应测试与契约文档；不推送、不关闭 issue。
- **交付文件**：`skills-unified/01-investment/a-share-intraday-analysis/scripts/snapshot_store.py`、`scripts/theme_analysis.py`、`scripts/holdings_analysis.py`、对应测试与两份 references、`CHANGELOG.md`。

### a-share-intraday-analysis — 双轴 code-review 修复（父需求 [Issue #121](https://github.com/modeyang/modeSkills/issues/121)）

- **需求与实现**：收紧 `intraday_metrics.py`、`theme_analysis.py`、`holdings_analysis.py` 的输出白名单；为持仓证据使用安全标量投影。`snapshot_store.py` 对损坏/schema 错误/夹杂无效观测的既存文件拒绝写入，按北京时间比较交易日，并把标准化成员集合 SHA-256 指纹纳入 scope。持仓时间错位时降为 `previous_known` / `unknown` 并给 gap，补齐三档 `attention_order` 与组合 `news_unavailable`。榜单分开输出涨幅 Top10 与基于实际同源/同时间/同样本值的动量排名；单次/连续快照不计算 VWAP。更新工具调用流程、降级边界和报告模板。
- **验证**：重要边界测试先红后绿；技能完整离线测试 35 项通过，相关 harness registration 测试 6 项通过；`registry validate` 0 错误 / 0 警告，`lock check` 0 差异，`profile resolve project/modeskills` 通过（7 项、7398/8000 tokens），`git diff --check` 通过。所有测试只使用合成数据。
- **限制**：本修复未验证分钟数据源覆盖；分钟序列不可用或不完整时报告降级。未运行部署写入，不推送或关闭 Issue。

### a-share-intraday-analysis — 技能工作流、部署验收与实时能力记录（[Issue #127](https://github.com/modeyang/modeSkills/issues/127)，父需求 [#121](https://github.com/modeyang/modeSkills/issues/121)，关联 [#122](https://github.com/modeyang/modeSkills/issues/122)、[#123](https://github.com/modeyang/modeSkills/issues/123)、[#124](https://github.com/modeyang/modeSkills/issues/124)、[#125](https://github.com/modeyang/modeSkills/issues/125)、[#126](https://github.com/modeyang/modeSkills/issues/126)）

- **需求与实现**：重写 `SKILL.md` 与 `README.md`，把 #122–#126 的离线分支整合为可独立部署的按需工作流：触发条件、事实与时间门、先市场→再板块→再个股→动量→变化更新→持仓的完整顺序，以及分钟序列 / 连续快照 / 单次快照三级能力降级；普通问答不默认持续监控、不写 INVESTRAG，点名主题或 Top10 时聚焦所问分支，新闻/行情/账户任一分支失败时其余分支继续并列出缺口；保持与 `intraday_metrics.py`（含 `momentum`）、`theme_analysis.py`、`snapshot_store.py`、`holdings_analysis.py` 的实际接口一致。新增 `references/live-smoke-20261113.md` 记录 2026-11-13 实测来源、行情/采集时间、覆盖范围与降级结论。登记 `mode/a-share-intraday-analysis`（`01-investment`、`on_demand`、`active`、`first_party`、`metadata_hash` 由 `hash_skill_tree` 导出、`source.path` 指向技能 `SKILL.md`），加入 `project/modeskills` 与 `agent/global` 的 `include_skills`，用 `lock update --write` 重建 `control-plane/skills.lock.json`；按双轨映射增设 `skills/a-share-intraday-analysis` 相对软链接。`teamai.yaml` 四角色为显式 opt-in 白名单，无需新增角色声明。新增 `tests/skill_harness/test_intraday_analysis_registration.py`（参照竞价技能登记测试）与技能内 `tests/test_workflow_docs.py`，测试先行。
- **验证**：先加测试确认失败（登记测试 6 项 error、文档契约测试 7 项 failure / 1 项 error）；实现后技能离线测试 `python3 -m unittest discover -s skills-unified/01-investment/a-share-intraday-analysis/tests` 26 项通过，登记测试 6 项通过，`python3 -m unittest discover -s tests/skill_harness -p 'test_*.py'` 65 项通过（含原 `test_teamai_manifest` 基线失败，已由双轨软链接修复）；`python3 scripts/skill_harness.py registry validate` 0 错误 0 警告、`lock check` 0 差异、`profile resolve project/modeskills` 通过（7 项、7299/8000 tokens、含本技能）；`git diff --check` 通过。
- **限制**：实时冒烟只确认 `get_quote(000001)`（source=sina，`data_as_of=2026-11-13T16:11:00+08:00`，`fetched_at=2026-11-13T09:51:05Z`）、`get_market_review(A)` 的截面与行业/概念排名，以及 `get_market_capabilities(A)` 未列出分钟行情工具；工具目录未提供分钟序列接口，本次只能走快照/降级路径，未验证分钟级完整覆盖，不承诺 5/15/30 分钟收益、VWAP 或分钟成交额变化已实测。未在线联调 `portfolio-sync` 持仓分支，未执行部署写入、定时任务或 INVESTRAG 写入，未关闭或推送 Issue。根 CHANGELOG 保留 #122/#123/#125/#126 既有条目，并按 integration 分支实际实现补齐 #124 条目。

### a-share-intraday-analysis — 个人持仓分析（[Issue #126](https://github.com/modeyang/modeSkills/issues/126)）

- **需求与实现**：新增离线 `holdings_analysis.py`，接收调用方标准化持仓、行情、主题/板块和动量数据，输出逐股主题匹配、相对强弱、观察变化、证据、条件性观察及失效点，以及以持仓市值为分母的组合权重、主题重叠、集中度和行情风险贡献代理；账户和交易字段缺失产生 gaps，旧快照标为上次已知。
- **验证**：先新增 4 项合成数据测试并确认缺模块时失败；实现后聚焦测试通过，技能全量离线测试 14 项通过；`git diff --check` 通过。
- **限制**：不读库、不联网、不持久化或回显数量、成本等账户字段；不推断总仓位/杠杆或做 T 可行性，不生成交易指令。风险贡献仅为行情涨跌幅代理。

### a-share-intraday-analysis — 可比观察快照变化（[Issue #125](https://github.com/modeyang/modeSkills/issues/125)，父需求 [#121](https://github.com/modeyang/modeSkills/issues/121)）

- **需求与实现**：新增 `scripts/snapshot_store.py`，按交易日将允许的行情/主题元数据存入用户运行目录，支持环境变量覆盖；同日读取前一有效快照，投影共有数值字段的变化、反向变化、失效条件和下一验证点。来源、口径、样本、阶段或时间不匹配时返回具体 gap 且不计算变化；跨日文件隔离。账户与持仓字段不在存储 allowlist 中。
- **验证**：先新增并运行离线合成测试，确认缺少实现时失败；实现后覆盖首次调用、同日更新、跨日、无效基线、来源/口径/范围/时间不可比、私有字段隔离及仓库外存储路径约束。
- **限制**：变化为共同数值字段的机械差值，语义解释仍需结合行情证据；调用方需提供真实且标准化的来源、口径、样本范围及时间元数据。本工具不联网、不定时运行、不读静态持仓。

### a-share-intraday-analysis — 主题与业务暴露分析（[Issue #124](https://github.com/modeyang/modeSkills/issues/124)，父需求 [#121](https://github.com/modeyang/modeSkills/issues/121)）

- **需求与实现**：新增 `scripts/theme_analysis.py`、契约 `references/theme-analysis.md` 与 `tests/test_theme_analysis.py`（提交 `2981891`）。按有来源的业务映射区分主题关联、直接业务、收入兑现三层暴露，分别输出板块参与判断：板块上涨且已知样本过半下跌为集中拉升，过半上涨为广泛参与；未知映射、覆盖不明、独立异动与缺失指标均显式保留为 `unavailable` / `unknown` / `unverified`，不把样本统计冒充官方板块指数。
- **验证**：3 项合成数据离线测试（集中拉升与三层暴露、未知映射与独立异动、广泛参与与通用主题）通过；技能全量离线测试通过。
- **限制**：调用方须提供真实且可核验的来源映射与成分；样本均值不得冒充官方板块指数；本模块不联网、不采集行情、不执行交易。

### a-share-intraday-analysis — 日内动量（[Issue #123](https://github.com/modeyang/modeSkills/issues/123)）

- **需求与实现**：增加分钟窗口收益、相对收益、相邻窗口变化、成交额、回撤、VWAP、板块宽度和快照降级；契约见 `references/momentum.md`。
- **验证**：合成数据离线测试覆盖窗口缺口、快照、来源、跨日、时段、单位和成分变化。
- **限制**：调用方负责数据来源与单位可信性；未验证实时分钟覆盖，持仓和实时采集不在本任务范围。

### a-share-intraday-analysis — 市场与板块快照（[Issue #122](https://github.com/modeyang/modeSkills/issues/122)）

- **需求与实现**：新增标准化 JSON 快照处理，保留分支来源、行情与采集时间、市场数据、行业和概念排名及覆盖；标记缺失、时间异常、来源切换和成交窗口不匹配。
- **验证**：离线合成数据测试覆盖部分分支、来源切换、时间异常、成交窗口与可比排名变化。
- **限制**：调用方负责采集、交易日历和前一观察点的时间与口径验证；不提供实时采集、分钟动量、持仓建议或部署登记，后续父需求另行实现。

### portfolio-sync — Kaze 浏览器优先采集通道（[Kaze Issue #62](https://github.com/jackwener/Kaze/issues/62)）

- **需求**：把同花顺投资账本持仓与成交的采集优先切到 Kaze 浏览器，OpenCLI 保留为兜底；不改动 raw 文本、证据摘要、成交身份与发布契约。
- **实现**：`scripts/portfolio_collector.py` 新增 `KazeChannel`（MCP stdio → Kaze `js` REPL → 同一组只读端点 POST → 原始响应写入 0700/0600 私有文件 → sha256 校验 → `JsonNumber` 解析），`fetch_raw` 负责分发；通道建立或本次首次取数失败才整次回退 OpenCLI，之后失败一律 fail-closed，不混用两个浏览器画像；WAF 403 短退避重试 2 次；`collect` 输出新增 `channel`。`tests/test_portfolio_collector.py` 用合成 MCP server 覆盖完整采集、数字字面量保真、WAF 重试、首取回退、损坏/403/通道死亡，并统一钉住测试通道避免触碰真实 Kaze；`references/operations.md`、`README.md`、`SKILL.md` 与 [`sites/tzzb.10jqka.com.cn/site.md`](sites/tzzb.10jqka.com.cn/site.md) 同步。
- **验证**：`python3 -m unittest discover -s tests -v` 74 项全过；真实账本 smoke 在 Kaze 会话被 WAF 拦截时由首取回退 OpenCLI 完成（1 快照 / 185 成交 / 186 outbox / 0 冲突）；早前用 Kaze 原始响应喂给采集器同样得到 `complete`。两通道均已端到端验证（不同时点）。
- **限制**：当前 Kaze 画像处于上游 WAF 持续拦截期，未取得一次 `channel=kaze` 的实时完整采集；401 登出态映射、单页超长响应、Kaze 外部 Agent 关闭时的错误码未实测；JS 模板由交互式 Kaze 实测与合成 MCP 测试覆盖，未做 Node 单测。发布侧、游标、发布域、字段白名单均未改动。
- **交付文件**：`skills-unified/01-investment/portfolio-sync/scripts/portfolio_collector.py`、`tests/test_portfolio_collector.py`、`references/operations.md`、`README.md`、`SKILL.md`、`sites/tzzb.10jqka.com.cn/site.md`、`CHANGELOG.md`。

### sites — 新增同花顺投资账本站点画像（[Kaze Issue #62](https://github.com/jackwener/Kaze/issues/62)）

- **需求**：把 tzzb.10jqka.com.cn 的 Page map、最佳取数路径、Endpoints 与 Pitfalls 沉淀为可复用的 `site.md`，避免每次冷启动重新摸索。
- **实现**：新增 `sites/README.md`（目录约定与写作规则）与 `sites/tzzb.10jqka.com.cn/site.md`；内容由 Kaze 浏览器实测（页面 hash 路由、13 个接口、参数契约与 403/400 报错形态）加 opencli `tzzb`/`tzzb-raw` 适配器交叉整理，每行标注确认日期。
- **验证**：账户、持仓、汇总、趋势、盈亏对比、清仓、流水、自选、股票/基金搜索接口均返回 `error_code="0"`；裸表单缺 `userid`/`user_id` 复现 403；`cleared_position` 缺日期复现 400 Whitelabel HTML。
- **限制**：已实测手工账户与融资融券账户读取；`common`/`fund` 账户参数与自选写入接口按适配器约定记录，未实测；未验证未登录态 401。画像不含账户 ID、金额或凭据。
- **交付文件**：`sites/README.md`、`sites/tzzb.10jqka.com.cn/site.md`、`CHANGELOG.md`。

### a-share-auction-analysis — 纳入 agent/global 并分发到 ~/.agents/skills

- **需求**：集合竞价技能此前只在 `project/modeskills` 与 TeamAI `trader` 角色中，默认全局目标 `~/.agents/skills` 不可见。
- **实现**：把 `mode/a-share-auction-analysis` 加入 `agent/global`，刷新锁文件，并用 harness deploy 只新增软链接（计划无删除、无冲突）。
- **限制**：09:30 之后执行的产物按技能规则是事后回放（`degraded`），不是 09:26 定时报告。未投递飞书。
- **交付文件**：`control-plane/profiles/agents/global.json`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### teamai — T4 postPull 钩子与部署脚本废弃（[Issue #112](https://github.com/modeyang/modeSkills/issues/112)、[Ticket #116](https://github.com/modeyang/modeSkills/issues/116)）

- **需求**：接入 TeamAI `postPull` 自动化钩子，在拉取资源后自检本地环境与注册表可用性；将原部署入口 `deploy_skills.py` 标注废弃并引导至 `teamai init / pull`；更新文档。
- **实现**：新增 `scripts/post-pull.mjs`，在 `teamai.yaml` 中配置 `scripts.postPull`；修改 `deploy_skills.py` 打印清晰废弃提示；更新 `README.md` 强调 TeamAI 原生分发；新增 `tests/skill_harness/test_teamai_post_pull.py` 覆盖钩子执行、清单声明与废弃提示。
- **验证**：`python3 tests/skill_harness/test_teamai_post_pull.py` 3 项测试通过；完整 4 组 TeamAI 测试 12 项全过；`registry validate` 0 错误 0 警告，`lock check` 0 差异。
- **交付文件**：`scripts/post-pull.mjs`、`teamai.yaml`、`deploy_skills.py`、`README.md`、`tests/skill_harness/test_teamai_post_pull.py`、`CHANGELOG.md`。

### teamai — T3 基于角色的命名空间分发（[Issue #112](https://github.com/modeyang/modeSkills/issues/112)、[Ticket #115](https://github.com/modeyang/modeSkills/issues/115)）

- **需求**：在 `teamai.yaml` 中落地四大约束角色（`trader`, `researcher`, `collector`, `developer`），每个角色明确限定技能与风控规则白名单，防止上下文污染与工具路由混乱。
- **实现**：`teamai.yaml` 声明四大角色配置，分别映射交易闭环、投研分析、离线采集与系统工程技能集合；新增 `tests/skill_harness/test_teamai_roles.py` 覆盖角色声明完整性、技能/规则存在性及职责隔离断言。
- **验证**：`python3 tests/skill_harness/test_teamai_roles.py` 4 项测试通过；`registry validate` 0 错误 0 警告，`lock check` 0 差异。
- **交付文件**：`teamai.yaml`、`tests/skill_harness/test_teamai_roles.py`、`CHANGELOG.md`。

### teamai — T2 规则、MCP 与经验资产基建（[Issue #112](https://github.com/modeyang/modeSkills/issues/112)、[Ticket #114](https://github.com/modeyang/modeSkills/issues/114)）

- **需求**：为 modeSkills 建立一等公民资产目录，纳入 A 股交易风控与时点一致性规则（`rules/`）、统一 MCP 服务端点（`mcp/`）以及经验沉淀（`learnings/`），实现能力维度升维。
- **实现**：新增 `rules/a-share-trading.md`、`rules/point-in-time.md`、`rules/agent-boundaries.md`；新增 `mcp/mcp.yaml`（统一声明 rea、wisburg、qmt-bridge）；新增 `learnings/rate-limit-backoff.md`、`learnings/portfolio-sync-integrity.md`；新增 `tests/skill_harness/test_teamai_assets.py`。
- **验证**：`python3 tests/skill_harness/test_teamai_assets.py` 3 项测试通过；`registry validate` 0 错误 0 警告，`lock check` 0 差异。
- **交付文件**：`rules/*.md`、`mcp/mcp.yaml`、`learnings/*.md`、`tests/skill_harness/test_teamai_assets.py`、`CHANGELOG.md`。

### teamai — T1 基础清单与双轨技能映射（[Issue #112](https://github.com/modeyang/modeSkills/issues/112)、[Ticket #113](https://github.com/modeyang/modeSkills/issues/113)）

- **需求**：为 modeSkills 引入 TeamAI 架构标准，在不破坏现有 `skills-unified/` 目录组织与现有单元测试的前提下，建立合法的根清单 `teamai.yaml` 与双轨 `skills/` 映射。
- **实现**：根目录新增 `teamai.yaml` 声明团队元数据与分发设置；新建根目录 `skills/` 相对软链接平铺映射至 `skills-unified/*/*` 25 个独立技能；新增 `tests/skill_harness/test_teamai_manifest.py` 覆盖清单语法与双轨软链接的真实解析。
- **验证**：`python3 tests/skill_harness/test_teamai_manifest.py` 2 项通过；完整 harness 测试 49 项通过；`registry validate` 0 错误 0 警告，`lock check` 0 差异。
- **交付文件**：`teamai.yaml`、`skills/`（25 个相对软链接）、`tests/skill_harness/test_teamai_manifest.py`、`CHANGELOG.md`。


### a-share-auction-analysis — 09:26 实跑修复（[Issue #83](https://github.com/modeyang/modeSkills/issues/83)、[PR #92](https://github.com/modeyang/modeSkills/pull/92)）

- **需求**：2026-11-12 09:26 真实定时运行暴露三处问题：上游 09:25 撮合后 `auction_phase='matched'` 被时序门禁当成非终态而退出 5；持仓腿只按目标日精确快照读取，且持仓代码未并入竞价请求，导致 5 只持仓全部报「无竞价数据」；观察池的方向级条目 `sector-白酒` 被记成「代码无法归一」。本次为已合并技能的实跑修复，无独立 Issue。
- **实现**：`scripts/render.py` 把 `matched` 与 `closed` 并列为 final 阶段；`scripts/holdings.py` 新增 `from_portfolio_latest()`（调用 portfolio-sync `get_latest_holdings.py`，只接受 `date <= target` 的快照、拒绝更晚快照，边界仍只投影 6 位脱敏代码），`scripts/auction_engine.py` 把持仓腿提前读取并将持仓代码并入竞价请求；`scripts/universe.py` 新增 `direction_label()`，方向级条目跳过入池并记「方向级条目未纳入竞价」覆盖缺口；`OUTPUT_CONTRACT.md` 同步 `gaps` 口径；三个测试文件新增对应回归。技能树变化同步 `control-plane/registry.json` 的 `metadata_hash`，并用 `lock update --write` 刷新 `control-plane/skills.lock.json`。
- **验证**：技能套件 `python3 -m unittest discover -s tests -p 'test_*.py'` 135 项通过（较 130 项基线新增 5 项，全部离线 stdlib）；`git diff --check` 干净；2026-11-12 真实在线 `--today` 实跑（临时目录、未投递）确认 09:29 首报 `degraded=false` 可生成，标的池 13 只并入 5 只持仓后为 18 只、持仓 5 只均有竞价分布。治理门 `registry validate` 0 error / 0 warning、`lock check` 0 diff、`profile resolve project/modeskills` 6 项 / 6003 tokens、harness 47 项通过。
- **限制**：`from_portfolio_latest` 依赖 portfolio-sync 的 `get_latest_holdings.py` 与其本地私有 SQLite，缺失时按既有读取器顺序回退；方向级条目仍无板块行情口径，只能记覆盖缺口；真实飞书 `--deliver` 投递未验证；治理文件只按技能树哈希同步，未改 profile。
- **交付文件**：`skills-unified/01-investment/a-share-auction-analysis/OUTPUT_CONTRACT.md`、`skills-unified/01-investment/a-share-auction-analysis/scripts/auction_engine.py`、`skills-unified/01-investment/a-share-auction-analysis/scripts/holdings.py`、`skills-unified/01-investment/a-share-auction-analysis/scripts/render.py`、`skills-unified/01-investment/a-share-auction-analysis/scripts/universe.py`、`skills-unified/01-investment/a-share-auction-analysis/tests/test_holdings.py`、`skills-unified/01-investment/a-share-auction-analysis/tests/test_render.py`、`skills-unified/01-investment/a-share-auction-analysis/tests/test_universe.py`、`control-plane/registry.json`、`control-plane/skills.lock.json`、`CHANGELOG.md`。

### Impeccable Agent 契约 — 同步已安装 skill 的三条修订（无独立 Issue/PR）

- **需求与实现**：将 `~/.agents/skills/impeccable` 2026-11-12 更新的三处 agent 契约同步到仓库内 Markdown 副本：`impeccable-documenter.md` 要求已存在 DESIGN.md 时由父流程先收集 refresh/overwrite/merge 选择，未给选择则不写入；`impeccable-finish-reviewer.md` 明确 `ship` 还需 `material_fixes` 为空；`impeccable-manual-edit-applier.md` 明确 `deleted: true` + `removeElement: true` 要删除整个元素而非仅文本，并把原第 22 条顺延为第 23 条。
- **验证**：三处新增文字与已安装 skill 的 `agents/*.toml` 及 `reference/degraded/*.md` 逐条对照一致；纯文档改动，未执行运行时回归，仓库 `.md` 与安装版 `.toml` 整体格式不同。
- **限制**：仓库副本与安装版是两份文件，后续升级仍需双写；本次未创建 Issue/PR，未部署。
- **交付文件**：`agents/impeccable-documenter.md`、`agents/impeccable-finish-reviewer.md`、`agents/impeccable-manual-edit-applier.md`、`CHANGELOG.md`。

### agent-contract-architect — T3 注册与治理（[Issue #95](https://github.com/modeyang/modeSkills/issues/95)、[#106](https://github.com/modeyang/modeSkills/issues/106)、[#107](https://github.com/modeyang/modeSkills/issues/107)、[#108](https://github.com/modeyang/modeSkills/issues/108)、[PR #110](https://github.com/modeyang/modeSkills/pull/110)）

- **需求与实现**：将迁移后的技能登记为 `mode/agent-contract-architect`，来源为技能目录，分类 `03-agent-framework`，`first_party`、`on_demand`；加入 agent/global，保持按需加载，不加入项目 profile。scaffold 要求显式输出目录并校验安全名称，技能目录忽略 contracts；评测及生成探针拒绝无效输入并区分错误与翻转；补充 TechAlpha 版权及上游提交溯源，保留 Wiki 独立来源说明。刷新锁文件并增加注册、部署计划和行为测试。
- **验证与限制**：聚焦 harness 测试 3 项、完整 harness 测试 46 项及技能自身离线测试 8 项通过；registry validate 无错误或警告，lock check 无差异，global profile 5032/8000 tokens，project/modeskills profile resolve 与部署 dry-run 成功。项目 profile 原有三个未注册项 `mode/mx-finsearch`、`mode/mx-macrodata`、`mode/mx-stockpick` 仍被丢弃；未实际部署或验证跨 harness 编排。
- **并入 main 冲突解决**：先后合入 #111 project-flow、#97 agent-archive 与 #109 xiaoyuzhou-podcast。CHANGELOG 保留双方条目；`registry.json` 按分类顺序保留三条新登记（播客在 `02-content-extraction` 组尾部，`agent-contract-architect` 在 `03-agent-framework` 组前）；锁文件每次从当前 registry 重建而非手工拼接。同时移除注册测试对未声明的 PyYAML 依赖，改用手写 frontmatter 解析（支持 `>` 折叠块），使套件在仅有标准库的 Python 3.9 下也可运行。最终复验：完整 harness 47 项通过，agent-contract-architect 8 项、project-flow 10 项、xiaoyuzhou-podcast 15 项通过；registry validate 0 错误 0 警告，lock check 无差异，global profile 5047/8000 tokens，`agent/xiaoyuzhou-podcast` profile 8 项解析成功，部署 dry-run 0 冲突且包含该技能。

### 小宇宙播客 — 复核修复与显式 opt-in profile

- **需求与实现**：指定 episode ID 时只接受 RSS `guid`、`link` 或 enclosure URL 可识别该 ID 的条目；未命中即失败，不回退到最新项。对 fetch 输出及中间文件预检并拒绝已存在路径；转录在加载模型前拒绝现存输出，并以独占创建防止竞态覆盖。补充离线匹配/无匹配、覆盖保护与转录竞态测试；CI path filter 和套件运行纳入本包。新增 `agent/xiaoyuzhou-podcast`，继承 `agent/global` 并显式包含该技能，所有默认 profile 不变。
- **验证**：本包 unittest 15 项通过；根 harness unittest 43 项通过；`registry validate` 0 errors / 0 warnings；`lock check` 0 diff，保留 `agent/base`、`agent/default`、`agent/global`、`project/modeskills` 并新增 opt-in profile；`profile resolve agent/xiaoyuzhou-podcast` 选中 7 项；`deploy plan --target default --profile agent/xiaoyuzhou-podcast` 包含该技能、`conflict_count=0`；`git diff --check` 通过。CI YAML 解析校验通过。当前会话没有可调用的 LSP 诊断工具。仅执行 dry-run，不 apply。
- **限制**：不访问真实网络或凭据，不改 TechAlpha 源仓库；不部署、不关闭 issue。

### 小宇宙播客 — 控制面登记（[Issue #96](https://github.com/modeyang/modeSkills/issues/96)，[Ticket #98](https://github.com/modeyang/modeSkills/issues/98)、[#99](https://github.com/modeyang/modeSkills/issues/99)、[#100](https://github.com/modeyang/modeSkills/issues/100)、[#101](https://github.com/modeyang/modeSkills/issues/101)、[#102](https://github.com/modeyang/modeSkills/issues/102)）

- **需求**：在包已存在的基础上，将 `mode/xiaoyuzhou-podcast` 登记为一方、按需加载、`02-content-extraction` 类别的低风险技能，不加入任何默认 profile。
- **实现**：在 `control-plane/registry.json` 登记准确的包路径、简述和 podcast / Xiaoyuzhou / transcription 标签；`metadata_hash` 由 `tools/skill_harness/core.py::hash_skill_tree` 按仓库约定从技能树导出。运行 `lock update --write` 刷新 registry hash；profile 定义保持不变。
- **验证**：Ticket #102 集成门通过：技能测试 `python3 -m unittest discover -s skills-unified/02-content-extraction/xiaoyuzhou-podcast/tests -v`（10 项）；根 harness 测试 `python3 -m unittest discover -s tests/skill_harness -p 'test_*.py' -v`（43 项）；`registry validate` 为 0 errors / 0 warnings；`lock update --write` 后 `lock check` 为 0 diff。`profile resolve project/modeskills` 通过，6 个技能共 6003/8000 tokens，未选择 `mode/xiaoyuzhou-podcast`；同样确认其不在 `agent/base`、`agent/default`、`agent/global` 中。`python3 deploy_skills.py` 仅生成 dry-run 计划（6 项，无冲突），未应用部署。`metadata_hash` 以 `hash_skill_tree()` 对最终技能树重算。
- **限制**：`profile resolve project/modeskills` 仍报告既有缺失登记项 `mode/mx-finsearch`、`mode/mx-macrodata`、`mode/mx-stockpick`，本工单未修改；部署仅 dry-run，未执行 `--apply`；未访问真实网络或凭据，也未改源 TechAlpha 仓库。

### project-flow — 精确匹配验证日志标题（[Issue #94](https://github.com/modeyang/modeSkills/issues/94)、[#103](https://github.com/modeyang/modeSkills/issues/103)、[PR #111](https://github.com/modeyang/modeSkills/pull/111)）

- **需求与实现**：按完整的二级标题查找章节，避免 `Verification Log Archive` 遮蔽 `Verification Log`，从而用归档中的 accepted 记录放行当前记录为 changes_requested 的任务；其他校验规则不变。
- **验证**：新增回归测试先于修复失败，修复后结构检查和全部 10 项包单元测试通过；更新 metadata hash 与 lock 后 registry validate 0 errors / 0 warnings，lock check 0 diff，harness 44 项通过。
- **限制**：验证日志以文件中的先后顺序确定最新记录；每条记录必须包含可识别的 task ID。

### project-flow — 独立复核修复（[Issue #94](https://github.com/modeyang/modeSkills/issues/94)、[#103](https://github.com/modeyang/modeSkills/issues/103)、[PR #111](https://github.com/modeyang/modeSkills/pull/111)）

- **需求与实现**：以验证日志中任务的最后一条记录决定是否允许 `done`；任务字段仅在其任务段内读取，避免后续章节补足缺失字段。保留 CLI 与其余行为。
- **验证**：回归测试先复现问题；结构检查与 10 项包单元测试通过；registry validate 0 errors / 0 warnings；更新 metadata hash 与 lock 后 lock check 0 diff；harness 44 项测试通过。日志按文件顺序判定最新记录；记录须含可识别的任务 ID。

### project-flow — 控制面登记（[Issue #104](https://github.com/modeyang/modeSkills/issues/104)，[规格 #94](https://github.com/modeyang/modeSkills/issues/94)，[PR #111](https://github.com/modeyang/modeSkills/pull/111)）

- **需求与实现**：将迁移后的 `project-flow` 登记为 `03-agent-framework` 的 first-party、on-demand 技能，生成目录哈希与锁文件；不加入任何 profile。CI 监听技能目录并执行结构检查和单元测试，新增登记及 profile 排除测试。
- **验证**：registry validate 0 errors、0 warnings；lock check 0 diff；project/modeskills profile 解析成功，选中 6 个技能、6003 tokens，不含 project-flow；技能结构检查与 10 项单元测试通过；harness 44 项测试通过。默认 deploy plan 0 冲突；另用临时、只含 project-flow 的 profile 做定向部署 dry-run，结果 0 冲突、目标为 `~/.agents/skills/project-flow`，未写入目标。
- **限制**：未执行部署；TechAlpha 兼容迁移由 #105 处理。全量 project/modeskills 部署计划仍有两个既有 unmanaged-symlink 冲突；定向 dry-run 只验证该技能路径，且计划会列出其他未选中技能的移除动作，因此不能直接 apply。

### agent-archive — 修复 Grok Bot 实际条目覆盖与启用默认 Qoder（[Issue #68](https://github.com/modeyang/modeSkills/issues/68)）

- **需求与实现**：支持 Grok Bot `send-message` 的嵌套 message 与富文本片段、保留 `event` 和 `user-attachment` 元数据；将 `~/.qoder/projects` 纳入默认原生根。同步更新 README、SKILL.md 和脱敏合成 fixture。
- **验证**：`PYTHONPATH=. uv run pytest tests -q` 36 项通过。2026-11-08 本机真实数据 dry-run 记录 **63 条** Grok Bot 记录（基线 22），`unknown_entries` 从全库基线 669 降为 0；`unparseable_blobs` 14（旧基线 15），无时间戳记录 0。重跑只解析数据并打印聚合计数，没有写出归档文件或会话内容。默认 Qoder 根随本次命令及单测核实。
- **限制**：14 个无法解析的 blob 仍作为缺口；本次不记录真实对话内容或本机源路径。
- **PR 治理门修复**：检查发现 `main` 基线的 `control-plane/skills.lock.json` 已落后于当前 registry 与 `agent/global` profile；PR 未修改这两个源文件。按当前源状态重建锁文件，只同步 `control-plane/skills.lock.json`，并记录于本日志。
- **追加验证与交付文件**：`registry validate` 0 errors / 0 warnings；`lock check` 0 diff；`profile resolve agent/global` 6 项、4713/8000 tokens 且无 dropped 项；skill-harness unittest 43 项通过。追加交付路径为 `control-plane/skills.lock.json`、`CHANGELOG.md`。

### 文档 — 归档复盘闭环设计与 FinAgent 迁移计划

- **需求与实现**：纳入 repo-wide retrospective closed-loop 项目文档（README、架构、路线图、数据契约），并在 `AGENTS.md` 建立 handoff 索引；保留 FinAgent Monitor 迁移计划作为历史计划文档。迁移计划中的本机绝对路径已替换为 `$HOME`，不发布用户名与机器目录。
- **验证与限制**：核对 Markdown 结构、文件引用及敏感信息扫描；本次为设计/计划文档，不涉及运行代码或行为验证。迁移计划标注为未执行的历史计划，具体操作仍需按现状重新核验。

### a-share-auction-analysis — 代码复核修复（[Issue #83](https://github.com/modeyang/modeSkills/issues/83)、[#87](https://github.com/modeyang/modeSkills/issues/87)、[#88](https://github.com/modeyang/modeSkills/issues/88)、[#89](https://github.com/modeyang/modeSkills/issues/89)）

- **需求**：修复 7 张工单合并后独立复核指出的正确性/规范问题，不改已验收的设计接缝。
- **实现（正确性）**：① 补上前一日连板/首板基准：`datasource.limit_up_ladder()` 读取 `special limit-up-ladder`（30 日窗口，按 `date` 取前一交易日）并在边界按 `thscode/ticker/name/board_num/seal_nextday/sign_level` 白名单裁剪，`metrics.ladder_baseline()` 计算 `max_board_num`（连板高度）、`tier_counts`（`two_board`…`seven_over`）、`continuation = {observed, sealed, rate}`（`seal_nextday` 为 true 的占比，作首板/连板延续的近似代理），写进既有 `benchmark.ladder` 而不是新建平行块，`calibration: none`，渲染进 `auction.md` 的「前一日基准」与飞书正文「四、前一日基准」；日期缺失/梯队为空/`seal_nextday` 全为 null 一律写缺口并把字段留 `null`，不填 0。该读取与交易日门重叠（daemon 线程），使三次外呼仍在 1.5 秒预算内。② `degraded` 同时看 `run_started_at`：新增顶层键 `run_started_at`，`degraded = as_of > 09:30 或 run_started_at > 09:30`，只有 `render.is_degraded()`/`degraded_cause()` 一处推导，越窗文案区分为「快照晚于 09:30」与「本次运行晚于 09:30 启动」。③ 顺序改为门禁 → 校验 → 投递 → 落盘：契约不合格的运行不会再先发飞书再退出 5。④ `delivery.disabled_record()` 补齐 7 键（`idempotency_key`/`artifact_digest` 为 `null`、`verified: false`），校验器校验 `delivery` 形状、`timing` 形状与 `benchmark.ladder` 形状，文档 `reason` 列表与代码发出的 9 个码（含 `send-unverified`、`cli-unavailable`）对齐。⑤ 隐私证明同时扫描 `render.render_message()` 正文与 Markdown。⑥ `datasource` 每次 subprocess 加 5 秒超时（超时报 `SourceError`），结果新增 `timing = {elapsed_ms, budget_ms: 1500, budget_status}`，超预算追加缺口并在 stderr 打 `ℹ️`，不重试、不改小耗时。⑦ `CONTRACT_VERSION` 升到 `1.1`（`schema_version` 仍为 1，符合「新增键只升次版本」）。⑧ 退出码文档对齐代码：基准/连板取不到是缺口、退出 0，不再写成 4。
- **实现（规范）**：`universe.DEFAULT_ROOT` 改为 `Path.home() / 'INVESTRAG'`（`INVESTRAG_ROOT` 覆盖不变）；`CHANGELOG.md` 的 T3 标题与 T4 条目分行；`control-plane/registry.json` 中 `mode/git-task-sync` 的 tags 恢复为 `origin/main` 的单行形状（该处改动与本技能无关）；引擎 stdout 成功行加 `✅`、失败行 stderr 加 `❌`、超预算 stderr 加 `ℹ️`（JSON 信封保持纯 JSON，飞书正文继续无 emoji）；删除死代码 `GROUP_ID_PATTERN`、`getattr(args, 'deliver', False)`、持仓读取器未用的 `assembled` 形参、`engine.render_markdown` 别名与冗余的 `--no-deliver` 开关。
- **验证**：技能套件 `python3 -m unittest discover -s tests -v` 130 项通过（原 112 项 + 18 项新增，全部离线、stdlib、无新增依赖），覆盖连板基准（真实录制梯队的 7 板/20 只/0.35、当日 `seal_nextday` 全 null 不记 0、缺失日与空梯队写缺口、白名单裁剪）、`degraded` 双向（09:33 启动回放 09:25 快照为 `degraded: true` 且文案为「运行晚于 09:30」，09:26 启动为 `false`）、契约不合格且 `--deliver` 时零发送且不建目录、`delivery`/`timing`/`ladder` 形状校验与文档码对齐、超预算如实标注、subprocess 超时、`--no-deliver` 已移除（argparse 退出 2）、隐私扫描覆盖消息正文、`DEFAULT_ROOT` 无机器字面路径。真实在线实跑 2026-11-11 12:53（`--today --out-dir $(mktemp -d)`，未投递）：15 只标的，`as_of=2026-11-11T12:53:17+08:00`，`run_started_at=2026-11-11T12:53:15+08:00`，`degraded: true`；前一日（2026-11-10）连板高度 **7 板**，梯队 `two_board 15 / three_board 4 / four_board 0 / five_board 0 / six_board 0 / seven_over 1`（共 20 只），延续率 **7/20 = 0.35**；`timing = 1238 ms / 1500 ms → ok`（复跑 983 ms，整进程 1.39 s / 1.06 s；未做重叠优化前为 1567 ms、`over`）；`render.py --validate` 输出 `{"ok":true,"contract_version":"1.1","schema_version":1}`。
- **限制**：连板基准只覆盖 30 个交易日的窗口且只有连板梯队（无独立「首板」分区），因此 `continuation` 是 `seal_nextday` 的近似代理，非验证过的阈值；`elapsed_ms` 只计引擎数据阶段，飞书投递的网络耗时不在 1.5 秒内（受 10 秒总预算约束）；契约 `1.1` 的 `delivery`/`timing`/`run_started_at`/`benchmark.ladder` 为新增键，旧版 `auction.json` 需用 `render.py --validate` 重校验；未向真实飞书群投递（无 `--deliver` 实跑）。

### a-share-auction-analysis — T7 SKILL.md 与仓库治理纳入（[Issue #91](https://github.com/modeyang/modeSkills/issues/91)）

- **需求与实现**：让技能可被 Agent 直接抓住并纳入仓库治理。新增 `skills-unified/01-investment/a-share-auction-analysis/SKILL.md`（中文、极简，frontmatter 与同级 01-investment 技能一致：`disable-model-invocation: true`、`name`、一句话 `description` 同时给出 09:25 快照 / 09:26 定时触发与脱敏隐私边界）：正文只写触发时点（09:25 竞价 final → 09:26 运行 → 09:30 连续竞价）、单条命令流（`python3 scripts/auction_engine.py --today`，投递时加 `--deliver`）、10 秒总预算，以及三条硬规则（09:30 后运行即事后回放，不得描述成 09:26 报告；持仓联动只出现 6 位脱敏代码与竞价分布；只用竞价 final 快照、不给买卖建议或目标价），产物结构、时点/污染门禁与退出码统一指向 `OUTPUT_CONTRACT.md`，不复述契约。`control-plane/registry.json` 登记 `mode/a-share-auction-analysis`（`01-investment`、`on_demand`、`active`、`first_party`、`risk_level: low`、tags `investment/auction/a-share/pre-market`，`metadata_hash` 按技能目录树计算）；`control-plane/profiles/projects/modeskills.json` 纳入该技能，未新增 profile，也未改 `agent/global`（该技能是项目内每日盘前流程，与同目录 `invest-review`/`a-share-stock-dossier` 归同类）；随后 `lock update --write` 刷新 `control-plane/skills.lock.json`。CI 在既有 `.github/workflows/skill-harness.yml` 增加一步 `python -m unittest discover -s tests -v`（`working-directory` 指向技能目录），并在 push/pull_request 的 `paths` 增加技能目录，未新增工作流文件。
- **验证**：`registry validate` 0 error / 0 warning；`lock update --write` 后 `lock check` `ok: true`、0 diff；`profile resolve project/modeskills` `ok: true`、6 个技能、5968/8000 tokens（新增前后为 5711）；`python3 -m unittest discover -s tests/skill_harness -p 'test_*.py'` 43 项通过（38 项既有 + 5 项新增 `test_auction_analysis_registration.py`，断言 registry 元数据与 `source.path` 存在、frontmatter 的 09:25/09:26 触发与脱敏描述、正文硬性规则关键词、profile 与锁文件归属，以及 registry validate / lock check 通过）；技能自身套件 `python3 -m unittest discover -s tests -v` 112 项保持通过；`git diff --check` 干净。
- **限制**：CI 只跑技能单测与治理门，不在 CI 中真实调用 `hithink-finance`/`lark-cli`（技能测试全离线 fixture）；`profile resolve` 的 `dropped.missing_registry` 仍列出 `mode/mx-finsearch`、`mode/mx-macrodata`、`mode/mx-stockpick`（profile 引用了未登记技能，属既有问题，不在本工单范围，未修改）；本工单不改引擎与各 module 行为，T6 遗留的「`delivery` 新增键是否升契约次版本」仍未决；部署（`deploy_skills.py --apply`）未执行。

### a-share-auction-analysis — T6 飞书幂等交付（[Issue #90](https://github.com/modeyang/modeSkills/issues/90)）

- **需求与实现**：把已复核的产物确定性投递到投资飞书群，且重跑不重复、失败不盲发。新增 `scripts/deliver.py`：群 ID 为单一常量 `GROUP_ID`（35 位、`oc_` 前缀，技能内无第二份副本），幂等键 `sha256("auction-delivery|<contract_version>|<target_date>|<artifact_digest>")`，`artifact_digest` 为结果字典（剔除 `delivery` 块、`sort_keys`）的 sha256，因此同一目标日 + 同一产物 + 同一契约版本恒得同一键。发送前两道查重：① Git 忽略的私有回执 `user-data/auction-delivery/receipts.jsonl`；② 服务端 `im +chat-messages-list --chat-id <id> --sort desc --page-size 50`，正文末尾由 `deliver.py` 追加 `投递幂等键：<key>` 行后在 `content` 中匹配。任一命中即 `delivery: skipped` / `already-delivered`、退出 0、不发第二次。发送用 `im +messages-send --as bot --chat-id <id> --text <body>`（正文来自 `render.render_message()`），随后必须从消息列表回读到返回的 `message_id` 才写入回执（`verified: true`）；只有已验证的发送才落回执。`scripts/auction_engine.py` 新增显式开关 `--deliver`（默认不投递，`--no-deliver` 保留且优先），投递在写盘前完成，结果字典新增 `delivery` 块并随 `auction.json` 落盘；`render.py`/`metrics.py`/`holdings.py`/`universe.py` 行为未改。
- **失败语义**：预发送阶段消息列表不可读 → `list-unverifiable`（不当成"没有发过"）；正文未过隐私/措辞扫描 → `privacy-refused`；正文超飞书 30 KB content 上限 → `message-too-long`；发送非零退出/`ok:false` → `send-failed`；发送响应无 `message_id` → `send-unverified`；回读不到 → `verify-failed`；回执写入失败 → `receipt-unwritten`。全部标记 `delivery: failed` + `reason`，引擎以新增退出码 `6` 结束、打印 `{"ok":false,"code":"delivery-failed",...}`，产物（已写入目录）如实记录失败，无自动重试、不打印 message_id。
- **验证**：`python3 -m unittest discover -s tests -v` 112 项通过（95 项既有 + 17 项新增，全部离线、stdlib、无新增依赖，测试通过注入的假 `lark-cli` runner 记录 argv 并返回预置 JSON，绝不联网）。新增 `tests/test_delivery.py` 覆盖：群 ID 格式（35 位/`oc_`/32 hex）与"字面量只出现在 `scripts/deliver.py`"、回执目录在 `user-data/auction-delivery` 且不含 `outputs`、首次发送的 argv（`--as bot`/`--chat-id`/`--text` 携带键）与回执内容、回执命中跳过（完全不调用 CLI）、服务端列表命中跳过（不发送）、发送失败只试一次、回读失败不落回执且不泄露 message_id、列表不可读时不发送、私有字段正文拒发、禁用措辞正文拒发、30 KB 长度边界（等于上限通过、超一字节拒绝）、幂等键稳定性（剔除 `delivery` 后摘要不变、数据变化后键变化）、引擎默认不投递、`--no-deliver` 优先、引擎同日二次运行跳过且 `--json` 报告 `skipped`、投递失败退出 6 并写入 `delivery: failed`。真实验证只做只读：`im +chat-messages-list` 对真实群查询成功（结构性结果：`ok:true`、`data` 键 `messages`/`has_more`/`page_token`/`total`、每条消息键 `message_id`/`content`/`create_time`/`msg_type`/`sender`/`deleted`/`updated`，`msg_type` 均为 `text`，`content` 为纯文本字符串而非 JSON 包裹），未向真实群发送任何消息。
- **限制**：开发期未向真实群发送，`+messages-send` 的真实响应形状未实测，仅按递归查找 `message_id` 处理，取不到即 `send-unverified` 失败（不回执、不盲发，键已在正文中所以下次运行可由服务端查重收敛）；服务端查重只扫描最新一页 50 条，更早的投递依赖私有回执；飞书 30 KB 按 UTF-8 字节对正文测得，未计 JSON 包裹开销，故为保守上限；`delivery` 键为新增顶层键，未升 `CONTRACT_VERSION`（契约文档中"新增键升次版本"由 T7 决定）；`SKILL.md`/registry/lock 仍属 T7；回执含 message_id，仅存于 Git 忽略的 `user-data/auction-delivery/`，不打印、不入库。

### a-share-auction-analysis — T5 输出契约与时序防污染门禁（[Issue #89](https://github.com/modeyang/modeSkills/issues/89)）

- **需求与实现**：把产物固化成契约，并让时序污染在结构上无法表达。新增 `OUTPUT_CONTRACT.md`：契约版本 `1.0` 对应 `schema_version: 1`（新增键升次版本，删键/改名/改类型/收紧门禁升主版本并加 `schema_version`），逐键说明含义与来源，其中 `as_of` 只来自 `auction-snapshot` 响应的 `data.timestamp`（Asia/Shanghai，不用本机时钟）、`stage`/`data_status` 恒为 `final`、`degraded` 由 `as_of` 是否晚于 09:30 推导、`gaps` 只放可读缺口句子；同时定义 `auction.md` 的九个固定小节与 Feishu 消息正文格式（纯文本、无 emoji/竖线/反引号，中文序号小节）。新增 `scripts/render.py` 拥有契约、渲染与全部门禁：`validate_auction()` 为标准库校验器（也提供 `python3 scripts/render.py --validate <auction.json>`，T7 的 CI 可直接复用）、`render_markdown()`/`render_message()`/`artifacts()` 渲染全部结果块（`holdings_note` 只输出脱敏代码计数与 `coverage=unknown`、`sector_groups`、`sentiment`、`benchmark` 前一日对照、`recheck_anchors`、`gaps`，加 `request`/`as_of` 溯源行）、`gate_timing()`/`gate_contamination()`/`gate_wording()` 三道门禁。`scripts/auction_engine.py` 改为先 `render.artifacts(result)`（门禁 + 校验）再独占写盘，拒绝时不创建输出目录并退出 `5`；`write_artifacts` 现在接收已渲染文本，`engine.render_markdown` 保留为别名以免打断 T6/T3 的调用点。
- **时点规则（为何拒绝而非标注）**：`as_of` 必须等于快照自身时间戳，因此跨日快照、`data_status != final`、`auction_phase` 非 `closed` 一律以 `timing-mismatch` 退出 5，不做"显式标注后照发"——任何标注都会留下一个与目标日矛盾的时点，读者只会记住那个时刻。`as_of` 晚于 09:30 时 `degraded: true`，Markdown 与消息头部出现 `时点标记：事后回放（degraded=true）`；文本层另有禁令：不出现 `实时`/`盘中`/`即时`，`09:26` 只允许作为时间戳（后接 `:` 秒），因此"09:26 实时"这类措辞无法被渲染或由数据带入。连续竞价字段（`last_price`/`open_price`/`prev_close`/`latest_price`）在 `datasource` 边界裁剪之外，再由 `gate_contamination()` 在渲染前独立断言一次；判断类措辞（`超预期`/`看多`/`建议买入`/`目标价` 等）一律禁止，阈值只保留 `calibration: none` 与 09:35 人工核验清单。
- **验证**：`python3 -m unittest discover -s tests -v` 95 项通过（77 项既有 + 18 项新增，全部离线、stdlib、无新增依赖）。新增 `tests/test_render.py` 覆盖：产物通过契约校验、校验器拒绝缺键/类型错/跨日 `as_of`/手写 `degraded`/`calibration` 非 none/`coverage` 非 unknown/连续竞价与私有字段、CLI 校验器可被 CI 复用、引擎对违约产物退出 5 且不建目录、`as_of` 取自快照（09:26 录制快照→`2026-11-11T09:26:00+08:00`、`degraded: false`）、跨日/非 final/非 closed/缺 timestamp 四种拒绝路径、09:30 后运行头部为事后回放且 Markdown 与消息都不含禁用措辞、禁用措辞注入（含"该股超预期，建议买入"与名为"超预期科技"的标的）被拒绝、泄漏 `last_price` 的假数据源无法落盘、Markdown 覆盖全部小节与缺口、持仓小节只出现脱敏代码与 `coverage=unknown`、消息无竖线/反引号/emoji 且小节齐全。真实网络实跑 2026-11-11 12:26（产物写临时目录，晚于 09:30 故 `degraded: true`）：0.9–1.1 秒，15 只标的，`as_of=2026-11-11T12:26:16+08:00`，八个 Markdown 小节齐全，`--validate` 输出 `{"ok":true,"contract_version":"1.0","schema_version":1}`，持仓腿由 `portfolio-sync` 作答（6 只脱敏代码、2 只无报价），产物未入库。
- **限制**：`holdings_note` 仍按 T3 定义的七个键渲染，因此 Markdown 只能给出脱敏代码只数、竞价分布与无报价代码，不列全量代码明细（新增键会破坏 T3 的私有键断言，属持仓腿改动，不在本切片）；消息正文只定义格式与 `render_message()`，实际送达与幂等属 T6；`SKILL.md`/registry/lock 属 T7；`09:26` 仅以时间戳形式出现，若下游需要"运行于 09:26"之类文案必须在消息模板外解决；`universe_source` 只进 JSON 不进 Markdown。

### a-share-auction-analysis — T4 竞价指标、板块聚合与情绪温标（[Issue #88](https://github.com/modeyang/modeSkills/issues/88)）

- **需求与实现**：只用竞价字段把样本快照变成可核验的盘面线索。新增 `scripts/metrics.py`：单标的派生块 `derived`（`pct_bucket`、`volume_ratio_bucket`、`unmatched_share = auction_unmatched / auction_volume`、`turnover_pct`、`amount_to_float_cap_pct = auction_amount / float_market_cap * 100`），缺失数值一律留 `None`，不读连续竞价字段。`sentiment` 给出涨停价开盘（`auction_pct >= 9.9`）数量与名称、高开/平开/低开计数与占比（分母为有涨跌幅的样本数，缺失单独计入 `missing_pct_count`）、样本均值/中位数、量比分档计数，并在 `thresholds` 里声明 `calibration: none` 与「未校准、未回测、仅作人工核验」的自由文本说明。`sector_groups` 只用观察池 `direction` 分组（`role` 保留为组内标签），按 `count` → `mean_pct` → `label` 排序，空组不生成、不补强度；无 `direction` 的代码进 `unclassified` 并写入缺口，不按名称或行情猜测。前一日基准由 `auction_benchmark(前一交易日)` 取得并裁剪为 `{role: context_only, requested_date, date, date_ms, item_count, tags 分布, items}`；失败、0 条、日期不一致均为缺口而非编造基准。`recheck_anchors` 为模板串清单：涨停价开盘（≤3）、最宽高开（≤2）、风险角色低开（≤2），风险角色取自 `universe.source_roles`。`scripts/universe.py` 额外输出 `grouping`（`directions`/`roles`，只保留截断后仍在池内的代码，方向冲突保留首个并记缺口），`universe` 行结构不变。`scripts/auction_engine.py` 结果新增 `derived`、`sector_groups`、`sentiment`、`benchmark`、`recheck_anchors`，未改动既有键；快照与基准两次外呼并行，以守住 ≤1.5s 的 CLI 预算。
- **验证**：`python3 -m unittest discover -s tests -v` 59 项通过（离线、stdlib、无新依赖），含派生字段只读竞价字段、分档边界、缺失值留空、开盘分布分区与占比、涨停价开盘名单、分组排序与 `unclassified` 缺口、空组不填充、方向冲突、截断后 grouping 收敛、基准裁剪与 tags 分布、失败/空/日期不一致缺口、锚点上限与确定性，前一交易日推导（容错日历脏数据）、以及「产物内每个数字可用其 `quotes` 复算」断言。真实网络实跑 2026-11-11（晚于 09:30，`degraded: true`，产物写临时目录）：15 只样本，涨停价开盘 2 只（文投控股、日出东方），开盘分布 高开 0.4667 / 平开 0 / 低开 0.4 / 涨停价开盘 0.1333，均值 3.0993、中位数 0.9161，量比分档 3/6/6/0/0；板块分组 `unclassified` 7、机器人·通用设备 3、影视院线·游戏·文化传媒 3、另两组各 1；基准 `date=2026-11-10`、6 条、11 个 tag；09:35 锚点 4 条；缺口为 T2 截断 7 只与 7 只无 `direction`。典型耗时 0.7–1.2 秒。
- **限制**：本切片只做分析，`auction.md` 与产物契约措辞、污染/降级/时点门属 T5，送达属 T6，持仓腿属 T3（`holdings_note` 未改动）；涨停价开盘按 9.9% 近似，未区分 ST/科创/创业/北交所涨跌幅限制；板块强弱只是样本内均值与计数，无历史分位、无回测、无「超预期」判断；`unclassified` 实际占 7/15，说明观察池 `direction` 覆盖不足，需上游补字段而非在这里猜测；基准按 `--date` 取前一交易日的当日竞价样本（上游 `--date` 选择的是采样日），仅作对照，不参与任何阈值。

### a-share-auction-analysis — T3 持仓联动与脱敏证明（[Issue #87](https://github.com/modeyang/modeSkills/issues/87)）

- **需求与实现**：新增 `scripts/holdings.py` 持仓腿，按顺序尝试三个本地读取器，并在边界立即投影为 `{thscode, ticker, name}`：① `portfolio-sync` 文档化的 JSON 读取面（`portfolio_collector.py snapshots --date D`，仅 subprocess + JSON stdout，不调用账本内部接口、不接触 Supabase 凭据、失败时不回显其输出）；② `<INVESTRAG_ROOT>/01_sources/research/daily/latest_holdings.json` 只读 `positions_raw` 的 `code`/`name`；③ T2 已装配的 `holdings.deidentified_security_ids`（完全不读私有文件）。只读取 `code`/`name` 两个字段（测试用记录型映射证明）。`scripts/auction_engine.py` 在观察池装配的路径上调用持仓腿，结果新增 `holdings_note`：`source`（哪个读取器作答）、`coverage`（恒为 `unknown`）、`codes`、`freshness`（快照日期/confirmed/complete/provenance/时间戳等证据）、`distribution`（仅持仓代码的 `auction_pct` 与 `auction_volume_ratio` 的 n/min/median/max）、`missing_quotes`、`gaps`。全部读取器失败只记缺口、不中断竞价分析；成功作答的回退路径不会把更早读取器的失败写入顶层 `gaps`。显式 `--codes` 运行不触发任何持仓读取；`--fixture` 离线模式跳过 subprocess 读取器。
- **验证**：`python3 -m unittest discover -s tests -v` 43 项通过（离线、stdlib、无新增依赖）。隐私测试用常见字段形状的脏持仓 payload（假值：账户 ID、数量、成本、市值、盈亏、负债、券商、账户摘要、原始账户数组）分别注入三个读取器，并逐层扫描 `auction.json`、`auction.md` 与 `render_markdown(result)`（T6 待发消息的正文来源）：递归断言无私有键名（account/quantity/cost/market_value/pnl/profit/liability/broker/raw 等），且无任何脏 payload 独有标记值；另断言失败读取器不把 stdout/stderr 写进缺口、显式 `--codes` 从不触碰持仓读取器、全部读取器失败仍然退出 0 并给出明确缺口。真实数据实跑 2026-11-11（产物写临时目录）：1.1 秒完成，读取器① `portfolio-sync` 作答（`status=observed`、`date_confirmed=true`、`completeness=complete`），6 个脱敏代码，4 个有竞价数据、2 个无报价；`distribution` 的 `auction_pct` n=4（min -1.1942 / median -0.60805 / max 0.2097）、`auction_volume_ratio` n=4（min 0.7049 / median 0.7504 / max 0.88）；真实产物同样通过私有键扫描。
- **限制**：未直接调用 `portfolio_publication` 的匿名只读 RPC——按本任务约束，引擎只使用 `portfolio-sync` 文档化 JSON 接口且不持有凭据，因此发布域读取由该技能承担，`coverage` 始终为 `unknown`；持仓代码不参与 sentiment/sector 聚合（T4）、`holdings_note` 尚未渲染进 Markdown 契约（T5）、未做 Feishu 送达（T6）、未改 SKILL.md/OUTPUT_CONTRACT.md/registry（T5/T7）；同一代码在多份快照中出现时按六位代码去重并保留首个名称。

### a-share-auction-analysis — T2 标的池自动装配（[Issue #86](https://github.com/modeyang/modeSkills/issues/86)）

- **需求与实现**：没有显式代码清单时，`--today` 自动装配当日标的池：按 `target_trade_date` 字段（而非目录名）定位上一交易日闭环 `watchlist.json`，按 `holdings → core_candidates → bellwether → risk` 优先序读出四用途标的，去重后截断到 15 只。新增 `scripts/universe.py`：观察池根默认 `<INVESTRAG>/01_sources/research/daily/*/watchlist.json`，可用 `INVESTRAG_ROOT` 覆盖（无配置文件）；持仓腿只读 `holdings.deidentified_security_ids`（6 位脱敏代码），其余持仓字段一律不读取；6 位代码按前缀归一为 thscode（`6/9→.SH`、`0/3→.SZ`、`4/8→.BJ`，其中 `920xxx` 实为北交所已按 `symbol.search` 核实取 `.BJ`）；每个代码保留 `source_roles`（其出现过的全部用途，按优先序）。`scripts/auction_engine.py` 结果新增 `universe_source`（观察池路径、`target_trade_date`、`matched`、四用途计数、`unique`/`kept`/`truncated`），持仓行名称缺失时用快照名称补齐。降级路径统一写入 `gaps`：观察池缺失、目标日不匹配（含最新文件的 `target_trade_date`）、用途块 schema 冲突、缺 `items` 列表/条目缺 `code`、缺持仓块、代码无法归一、截断数量与原因；全不可用时沿用 `{"ok":false,"code":"universe-unavailable","message":...}` 信封退出 3，不伪造标的。
- **验证**：`python3 -m unittest discover -s tests -v` 25 项通过（离线、stdlib），含四用途来源标记与优先级顺序、去重确定性、15 只上限与截断计数、代码归一（含北交所）、无法归一记缺口、观察池缺失/过期/schema 冲突/缺持仓块降级、产物无私用持仓字段断言，以及 T1 的显式 `--codes`、退出码、产物独占与时延（<2 秒）回归。真实网络实跑 2026-11-11（晚于 09:30，产物写临时目录）：1.16 秒完成，定位 `2026-11-10/watchlist.json`，四用途计数 7/9/5/5，去重 22 只、保留 15 只、截断 7 只，15 只全部取得竞价数据，产物未入库。
- **限制**：本切片只做标的池装配与归一，持仓腿仍取自观察池脱敏 ID，未接入 `portfolio_publication` 发布域与 `latest_holdings` 回退（T3）；衍生指标（T4）、产物渲染契约与污染/降级门（T5）、Feishu 送达（T6）未包含；`quotes` 保持上游返回顺序，最终展示排序由 T5 决定；6 位代码归一为静态前缀映射，未做在线 symbol 校验。

### a-share-auction-analysis — T1 端到端骨架（[Issue #85](https://github.com/modeyang/modeSkills/issues/85)）

- **需求与实现**：新建技能目录 `skills-unified/01-investment/a-share-auction-analysis/`，提供单命令 `--today --codes <list|file>` 的垂直路径：`market calendar` 交易日门 → `market auction-snapshot --stage final` → 写入目标日目录的 `auction.json` / `auction.md`（默认 `user-data/<日期>/`）。`scripts/datasource.py` 是唯一外呼边界，`HithinkSource` 与 `FixtureSource` 实现同一协议，并在边界按白名单裁剪字段、丢弃 `last_price`/`open_price` 等连续竞价字段；`scripts/auction_engine.py` 负责门禁、结果字典（`schema_version`/`target_date`/`as_of`/`stage`/`data_status`/`degraded`/`request`/`universe`/`quotes`/`gaps` 等契约键）与产物落盘。退出码沿用架构契约：2 非交易日、3 输入不可用、4 上游不可用、5 产物已存在。
- **验证**：`python3 -m unittest discover -s tests -v` 10 项通过（离线 fixture、无网络），含端到端时延断言（< 2 秒）、结果零 `last_price` 断言、非交易日不落盘、已存在产物不覆盖；真实交易日 2026-11-11 实跑一次成功生成 4 只标的产物且标记 `degraded`（运行晚于 09:30），产物写入临时目录未入库。
- **限制**：本切片只做显式代码清单，`--codes` 需传 `600519.SH` 形式 thscode，代码归一/股票池/持仓合并（T2/T3）、衍生指标（T4）、产物渲染契约与污染门（T5）、Feishu 送达（T6）、`SKILL.md`/`OUTPUT_CONTRACT.md`/registry（T5/T7）均未包含；离线模式下目标日记为录制快照时间，`--today` 在 fixture 中回放录制日而非墙钟日。

### 工具链 — 统一任务变更记录到根 `CHANGELOG.md`

- **需求与实现**：仓库根 `AGENTS.md`、`docs/agents/skill-lifecycle.md` 已规定项目级记录写入 `CHANGELOG.md`，但 `git-task-sync` 与 `setup-glab-env` 额外引入 `CHANGELOGS.md`，造成同一次变更重复记录。两项技能统一改为只用根 `CHANGELOG.md`：`git-task-sync` 要求在「未发布」段追加需求、实现、验证、限制及 Issue/PR 链接并纳入精确 manifest；`setup-glab-env` 初始化根 `CHANGELOG.md`，已有文件保留，符号链接和非普通文件路径继续拒绝；`control-plane/registry.json` 中的技能描述同步修正。迁移规则：若旧 `CHANGELOGS.md` 内容已全部包含在 `CHANGELOG.md`，可删除旧文件；否则先合并独有内容，再删除。本次已将仓库旧 `CHANGELOGS.md` 的 4 条交付路径记录并入本段并删除旧文件。
- **验证**：setup-glab-env 11 项测试通过（含新增旧 `CHANGELOGS.md` 保留与不安全路径拒绝）；git-task-sync CLI 109 项测试通过；`tests/skill_harness` 38 项通过；`registry validate` 0 error / 0 warning；`lock update --write` 后 `lock check` `ok: true`、0 diff。
- **交付**：[PR #84](https://github.com/modeyang/modeSkills/pull/84)。
- **限制**：不自动改写其他仓库历史；外部项目若已经只有 `CHANGELOGS.md`，需按上述迁移规则处理后再使用新规则。

#### 迁移保留的旧 `CHANGELOGS.md` 记录

- 2026-11-10 `Migrate git-task-sync and record task changes` — 交付路径：`CHANGELOG.md`、`control-plane/profiles/agents/global.json`、`control-plane/profiles/projects/modeskills.json`、`control-plane/registry.json`、`control-plane/skills.lock.json`、`skills-unified/06-utilities/setup-glab-env/README.md`、`skills-unified/06-utilities/setup-glab-env/SKILL.md`、`skills-unified/06-utilities/setup-glab-env/scripts/setup.py`、`skills-unified/06-utilities/setup-glab-env/templates/gitlab-workflow.md`、`skills-unified/06-utilities/setup-glab-env/tests/test_setup_glab_env.py`、`skills-unified/06-utilities/git-task-sync/`。
- 2026-11-11 `Move agent-archive default output outside repositories` — 交付路径：`CHANGELOG.md`、`CHANGELOGS.md`、`skills-unified/03-agent-framework/agent-archive/README.md`、`skills-unified/03-agent-framework/agent-archive/SKILL.md`、`skills-unified/03-agent-framework/agent-archive/scripts/agent_archive/cli.py`、`control-plane/skills.lock.json`。
- 2026-11-11 `Open review PR for issue #80` — 交付路径：`CHANGELOG.md`、`CHANGELOGS.md`。
- 2026-11-11 `Complete review and mark PR #82 ready` — 交付路径：`CHANGELOG.md`、`CHANGELOGS.md`。

### agent-archive — 默认归档输出根外迁 ([Issue #80](https://github.com/modeyang/modeSkills/issues/80))

- **需求**：避免未传 `--output-dir` 的调用把逐字稿写回 Git 工作区；历史条目中 `user-data/agent-archive` 受忽略规则保护的说明按原文保留，但不再代表当前默认值。
- **实现**：CLI 默认输出根改为仓库外 `~/.agent-dailogues`，日期目录直接落在其下 `YYYY-MM-DD/`；`ArchiveWriter` 现有 `expanduser()` 负责展开 `~`，显式 `--output-dir` 仍优先。SKILL.md 与 README.md 说明用户级根、日期布局和换机器时自行准备目录，不将归档指向 Git 工作区。治理仅刷新 `control-plane/skills.lock.json`；`registry validate`/`lock check` 未要求改动 `control-plane/registry.json`，故保持原样。
- **验证**：`registry validate` 0 error / 0 warning；`lock update --write` 后 `lock check` `ok: true`、0 diff；`tests/skill_harness` unittest 38 项 OK；agent-archive 离线合成 pytest 34 passed。源码树用临时 `HOME` 的 `--dry-run` 验证默认 `~/.agent-dailogues/YYYY-MM-DD/` 与显式覆盖路径且无写入；不带 `--output-dir` 对 2026-11-09、2026-11-10 私有归档仅做 `--verify-checksums --json`，均返回 `verified: true`，未读取或展示归档内容。`profile resolve project/modeskills` 为 5710/8000 tokens（5 个技能）。
- **限制**：当前 harness CLI 不提供 `profile show`，已用 AGENTS.md/CI 的 `profile resolve` 检查预算；本机 08:20 调度命令两处显式传 `--output-dir`，因此其成功输出不能证明未传参时的新默认值；`~/.agents/skills/agent-archive` 仍指向含旧默认值的 checkout，本次未切换全局链接，需在 PR 合入和部署后更新；`~/.agent-dailogues` 仍含私有脱敏派生副本，不纳入任何 Git 工作区或远端。[PR #82](https://github.com/modeyang/modeSkills/pull/82) 已针对 `main` 打开、通过独立代码复核并标记 ready for review，包含 `Closes #80`；当前 3 项 CI 检查通过，PR 合入时关闭 issue。


### setup-glab-env — 初始化任务变更日志

- **需求与实现**：项目初始化新增根目录 `CHANGELOGS.md`；已有文件保留，符号链接及非普通文件路径会在远端标签写入前拒绝。生成的 GitLab 工作流模板要求 `/skill:git-task-sync` 为正常任务提交追加摘要并纳入显式清单。
- **验证与限制**：setup-glab-env 测试 9 项通过，使用 fake glab，没有写入 GitLab。未进行真实项目初始化。

### git-task-sync — 迁入 modeSkills 并纳入任务变更日志 ([modeSkills #76](https://github.com/modeyang/modeSkills/issues/76), [TechAlpha #85](https://github.com/modeyang/TechAlpha/issues/85))

- **需求与实现**：将 CLI、测试、技能说明和依赖清单迁入 `skills-unified/06-utilities/git-task-sync/`，加入 control-plane registry、global/project profiles 与锁文件；`/skill:git-task-sync` 的新任务提交前追加日期、摘要和交付路径到根目录 `CHANGELOGS.md`，并将日志列入显式清单。重试沿用原提交清单；TechAlpha 保留迁移指针。
- **验证与限制**：git-task-sync CLI 109 项、modeSkills harness 38 项、setup-glab-env 9 项测试通过；最新基线上 `registry validate` 为 0 errors/0 warnings，`lock check` 为 0 diff。测试没有推送真实远端。日志写入由 Skill 工作流完成，直接调用 CLI 仍要求显式更新并列出日志。

### quant-stock-selection — 控制面登记 ([登记 #77](https://github.com/modeyang/modeSkills/issues/77), [PR](https://github.com/modeyang/modeSkills/pull/78))

- **需求与实现**：技能 `skills-unified/01-investment/quant-stock-selection` 此前已入库但未登记控制面，导致 registry 出现未登记 warning。本次在 `control-plane/registry.json` 登记 `mode/quant-stock-selection`（`active`、`first_party`、`on_demand`、`01-investment`），metadata_hash 对技能目录树计算；不加入全局 profile，随后刷新 lockfile。
- **验证**：`registry validate` 0 error 0 warning，`lock update --write` 后 `lock check` 0 diff，harness 38 项测试通过。
- **限制**：纯登记变更，不改动技能实现与测试；登记前需创建跟踪 Issue 供后续回溯。

### finagent-monitor — 迁移、运行态外置与事实库瘦身 ([规格 #69](https://github.com/modeyang/modeSkills/issues/69), [T1 #70](https://github.com/modeyang/modeSkills/issues/70), [T2 #71](https://github.com/modeyang/modeSkills/issues/71), [T3 #72](https://github.com/modeyang/modeSkills/issues/72), [T4 #73](https://github.com/modeyang/modeSkills/issues/73), [PR #74](https://github.com/modeyang/modeSkills/pull/74))

- **需求与实现**：将 `finagent-monitor` 作为 `01-investment` 正式技能迁入，只导入源码、文档、测试与模板；所有运行时数据库、反馈权重、报告、日志、导出与归档统一迁到 `$HOME/.finagent`（`0700`），保留 `FINAGENT_DB_PATH`、`FINAGENT_WORKFLOW_DB`、`FINAGENT_REPORT_DIR` 等显式覆盖。事实库归档工具默认保留 60 天，先导出并校验 JSONL，再在单事务内删除、清理孤儿事件、修复代表帖引用并 `VACUUM`；同时扩展事实子表覆盖，并将死信队列外键改为 `ON DELETE SET NULL` 以保留重试状态。治理侧登记 `mode/finagent-monitor`（`active`、`first_party`、`on_demand`、`01-investment`），不加入全局 profile，刷新 lockfile。
- **验证**：技能 V3 测试 83 项、Dashboard 54 项、脚本 12 项（2 项因未安装 INVESTRAG harness 跳过）、根 CLI 2 项通过；新增 CLI 路径隔离测试验证默认 `~/.finagent`、显式覆盖和目录权限，新增归档 CLI 测试验证 dry-run、归档校验、控制态保留、死信保留、外键检查、体积下降和事务回滚。两轴代码审查后补修：移除源码内硬编码的私有持仓、修复 `INVESTRAG_ROOT` 默认路径、保留 `report_event_state` 控制态、为死信迁移增加表结构漂移护栏，并恢复归档/导出/状态目录的显式覆盖。`registry validate` 0 error（保留既有 `quant-stock-selection` 未登记 warning），`lock check` 0 diff，harness 38 项通过。生产迁移后 `PRAGMA integrity_check=ok`、`foreign_key_check` 为空；Dashboard `/api/health` 200，Python 3.11/3.14 `--no-report` 探针成功；保留 57,538 帖，删除 10,670 帖及其事实链，库 1,404 MB → 1,222 MB。新增跟踪文件凭据扫描（SLOCK 密钥、私钥、常见 token 形态）0 命中。服务重载后健康检查任务返回 `HEALTH OK`；推送任务未强制触发以避免重复推送；`v3-ingest` 仍因外部 `bird`/OpenCLI 获取失败退出 1，Dashboard 因此如实显示 `degraded`。
- **限制**：源仓库历史 DB blob 仍在 `.git`，历史重写不在本次范围；删除窗口丢失 `UNIQUE(source, source_post_id)` 去重标记，重扫同一窗口可能重新插入；首次生产瘦身使用的版本在补修前已顺带清理 997 条孤儿 `report_event_state`，代码现改为保留该控制态；当前部署仍指向集成 worktree，PR 合入 `main` 后需把全局软链与 launchd 路径改指主工作区；三个既有退出 127 任务和 `.skillclaw` 陈旧副本未修；未处理本机 Python 3.14 与调度 3.11 的兼容性差异。

### agent-archive — 评审修复 ([规格 #57](https://github.com/modeyang/modeSkills/issues/57), [Qoder #64](https://github.com/modeyang/modeSkills/issues/64))

- **需求与实现**：修复 JSON 凭据脱敏、Grok Bot blob 越界符号链接、MemHub 无效创建时间回退、Qoder 消息锚点、重复 SIGTERM 清理及 native 层名称一致性。
- **验证与限制**：离线合成测试覆盖上述回归；脱敏仍为尽力而为，Grok Bot SQLite blob 不支持并计入缺口，真实格式支持需经验证的样本数据；跨原子交换读取尚无代际固定协议。详见 [README](skills-unified/03-agent-framework/agent-archive/README.md)。

### agent-archive — 多源归档与治理收尾 ([规格 #57](https://github.com/modeyang/modeSkills/issues/57), [治理 #65](https://github.com/modeyang/modeSkills/issues/65))

- **需求与实现**：完成只读 MemHub 及授权检查（#59）、已知凭据脱敏（#60）、整代原子发布和校验（#61）、原生 JSONL 镜像（#62）、Grok Bot JSON 持久化（#63）和 Qoder 保守归日（#64）；注册 `mode/agent-archive`、加入默认全局部署配置并刷新治理锁。使用方式见 [SKILL.md](skills-unified/03-agent-framework/agent-archive/SKILL.md) 和 [README](skills-unified/03-agent-framework/agent-archive/README.md)。默认 `user-data/agent-archive` 受现有 Git 忽略规则保护。
- **验证与限制**：离线合成测试与 harness 治理检查通过；脱敏不能保证覆盖全部秘密，真实 Grok Bot 和 Qoder 格式未验收，原子替换依赖受支持的文件系统，详见各切片记录及 README。

### agent-archive — Qoder 保守归日 ([Issue #64](https://github.com/modeyang/modeSkills/issues/64))

- **需求与实现**：通过显式 Qoder 根目录读取 JSONL；仅在同文件同线程的前后时间边界有序且属于同一本地日时归档无时间戳结构事件，只标记日期、不虚构时刻；覆盖信息记录 fallback、无法归日数量及缺口。详见 [README](skills-unified/03-agent-framework/agent-archive/README.md)。
- **验证与限制**：离线合成测试覆盖线程、日界、首尾、无效和逆序边界、来源及脱敏；真实 Qoder 格式及 DST 边界未经验证，无法收敛的事件不归档。

### agent-archive — Grok Bot 本地持久化 ([Issue #63](https://github.com/modeyang/modeSkills/issues/63))

- **需求与实现**：支持通过 `--native-root grokbot=PATH` 读取 JSON blob 的 `value.entries`，按本地日窗口归档用户、助手及定时例行事件，只保留附件引用元数据；损坏和未知结构计入覆盖缺口。
- **验证与限制**：离线合成 fixture 覆盖日期边界、夏令时、分类、脱敏及缺口；实际 Grok Bot 格式尚未验证，不支持未知 SQLite blob。其他原生来源及整代原子发布仍待后续任务。

### agent-archive — 确定性脱敏与披露 ([Issue #60](https://github.com/modeyang/modeSkills/issues/60))

- **需求与实现**：扩展已有脱敏规则，覆盖 Cursor token、动态 webhook、二维码参数与 session cookie；写入前清理文本、元数据及路径，并在清单和 Markdown 中统一披露。
- **验证**：离线合成 fixture 的 archive pytest 全套 9 项通过，覆盖密钥注入、正常内容保留、路径和校验和。
- **限制**：规则只能识别已知形态，不能保证检出所有凭据；整代原子发布与其他数据源属于后续任务。

### agent-archive — 整代原子发布和离线校验 ([Issue #61](https://github.com/modeyang/modeSkills/issues/61))

- **需求与实现**：会话、索引及清单写入同级 staging，完整校验 SHA-256 后原子发布；支持 `--verify-checksums` 离线校验，失败保留原快照。详见 [README](skills-unified/03-agent-framework/agent-archive/README.md)。
- **验证**：合成离线 pytest 覆盖写入失败、校验失败、SIGTERM 清理及篡改检测。
- **限制**：替换现有目录依赖 macOS/Linux 文件系统原子交换；强杀或断电可遗留 staging，跨交换逐路径读取须自行协调；清单本身未认证。

### agent-archive — 原生 JSONL 镜像切片 ([Issue #62](https://github.com/modeyang/modeSkills/issues/62))

- **需求**：将 Pi、Codex、Workbuddy 的原生 JSONL 记录按本地日期纳入归档，与 MemHub 证据按时间合并，并暴露并发写入和来源信息。
- **实现**：加入固定三源白名单及 `--native-root SOURCE=PATH` 覆盖；记录按打开文件时的字节大小读取，报告增长 cutoff，跳过并计数未终止尾行，拒绝逃出批准根目录的符号链接。记录保留原始 JSONL 行及文件、行号和内容 SHA-256 provenance；MemHub/native 来源分别归档、不去重。沿用现有写入与脱敏行为，不加入 Qoder、Grok Bot 或生成代 staging。
- **验证**：agent-archive 离线合成 pytest 套件通过；所有 native 根目录均来自临时 fixture。
- **限制**：沿用既有脱敏规则；不保证清除所有秘密。


### control-plane — 清理退役技能登记，修复 CI

- **需求**：`registry validate` 在 main 及 PR 上失败，阻塞 skill-lifecycle / skill-harness / to-ontology release-check。根因是退役技能目录已移入 `skills-todo`，但 `registry.json` 仍以 `status: active` 登记其原路径。
- **实现**：删除 5 条路径已失效的登记（`mode/mx-finsearch`、`mode/mx-macrodata`、`mode/mx-stockpick`、`mode/adata`、`mode/hhxg-market`），条目数 22 → 17；刷新 `skills.lock.json`。校验器不对 `deprecated` 跳过路径检查，因此保留登记无法修好。
- **验证**：`registry validate` 0 error（1 warning：`quant-stock-selection` 未登记，历史遗留）；`lock check` 通过；`tests/skill_harness` 38 项通过，其中 `test_to_ontology_registration` 此前即为失败项。
- **限制**：`quant-stock-selection` 仍未登记，本轮仅保留 warning，未新增登记。

### to-ontology — 完成度分层与目标市场覆盖门禁

- **需求**：图谱常在目标市场零映射时仍被当作研究交付完成；业务归属、经济重要性与投资吸引力三类证据被混用。
- **实现**：在 [SKILL.md](skills-unified/01-investment/to-ontology/SKILL.md) 门禁新增完成度声明；[references/acceptance.md](skills-unified/01-investment/to-ontology/references/acceptance.md) 增加结构草图／业务映射版／投资研究版三层判据、目标市场零映射属交付异常、三类证据分开记录、候选处置台账字段；[references/method.md](skills-unified/01-investment/to-ontology/references/method.md) 第 10 节指针化。允许指数成分用于候选发现，但不得当作业务归属证据。
- **验证**：`scripts/acceptance.py` 0 失败；`python3 -m unittest discover -s tests` 210 项通过。仅文档与门禁契约变更，未改引擎行为，未新增 schema。
- **限制**：机器 coverage 仍不能证明库外候选已完整发现；目标市场零映射的自动判定尚未实现，目前依赖交付自检与人工验收。

### portfolio-sync — 直连发布与历史分叉恢复说明 ([PR #56](https://github.com/modeyang/modeSkills/pull/56))

- **需求**：明确直连 PostgreSQL 与离线 SQL/Management API 的权限边界；记录 TLS 根证书、本地目标指纹、时区化源日期和游标前历史恢复的安全步骤。
- **实现**：更新 [portfolio-sync SKILL.md](skills-unified/01-investment/portfolio-sync/SKILL.md)、[README](skills-unified/01-investment/portfolio-sync/README.md)、[操作指南](skills-unified/01-investment/portfolio-sync/references/operations.md) 与 [排障指南](skills-unified/01-investment/portfolio-sync/references/troubleshooting.md)；说明 URI 只在私有进程中解析为 libpq 环境变量，直连须使用 `verify-full` 和项目 CA；补充精确事件对账、隔离记录保留及历史补入授权门槛。增加 `.env.example` 与私有文件 `.gitignore`，并刷新技能锁文件；运行时脚本未改。
- **验证与限制**：本会话已通过直接 PostgreSQL 路径完成一次经授权的同步，并逐事件核验发布内容、时间戳、本地游标和当前快照；没有将账户或成交明细写入本记录。`registry validate` 通过（保留 1 条既有 `quant-stock-selection` 未注册警告）；此前锁检查发现已有 registry hash 漂移，刷新锁后 `lock check` 通过。此次交付为文档与防误提交配置更新，未运行测试。`portfolio_sync.py` 仍读取 `PG*` 环境变量，不直接接受 URI 参数；操作指南提供在内存解析 URI 的 wrapper。

### 技能目录调整 — 退役技能移入 skills-todo

- **需求**：整理项目目录，将不再纳入统一治理的技能移出托管目录并按类别同步。
- **实现**：删除 `skills-unified/01-investment/` 下的 `MX_FinSearch`、`MX_MacroData`、`MX_StockPick`、`adata`、`hhxg-market`；adata 技能保留在 `skills-todo/adata`（含 `src/` 与 `references/`，`.venv`/`.DS_Store` 仍被 gitignore）。`registry.json` 中对应条目保留（路径失效由后续治理清理），`skills.lock.json` 已刷新。
- **验证**：`scripts/skill_harness.py registry validate` 通过（0 errors，1 warning：未注册的 quant-stock-selection）；`lock check` 通过。

### invest-review — 盘后复盘迁移

- **需求**：将盘后复盘迁入项目并复用 portfolio-sync，见 [Issue #53](https://github.com/modeyang/modeSkills/issues/53)。
- **实现**：迁入手动触发的 [复盘技能](skills-unified/01-investment/invest-review/SKILL.md)，成交接口明确返回覆盖证据不足和冲突数量；明确冲突记录的局限、最新入口资格及历史复盘不得回退较新入口。
- **产物写入**：[写入脚本及契约](skills-unified/01-investment/invest-review/OUTPUT_CONTRACT.md) 校验 Agent 提供的证据和四份内容，保留原始快照与历史证据；允许已有日期目录，独占创建文件并在失败时回滚本次创建的文件。较新的持仓入口和旧文件受保护；两个链接分别原子替换，失败时尽力恢复，不保证成对原子性或并发安全。
- **独立审查修复**：现有 latest 日期不早于目标日时须满足完整适用证据契约；严格较旧的旧版入口可缺少来源或历史日终证据，仅用于日期比较，不作为历史分析证据。拒绝不安全链接、日期不一致、冲突证据和非有限 JSON 数字；链接恢复成功后删除本次文件以允许重试，恢复或回滚失败时提示人工检查。
- **验证与限制**：invest-review 合成测试 23 项通过，覆盖采集快照到写入及导入预览、历史证据、N/A、文件冲突和链接恢复、成交覆盖不足与冲突；harness 测试 38 项及 lock check 通过。当前采集器缺少可核验的日期覆盖、完整账户摘要和历史日终证据。Agent 仍负责验证证据及分析真实性；未使用真实账户或知识库验收。

### 项目级技能变更记录

- **需求**：统一记录技能功能的需求和实现，并将更新记录纳入开发流程。
- **实现**：建立本文件，在技能生命周期、Agent 规范和 PR 检查项中明确维护方式。
- **验证**：文档变更；不涉及技能运行行为。

## 已合并的近期技能变更

### portfolio-sync — 实现与技能声明集中维护

- **需求**：将采集、同步、发布契约与测试移入技能目录，兼容发布密钥编码、既有发布域和数字账户标识，并提供无需数据库密码的 SQL 批次方式。见 [Issue #48](https://github.com/modeyang/modeSkills/issues/48)。
- **实现**：在 [portfolio-sync](skills-unified/01-investment/portfolio-sync/) 中集中维护脚本、SQL、浏览器适配器和测试；支持密钥格式识别、发布域验证及经管理 API 核验的批次确认。见 [PR #49](https://github.com/modeyang/modeSkills/pull/49)。
- **验证与限制**：PR 的本地合成数据测试和 CI 通过；生产环境发布状态须另行核验，本机已知阻塞见技能操作指南。

### agent-archive — MemHub 归档首个切片 ([Issue #59](https://github.com/modeyang/modeSkills/issues/59), [规格 #57](https://github.com/modeyang/modeSkills/issues/57))

- **需求与实现**：新增 [agent-archive 技能](skills-unified/03-agent-framework/agent-archive/SKILL.md)，以只读事务和撤销授权即排除来源的规则归档 MemHub，支持本地日期窗口、dry-run、JSON 摘要及含 SHA-256 的清单。
- **验证**：纯离线合成 SQLite 测试 6 项通过；`registry validate` 通过、0 错误，2 条未登记技能警告（含本技能）。
- **限制**：仅实现 MemHub；沿用原型脱敏规则，不能保证覆盖所有秘密。文件逐个替换、清单最后发布，尚无整代原子发布；旧的未列入清单文件保留。原生来源和控制面登记由后续任务处理。
