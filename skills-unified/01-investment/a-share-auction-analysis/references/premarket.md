# 盘前准备与交接

目标日 **09:25 前**执行；晚于或等于 09:25 准备会记缺口。

## 来源清单

以 `tests/fixtures/premarket_manifest.json` 为格式，人工整理昨晚复盘 `review`、早报 `briefing` 和冻结观察池 `watchlist` 的来源清单。每项填写：

- `ref`：研究根目录内的相对路径（只用于计算 SHA-256，不复制正文）；
- `observed_at`（来源时点）、`published_at`、`target_date`：均带时区，须由使用者核实，不能用文件时间代替；
- 可选 `topics`：只允许中英文及间隔号，不填写账户或交易数据；
- 可选 `codes`：脱敏证券代码。

## 执行

```bash
export INVESTRAG_ROOT=/path/to/research
python3 scripts/premarket.py prepare --date 2026-11-11 --manifest /path/to/manifest.json
python3 scripts/premarket.py read --date 2026-11-11
```

准备时记录时间、目标日、每个来源的哈希和缺口，并给整个交接生成版本摘要；目标日不匹配、未提供或无效的来源单独记缺口。

- 加 `--prefetch`（或离线 `--fixture`）时同时预取前一交易日竞价基准与连板梯队存入交接；取不到只记缺口，不加时交接不含这两块，引擎回退到运行阶段并发获取。
- 文件只写私有缓存 `${XDG_CACHE_HOME:-~/.cache}/a-share-auction-analysis/premarket/`（目录 0700、文件 0600）；`--cache-dir` 可指定其他私有运行目录。
- 新进程 `read` 只读缓存并校验版本，不重读来源；准备需要 `--research-root` 或 `INVESTRAG_ROOT`。样例为合成数据。

## 引擎侧复用

引擎启动时读取默认私有缓存，将交接的缺失、过期或版本冲突记入报告缺口，其他独立输入照常运行。

- 交接中的前一日竞价基准与连板梯队优先复用；仅当其日期等于运行时推导的前一交易日，过期块在运行阶段重取并记缺口；等待不超过 1.5 秒引擎预算，超时记缺口、不编造。
- 交接主题和代码供调用方通过 `premarket.load()` 或 `read` 复用，当前不改变引擎观察池或报价计算。
- 自定义缓存时请设置 `XDG_CACHE_HOME`，使准备与引擎使用同一路径。
- 交接时间不替代竞价契约的 `observed_at`、`assembled_at` 或 `report_kind`。