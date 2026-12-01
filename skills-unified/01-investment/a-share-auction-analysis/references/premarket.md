# 盘前准备与交接

在目标日 09:25 前准备，来源格式见 `tests/fixtures/premarket_manifest.json`。清单的 `review`、`briefing`、`watchlist` 分别声明相对来源路径 `ref`、目标日 `target_date`、来源时点 `observed_at`、可信发布时间 `published_at`，可选主题 `topics`、脱敏代码 `codes`、300 字以内的 `summary`。`review.summary` 填昨夜市场基线，`briefing.summary` 填早报可验证变量；不要填写账户或持仓明细。

```bash
export INVESTRAG_ROOT=/path/to/research
python3 scripts/premarket.py prepare --date 2026-11-11 --manifest /path/to/manifest.json --prefetch
python3 scripts/premarket.py read --date 2026-11-11
```

准备过程读取研究根目录的观察池，筛选目标日、可信发布/冻结时点早于 09:25 且不晚于准备时刻的最新版本，保留核心候选、风向标、风险、持仓用途与去重代码。基准、梯队由 `--prefetch` 在盘前读取，失败记缺口。运行态交接按内容摘要保存在 `user-data/<日期>/`，可配置 `--cache-dir` 或 `XDG_CACHE_HOME`，目录 0700、文件 0600；每版记录目标日、`published_at`、来源哈希、快照与整体 `version`。版本文件不应被事后修改，声明时间本身不能证明源文件未被改写。

新会话读取内容校验通过、目标日相符、交接 `published_at` 不晚于 09:25 的最新版本；同一最新发布时间存在不同版本则拒绝选择。竞价实时路径只读此交接，不重新读取研究目录、基准或梯队；缺失和过期记录缺口。历史离线 `--fixture` 回放兼容从夹具目录读取旧观察池与基准，不适用于实时行情。交接时间不替代行情市场观测时间与接口响应组装时间。
