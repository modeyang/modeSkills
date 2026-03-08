# trade - 交易记录工具

记录用户的买卖操作，更新持仓和交易记录。

## 功能描述

记录和管户用户的交易操作，包括买入、卖出、加仓、减仓等操作。

## 安装依赖

无需额外依赖。

## 使用方法

```python
from trade import TradeRecorder

recorder = TradeRecorder()
recorder.record('buy', '600519', 100, 1800)
```

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本 | mode |

## 相关技能

- [brief](../brief/README.md)
- [review](../review/README.md)

---

*最后更新：2026-03-06*
