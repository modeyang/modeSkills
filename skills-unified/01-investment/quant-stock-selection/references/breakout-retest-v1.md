# `breakout-retest-v1`：突破后缩量回踩再启动

## 定位

独立的右侧趋势延续策略：等待股价放量突破前高，随后缩量回踩并守住突破区/MA20，再由T日收复回踩高点确认续强。它只生成单股技术信号，不负责股票池、基本面、板块或消息复核。

## 输入与输出

实现：[`scripts/breakout_retest.py`](../scripts/breakout_retest.py)

```python
evaluate(payload: dict) -> dict
```

输入遵循共享契约的单股时间序列 JSON：`{as_of, code, name, adjust, bars}`。每根K线必须有 `{date, open, high, low, close, volume}`；`amount`可选且不参与计算。日期必须严格递增且无重复；晚于`as_of`的连续尾部K线会被排除，as_of必须有有效K线。历史价格使用输入声明的同一复权口径，`adjust`写入provenance。

报告包含`status`、`candidates`、`coverage`、`limitations`，以及可复算的`conditions`、`metrics`、`score`和`invalidation`。状态为：`eligible`、`no_match`、`invalidated`、`insufficient_data`或`invalid_input`。候选仅在`eligible`时写入`candidates`；本策略不产生近似匹配。

运行：

```bash
python3 .agents/skills/quant-stock-selection/scripts/breakout_retest.py --input one-stock.json
python3 .agents/skills/quant-stock-selection/scripts/breakout_retest.py --self-test
```

## 可测量条件

### 1. 近期放量突破

- T之前最近**2–15个交易日**内，寻找最近一次有效突破；信号日T本身不能充当突破日。
- 突破日收盘严格高于此前20日或60日最高价：`C_breakout > max(H[-N:])`。若同日同时满足，记录60日窗口。
- 突破日成交量至少为此前20日均量的**1.30倍**。
- 至少23根有效K线才能评估20日版本；历史足够时也评估60日版本。

### 2. 缩量浅回踩并守位

在突破后**10个交易日内、T之前**寻找回踩，回踩日支撑位定义为：

```text
support = max(突破位, 回踩日MA20)
```

回踩同时满足：

- 触及支撑区：`low <= support × 1.03`；
- 浅回撤：从突破日至回踩日的区间最高价至回踩最低价回撤不超过**12%**；
- 守住支撑：`low >= support × 0.97`且`close >= support`；
- 回踩窗口（截至回踩日，最多3根、且不早于突破次日）的平均成交量不高于突破日成交量的**80%**，且不高于突破前20日均量。

### 3. T日收复且未高潮

T日必须满足：

- `close > open`、`close > 前收`；
- `close > 突破位`、`close > 回踩日最高价`、`close >= MA20`；
- 收盘位置`CLV = (close-low)/(high-low) >= 0.60`；
- 非高潮：T日收盘涨幅不超过**7%**、盘中最高涨幅不超过**9%**，且收盘高于MA20不超过**10%**。

以上条件全部通过且没有已触发失效条件，`strict_match=true`。评分为明确的条件清单加权分（突破15、回踩触及10、浅回撤10、守位15、缩量15、T日收复15、非高潮10、未失效10；合计100），不是收益概率或经回测校准的概率。

## 失效条件

- 突破后任一收盘价低于突破位**3%以上**；
- 连续两日收盘低于各自MA20；
- T日收盘低于突破位或MA20。

已触发时状态为`invalidated`，报告会列出触发日期/原因。缺少历史K线、T日数据或OHLCV时返回`insufficient_data`；无有效突破或任一形态门槛未通过为`no_match`，不会将缺失值转成失败布尔值。

## 研究边界

所有百分比和窗口都是可解释的研究启发式，尚未校准为预测概率。实际使用前应按统一复权口径检验滑点、涨跌停、交易成本、样本外表现和参数敏感性；信号只是研究候选，不是买卖指令。
