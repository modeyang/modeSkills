---
disable-model-invocation: true
name: a-share-auction-analysis
description: 09:26 定时任务读取 09:25 最终集合竞价快照并生成 A 股竞价速报；只输出脱敏代码与竞价字段，不输出数量、成本、市值、盈亏或账户信息。
---

# a-share-auction-analysis

在 09:26 用一条命令生成当日 A 股集合竞价速报。

## 触发时点

- 竞价最终状态在 **09:25**，定时运行在 **09:26**，连续竞价 **09:30** 开始。
- 09:30 之后才**启动**的运行属于**事后回放**（即使快照本身是 09:25 的）：产物标 `degraded: true`，只能按回放表述，不得当作 09:26 报告转述、转发或补发。

## 执行

### 第一段：盘前准备（目标日 09:25 前）

以 `tests/fixtures/premarket_manifest.json` 为格式，人工整理昨晚复盘 `review`、早报 `briefing` 和冻结观察池 `watchlist` 的来源清单：每项填写研究根目录内相对 `ref`、带时区的 `observed_at`（来源时点）、`published_at`、`target_date`，以及可选主题 `topics` 和脱敏证券代码 `codes`。主题只允许中英文及间隔号，不填写账户或交易数据；来源文件仅用于计算 SHA-256，不复制正文。来源时点与发布时间须由使用者核实，不能用文件时间代替。

```bash
export INVESTRAG_ROOT=/path/to/research
python3 scripts/premarket.py prepare --date 2026-11-11 --manifest /path/to/manifest.json
python3 scripts/premarket.py read --date 2026-11-11
```

准备时记录时间、目标日、每个来源的哈希和缺口，并给整个交接生成版本摘要；目标日不匹配、未提供或无效的来源单独记缺口。晚于或等于 09:25 准备会记缺口。加 `--prefetch`（或离线 `--fixture`）时同时预取前一交易日竞价基准与连板梯队存入交接，取不到只记缺口；不加时交接不含这两块，引擎回退到运行阶段并发获取。文件只写私有缓存 `${XDG_CACHE_HOME:-~/.cache}/a-share-auction-analysis/premarket/`（目录 0700、文件 0600）；`--cache-dir` 可指定其他私有运行目录。新进程 `read` 只读缓存并校验版本，不重读来源；准备需要 `--research-root` 或 `INVESTRAG_ROOT`。样例为合成数据。

### 第二段：竞价运行

引擎启动时读取默认私有缓存，将交接的缺失、过期或版本冲突记入报告缺口，其他独立输入照常运行。交接中的前一日竞价基准与连板梯队优先复用（仅当其日期等于运行时推导的前一交易日，过期块在运行阶段重取并记缺口，等待不超过 1.5 秒引擎预算，超时记缺口不编造）；交接主题和代码供调用方通过 `premarket.load()` 或 `read` 复用，当前不改变引擎观察池或报价计算；自定义缓存时请设置 `XDG_CACHE_HOME` 使准备与引擎使用同一路径。交接时间不替代竞价契约的 `observed_at`、`assembled_at` 或 `report_kind`。

```bash
cd skills-unified/01-investment/a-share-auction-analysis
python3 scripts/auction_engine.py --today             # 只出产物
python3 scripts/auction_engine.py --today --deliver   # 出产物并投递飞书群
```

- `--today` 是唯一必需参数；默认标的池取自观察池与脱敏持仓，需要指定时用 `--codes` / `--codes-file`。
- **预算**：引擎数据阶段 ≤1.5 秒，含可选投递的整条流程 ≤10 秒。超预算就**如实报告**（`timing.budget_status: over` + `gaps` 一条超预算说明，stderr 一行 `ℹ️`），不重试、不把耗时改小、不声称在窗口内完成。
- 产物写入 `user-data/<日期>/`；同日已有产物时拒绝覆盖。退出码见契约。

## 硬性规则

- **09:26 口径只属于 09:26 的运行**：分别记录观测、组装、运行、就绪四个时点；任一**不早于** 09:30 即 `diagnostic`，只作回看留档，不得以任何措辞描述成 09:26 报告，也不得发送。供应商未提供观测时间时写"未知"，不用组装时间冒充。
- **隐私边界**：持仓联动只允许出现 6 位脱敏代码与竞价分布；不输出、不记录账户 ID、数量、成本、市值、盈亏、负债、券商或原始账户数据。
- 价格只取竞价 final 快照，不用连续竞价价格；不给买卖建议、目标价或仓位指令。

产物结构、时点/污染门禁与退出码以 [OUTPUT_CONTRACT.md](OUTPUT_CONTRACT.md) 为唯一权威，本文件不复述。

仅供理论学习和理论练习使用，不构成投资建议。
