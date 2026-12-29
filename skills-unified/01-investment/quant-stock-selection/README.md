# quant-stock-selection

可复用的 A 股量化选股管线。编排、契约和各策略阈值以 [`SKILL.md`](SKILL.md) 与 `references/` 为准。本技能产出研究候选，不生成买卖指令。

本地板块面板由 [`scripts/build_sector_panel.py`](scripts/build_sector_panel.py) 组装。`v_daily_qfq` 的 `MAX(date)` 落后于 `--as-of` 时默认 fail-closed，stderr 保留原有同步说明，并追加一行 JSON：`local_latest_date`、`expected_as_of`、`recommended_cmd`（`hithink-finance data sync --format json`）、`sync_attempted`。显式 `--auto-sync` 才在远端行业批量请求之前调用 `run_hithink_cmd("data", "sync")`（`require_env_file`，超时 180 秒，无 `--sync-cmd`；离线测试用 `sync_runner` 注入）。同步后仍未覆盖 `as-of` 则非 0 退出且 `sync_attempted: true`。本地日期超前于 `as-of` 时不自动同步。`right_side_bull_alignment.py` 的集群摘要从同一 `sector-universe` 缓存的行业/概念成分反查，而不是只读一份无人生成的映射文件。

右侧多头并进见 [`references/right-side-bull-alignment-v1.md`](references/right-side-bull-alignment-v1.md)。批量扫描 JSON 保持原字段，并追加 `cluster_summary` 与 `cluster_meta_available`。有行业或概念标签时按命中 `eligible` 家数降序给出 Top 15，含样本占比和 `early_stage` 家数；无标签时列表为空。

概念成分缓存增量同步由 [`scripts/sync_concept_constituents.py`](scripts/sync_concept_constituents.py) 负责（`885*/886*.TI`，默认 `~/Library/Caches/INVESTRAG/quant-stock-selection/sector-universe`）：`catalog_cn_concept.json` TTL 14 天、`constituents_<code>.json` TTL 7 天，经 `run_hithink_cmd(..., require_env_file=True)` 原子写入；内置 22 项实测存在的 `CORE_CONCEPT_NAMES`（目录缺失则写 `core_concept_not_in_catalog:<name>` 告警）与 65 项宽篮/财报/地域/样式噪声表（纯 ASCII 词边界匹配，避免误杀 `Starlink`/`EAST`/`人工智能`/`军工`/`芯片概念`/`共封装光学(CPO)`/`DeepSeek概念`）；`--boards-url` 强校验回环主机、`--boards-json` 兼容顶层 JSON 数组或对象；空成分不覆写既有健康缓存并记 `empty_constituents:<code>`；`skip_fresh` 不进 `warnings`，`--dry-run` 将待拉列表输出至独立 `planned_codes` 字段；最后一只拉取后不多余 `sleep`；双故障导致 0 选中且非 `--dry-run` 时返回 exit 1。下游 `right_side_bull_alignment.py` 与 `runtime_counter_trend_radar.py` 对概念成分缓存命中噪声表或 `len(items) > 250` 时跳过挂载标签（行业 `881*.TI` 与显式映射不受 250 限制）。

离线测试：

```bash
/opt/homebrew/bin/python3.11 -m unittest discover -s tests -p 'test_*.py'
```
