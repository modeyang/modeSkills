# 持仓集中度分析指南

## 集中度风险概述

集中度风险是指投资组合中单一资产或单一行业占比过高，导致组合风险集中化。

### 单票集中度

**定义**: 单只股票市值占账户总市值的比例

**计算公式**:
```
单票集中度 = (单只股票持仓市值 / 账户总市值) × 100%
```

### 风险等级划分

| 单票占比 | 风险等级 | 颜色标识 | 建议 |
|----------|----------|----------|------|
| **< 10%** | 低风险 | 🟢 绿色 | 健康，可继续持有 |
| **10-15%** | 较低风险 | 🟢 绿色 | 正常范围 |
| **15-20%** | 中等风险 | 🟡 黄色 | 警惕，不建议继续增持 |
| **20-30%** | 较高风险 | 🟠 橙色 | 建议分批减持 |
| **> 30%** | 高风险 | 🔴 红色 | 必须减持，单票不应超过账户30% |

### 极端情况处理

```yaml
extreme_concentration:
  condition: "单票占比 > 50%"
  alert_level: "严重红色警告"
  risk_description: "账户过度依赖单只股票，一旦该股票大跌将造成巨额损失"
  required_action: "立即制定减持计划"
  action_plan:
    - phase_1: "减持至30%（分3批执行）"
    - phase_2: "继续减持至20%（分2批执行）"
    - timeline: "建议在2周内完成"
  historical_example:
    - "2021年某股民全仓茅台，从2600跌至1600，损失近40%"
```

## 行业集中度

**定义**: 单一行业所有股票市值占账户总市值的比例

### 行业配置建议

| 行业占比 | 风险等级 | 建议 |
|----------|----------|------|
| **< 20%** | 健康 | 正常配置 |
| **20-30%** | 轻度集中 | 警惕，关注行业风险 |
| **30-50%** | 中度集中 | 建议分散配置 |
| **> 50%** | 严重集中 | 必须分散 |

### 标准行业配置模型

```yaml
balanced_portfolio_model:
  core_holdings: "核心持仓 (40-50%)"
    - consumer_discretionary: "15-20%"
    - technology: "15-20%"
    - financials: "10-15%"
    - healthcare: "10-15%"

  satellite_holdings: "卫星持仓 (50-60%)"
    - other_sectors: "分散配置"
    - cash: "5-10% (机动资金)"

  risk_control:
    - "单一行业不超过30%"
    - "前3大行业总和不超过60%"
    - "相关性高的行业(如银行+保险)合计不超过35%"
```

## 集中度优化策略

### 策略1: 分批减持法

```python
def reduce_concentration_batch(holding, target_ratio, total_value):
    """
    分批减持单票集中度

    参数:
    - holding: 当前持仓 {"code": "600519", "quantity": 2000, "price": 1450}
    - target_ratio: 目标占比 (如0.20表示20%)
    - total_value: 账户总市值
    """
    current_concentration = (holding['quantity'] * holding['price']) / total_value

    if current_concentration > target_ratio:
        target_value = total_value * target_ratio
        target_quantity = int(target_value / holding['price'])
        reduce_quantity = holding['quantity'] - target_quantity

        # 分3批减持
        batch_size = reduce_quantity // 3

        return {
            'action': '分批减持',
            'total_reduce': reduce_quantity,
            'batches': [
                {'batch': 1, 'quantity': batch_size, 'timing': '立即'},
                {'batch': 2, 'quantity': batch_size, 'timing': '3日后'},
                {'batch': 3, 'quantity': reduce_quantity - 2*batch_size, 'timing': '1周后'}
            ]
        }
```

### 策略2: 盈利先减法

```python
def reduce_profitable_first(holdings):
    """
    优先减持盈利股票降低集中度
    """
    for holding in holdings:
        pnl_ratio = (holding['current_price'] - holding['cost']) / holding['cost']

        if pnl_ratio > 0.15:  # 盈利超过15%
            return {
                'stock': holding['code'],
                'action': '优先减持',
                'reason': f'盈利{pnl_ratio*100:.1f}%，锁定利润',
                'reduce_ratio': 0.30  # 减持30%
            }
```

### 策略3: 新股稀释法

```python
def dilute_with_new_stocks(current_concentration, new_stock_list):
    """
    通过买入新股稀释集中度
    """
    if current_concentration > 0.30:
        new_stocks_to_add = len(current_stocks)  # 增加相同数量新股

        return {
            'action': '分散投资',
            'new_stocks': new_stock_list[:new_stocks_to_add],
            'allocation': '平均分配至剩余70%仓位',
            'target': '将单票集中度稀释至20%以下'
        }
```

## 集中度预警系统

### 实时监控规则

```yaml
monitoring_rules:
  rule_1:
    name: "单票集中度实时监控"
    check_frequency: "每日收盘后"
    condition: "单票占比 > 25%"
    alert: "黄色提醒：建议制定减持计划"

  rule_2:
    name: "单票集中度紧急监控"
    check_frequency: "实时（盘中）"
    condition: "单票占比 > 35%"
    alert: "红色警告：必须减持"

  rule_3:
    name: "行业集中度监控"
    check_frequency: "每周五收盘后"
    condition: "单一行业占比 > 40%"
    alert: "黄色提醒：建议分散行业配置"
```

### 预警信号

```json
{
  "alert_type": "CONCENTRATION_WARNING",
  "severity": "HIGH",
  "timestamp": "2025-03-15 15:00:00",
  "details": {
    "stock": "600519",
    "concentration": "42%",
    "threshold": "20%",
    "excess": "22%",
    "risk_level": "高风险"
  },
  "recommended_actions": [
    "立即减持600519至少500股",
    "将集中度降至30%以内",
    "增持其他行业股票分散风险"
  ],
  "consequences": {
    "if_ignored": "一旦该股大跌20%，账户总亏损将超过8%",
    "historical_case": "2021年茅台从2600跌至1600，全仓投资者损失近40%"
  }
}
```

## 注意事项

1. **分散不等于平庸**: 合理集中优秀股票，但控制风险
2. **动态调整**: 根据市场环境调整集中度阈值
3. **相关性考虑**: 相关性高的股票（如银行+保险）合计计算集中度
4. **流动性考虑**: 小盘股集中度应更低（建议<15%）

---

**最后更新**: 2026-01-09
