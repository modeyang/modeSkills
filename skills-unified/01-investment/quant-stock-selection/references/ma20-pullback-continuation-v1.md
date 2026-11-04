# `ma20-pullback-continuation-v1`：MA20趋势回踩再启动

## 定位

右侧趋势中继策略：先确认MA20/MA60上行与此前上涨，再等待缩量回踩MA20附近且未破坏趋势；T日重新站上MA5和前一日高点、收盘较强，并排除单日高潮。策略只产出技术候选，不提供交易指令。

所有阈值均为**研究启发式**，不是经回测证明的收益优势；实用前须按 `verification.md` 做样本外与成本检验。

## 单股序列输入

CLI 输入一个 JSON 对象：

```json
{
  "code": "600006.SH",
  "name": "示例公司",
  "as_of": "2026-09-29",
  "adjust": "forward",
  "bars": [
    {"date":"2026-06-01","open":10.0,"high":10.2,"low":9.9,"close":10.1,"volume":1000000,"amount":10100000}
  ],
  "provenance": []
}
```

`bars` 为同一复权口径的日线 OHLCV 序列；`amount` 可提供但本策略不读取。输入必须按日期严格递增且无重复；只用 `date <= as_of` 的记录，T日必须有完整K线。至少需要70根有效日线，以计算MA60趋势和其它窗口；所需字段缺失返回 `insufficient_data`。

## 特征与研究启发式

令T为 `as_of`，`ATR14` 为14日简单平均真实波幅（首日TR=H-L，之后TR=max(H-L, |H-前收|, |L-前收|)）。

| 条件 | 计算与阈值 |
|---|---|
| 趋势建立 | `MA20_T > MA60_T`、`MA20_T > MA20_(T-5)`、`MA60_T > MA60_(T-10)` |
| 前置上涨 | `(C_(T-6) / C_(T-26) - 1) >= 8%`，即回踩前20个交易日上涨至少8% |
| 回踩深度 | 前5日(T-5…T-1)最高价至最低价回撤为2%–15% |
| 回踩靠近MA20 | 回踩最低价距其所在日MA20为 `[-0.75, +1.50] × ATR14` |
| 缩量 | 回踩5日均量 / 回踩前20日均量 `<= 0.80` |
| 趋势保持 | 回踩5日收盘均高于各自MA60；回踩低点不低于所在日MA60减0.75×ATR14 |
| 右侧收复 | `C_T > MA5_T` 且 `C_T > H_(T-1)` |
| 强收盘 | 实体率 `abs(C-O)/(H-L) >= 0.60` 且 `CLV=(C-L)/(H-L) >= 0.75` |
| 非高潮 | T日涨幅 `<= 7%`、成交量/前20日均量 `<= 3.0`、`C_T/MA20_T-1 <= 12%` |

严格匹配要求以上条件全部成立。近似匹配要求趋势、前置上涨、趋势保持、两项右侧收复和非高潮成立；回踩深度放宽到1%–20%，MA20距离放宽到`[-1,+2]×ATR14`，缩量比放宽到1.0，强收盘放宽到实体率0.50且CLV 0.65。

## 输出 / StrategyReport

脚本的 `evaluate(payload) -> dict` 返回单标的 StrategyReport，包含 `status`、`candidates`、`coverage`、`limitations`，并在顶层保留契约 SignalRow 字段：`code`、`strategy_id`、`strategy_version`、`strict_match`、`near_match`、`technical_score`、`conditions`、`invalidation`、`provenance`。另含 `name`、`as_of`、`metrics`、`missing_fields`。`candidates` 仅在严格或近似匹配时含一个 SignalRow，否则为空；`coverage` 记录输入/截止日内/使用的K线数及排除的未来K线数。

`status` 为 `eligible`、`no_match`、`insufficient_data`、`invalid_data` 或 `invalid_input`。`conditions` 用 `true/false/null`；数据不足时未知条件为 `null`。技术分按条件加权，权重合计100：趋势15、前置上涨10、回踩深度10、靠近MA20 15、缩量10、趋势保持10、收复MA5 10、收复前高10、强收盘5、非高潮5。评分是条件覆盖度，不是上涨概率。

失效监测（仅用于信号生成后的跟踪，不回看未来数据）：收盘低于回踩最低价减0.5×信号日ATR14，或收盘低于MA60，或收盘低于MA20减1×ATR14。`invalidation` 会返回信号日可计算的参考价位。

## 使用与验证

```bash
python3 .agents/skills/quant-stock-selection/scripts/ma20_pullback_continuation.py --input series.json
python3 .agents/skills/quant-stock-selection/scripts/ma20_pullback_continuation.py --self-test
```

CLI 只读本地 JSON、向标准输出写 JSON，不请求网络、不读取 API Key。