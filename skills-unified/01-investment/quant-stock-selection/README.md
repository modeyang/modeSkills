# quant-stock-selection

可复用的 A 股量化选股管线。编排、契约和各策略阈值以 [`SKILL.md`](SKILL.md) 与 `references/` 为准。本技能产出研究候选，不生成买卖指令。

本地板块面板由 [`scripts/build_sector_panel.py`](scripts/build_sector_panel.py) 组装。`v_daily_qfq` 的 `MAX(date)` 落后于 `--as-of` 时默认 fail-closed，stderr 保留原有同步说明，并追加一行 JSON：`local_latest_date`、`expected_as_of`、`recommended_cmd`（`hithink-finance data sync --format json`）、`sync_attempted`。显式 `--auto-sync` 才在远端行业批量请求之前调用 `run_hithink_cmd("data", "sync")`（`require_env_file`，超时 180 秒，无 `--sync-cmd`；离线测试用 `sync_runner` 注入）。同步后仍未覆盖 `as-of` 则非 0 退出且 `sync_attempted: true`。本地日期超前于 `as-of` 时不自动同步。`right_side_bull_alignment.py` 的集群摘要从同一 `sector-universe` 缓存的行业/概念成分反查，而不是只读一份无人生成的映射文件。

右侧多头并进见 [`references/right-side-bull-alignment-v1.md`](references/right-side-bull-alignment-v1.md)。批量扫描 JSON 保持原字段，并追加 `cluster_summary` 与 `cluster_meta_available`。有行业或概念标签时按命中 `eligible` 家数降序给出 Top 15，含样本占比和 `early_stage` 家数；无标签时列表为空。

离线测试：

```bash
/opt/homebrew/bin/python3.11 -m unittest discover -s tests -p 'test_*.py'
```
