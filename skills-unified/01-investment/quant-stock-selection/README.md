# quant-stock-selection

可复用的 A 股量化选股管线。编排、契约和各策略阈值以 [`SKILL.md`](SKILL.md) 与 `references/` 为准。本技能产出研究候选，不生成买卖指令。

本地板块面板由 [`scripts/build_sector_panel.py`](scripts/build_sector_panel.py) 组装。`v_daily_qfq` 的 `MAX(date)` 落后于 `--as-of` 时默认 fail-closed，stderr 保留原有同步说明，并追加一行 JSON：`local_latest_date`、`expected_as_of`、`recommended_cmd`（`hithink-finance data sync --format json`）、`sync_attempted`。显式 `--auto-sync` 才在远端行业批量请求之前调用 `run_hithink_cmd("data", "sync")`（`require_env_file`，超时 180 秒，无 `--sync-cmd`；离线测试用 `sync_runner` 注入）。同步后仍未覆盖 `as-of` 则非 0 退出且 `sync_attempted: true`。本地日期超前于 `as-of` 时不自动同步。`right_side_bull_alignment.py` 的集群摘要从同一 `sector-universe` 缓存的行业/概念成分反查，而不是只读一份无人生成的映射文件。

右侧多头并进见 [`references/right-side-bull-alignment-v1.md`](references/right-side-bull-alignment-v1.md)。批量扫描 JSON 保持原字段，并追加 `cluster_summary` 与 `cluster_meta_available`。有行业或概念标签时按结构命中输出 Top 15（行业按 `eligible_count` 降序、概念按 `eligible_count >= 3` 优先及 `eligible_share` 降序），含样本占比、`early_stage` 家数与 `fresh_eligible_count`（未因 `--quiet-days` 去重的首触发数）；无标签时列表为空。新增可选 `--quiet-days N`（`1..60`，按全市场交易日识别前置静默窗口，动态扩展回看窗口、对齐显式 `--max-ma5-bias` 与 `--min-turnover-yuan` 并防停牌跨日误判；批量未传 `--codes` 时倒序早停并对短历史记录 `quiet_window_incomplete_count`；单股 `--input` 仅外层标注 `repeat_trigger` 与 `prior_eligible_dates`）以及可选 `--sector-panel <JSON>` + `--sector-gate-mode {tag,filter}`（预校验同日、`provenance.membership.snapshot_dates`、重复代码及概念/L2 口径守卫，拒绝 `885*/886*.TI` 概念面板且缺失 `ma20_scope` 保持 `null`；零外部 I/O 复用 `sector_relative_strength.evaluate()`，多行业按 `sector_passed=True` 优先及未舍入 `momentum_score` 降序取优，有效行业不足 3 时 `filter` 模式 fail-closed 且 `coverage.sufficient=false`；顶层追加对称 `sector_gate` 摘要块，默认不传新参数时 100% 向后兼容）。

概念成分缓存增量同步由 [`scripts/sync_concept_constituents.py`](scripts/sync_concept_constituents.py) 负责（`885*/886*.TI`，默认 `~/Library/Caches/INVESTRAG/quant-stock-selection/sector-universe`）：`catalog_cn_concept.json` TTL 14 天、`constituents_<code>.json` TTL 7 天（空 `items: []` 自动重拉自愈），经 `run_hithink_cmd(..., require_env_file=True)` 原子写入；内置 19 项 `<=600` 核心细分 `CORE_CONCEPT_NAMES`（移除 `人工智能`/`芯片概念`/`DeepSeek概念` 大桶；目录缺失写 `core_concept_not_in_catalog:<name>` 告警）与 71 项共享宽篮/财报/地域/样式噪声表（与哨兵完全一致，纯 ASCII 词边界匹配）；`--boards-url` 强校验回环主机且非回环 fail-fast 退出 2、`--boards-json` 兼容顶层 JSON 数组或对象；空成分不覆写既有健康缓存并记 `empty_constituents:<code>`，超过 `MAX_CONCEPT_CONSTITUENTS = 600` 正常写入并记入 `oversized_count`/`oversized_codes`；`skip_fresh` 不进 `warnings`，`--dry-run` 输出至独立 `planned_codes`；最后一只不多余 `sleep`；双故障导致 0 选中且非 `--dry-run` 时返回 exit 1。下游 `right_side_bull_alignment.py` 与 `runtime_counter_trend_radar.py` 对概念成分缓存命中噪声表或 `len(items) > 600` 时跳过挂载标签（行业 `881*.TI` 与显式映射不受 600 限制）。

离线测试：

```bash
/opt/homebrew/bin/python3.11 -m unittest discover -s tests -p 'test_*.py'
```
