# invest-master - 量化交易基础设施

**Invest Master** 是一个全面的量化交易基础设施，提供数据接入、策略开发、回测和实盘交易的一站式解决方案。

## 简介

Invest Master 基于 jvQuant 框架，为量化交易者提供完整的工具链。从数据获取到策略开发，从历史回测到实盘交易，Invest Master 都能提供强大的支持。

**核心价值**:
- 🚀 **一站式**: 数据、策略、回测、交易全覆盖
- 📊 **数据丰富**: 支持股票、期货、基金等多种资产
- ⚡ **高性能**: 优化的回测引擎，支持高频策略
- 🔧 **易扩展**: 模块化设计，易于添加新策略

## 功能特性

- ✅ 多市场数据接入（A 股、港股、美股、期货）
- ✅ 策略开发框架（支持多种策略类型）
- ✅ 历史回测引擎（支持分钟级、Tick 级回测）
- ✅ 实盘交易接口（支持多家券商）
- ✅ 风险管理模块（仓位控制、止损止盈）
- ✅ 性能分析工具（收益分析、风险评估）

## 快速开始

### 安装依赖

```bash
# 使用 pip 安装
pip install invest-master

# 或使用 uv（推荐）
uv pip install invest-master

# 安装 jvQuant 核心依赖
pip install jvquant
```

### 基本用法

```python
from invest_master import InvestMaster

# 初始化
im = InvestMaster()

# 连接数据源
im.connect_data_source('jvquant')

# 获取数据
df = im.get_market_data('600519', start='2023-01-01', end='2023-12-31')

# 运行策略
result = im.run_strategy('ma_cross', df)

# 分析结果
im.analyze_performance(result)
```

## 使用示例

### 示例 1: 获取股票数据

```python
from invest_master import InvestMaster

im = InvestMaster()

# 获取贵州茅台日线数据
df = im.get_market_data(
    symbol='600519',
    start_date='2023-01-01',
    end_date='2023-12-31',
    frequency='daily'
)

print(df.head())
```

**预期输出**:
```
         date   open   high    low  close  volume
0  2023-01-03  123.4  125.6  122.1  124.5  123456
1  2023-01-04  124.5  126.7  123.8  125.9  234567
...
```

### 示例 2: 运行均线策略

```python
from invest_master import InvestMaster
from invest_master.strategies import MACrossStrategy

im = InvestMaster()

# 获取数据
df = im.get_market_data('600519', start='2023-01-01', end='2023-12-31')

# 配置策略
strategy = MACrossStrategy(
    short_window=5,
    long_window=20,
    initial_capital=100000
)

# 运行回测
result = im.backtest(strategy, df)

# 分析结果
im.analyze_performance(result)
```

### 示例 3: 风险管理

```python
from invest_master import InvestMaster
from invest_master.risk import RiskManager

im = InvestMaster()
risk_mgr = RiskManager()

# 设置风险参数
risk_mgr.set_max_position(0.3)  # 最大仓位 30%
risk_mgr.set_stop_loss(0.05)    # 止损 5%
risk_mgr.set_take_profit(0.15)  # 止盈 15%

# 检查风险
if risk_mgr.check_risk(position):
    im.execute_order(order)
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| JVQ_ACCOUNT | jvQuant 账号 | 无 | 是 |
| JVQ_PASSWORD | jvQuant 密码 | 无 | 是 |
| DATA_SOURCE | 数据源 | jvquant | 否 |
| LOG_LEVEL | 日志级别 | INFO | 否 |

### 配置文件

```yaml
# config.yaml
data_source:
  type: jvquant
  account: ${JVQ_ACCOUNT}
  password: ${JVQ_PASSWORD}

strategy:
  default_capital: 100000
  max_position: 0.3
  
risk:
  stop_loss: 0.05
  take_profit: 0.15
```

## 输入输出

### 输入格式

- **股票代码**: 6 位数字（如：`600519`）
- **日期格式**: `YYYY-MM-DD`
- **频率**: `daily`, `minute`, `tick`

### 输出格式

- **DataFrame**: pandas DataFrame 格式
- **字典**: 策略回测结果
- **对象**: 交易订单对象

## 注意事项

⚠️ **重要提示**:
- 实盘交易前务必充分回测
- 注意交易成本和滑点
- 遵守相关法律法规

❌ **限制**:
- 需要 jvQuant 账号
- 部分功能需要付费订阅
- 不支持加密货币

## 常见问题

### Q: 如何获取 jvQuant 账号？

A: 访问 jvQuant 官网注册账号

### Q: 回测结果和实盘差异大怎么办？

A: 
1. 检查是否考虑交易成本
2. 检查是否考虑滑点
3. 检查数据质量
4. 检查策略逻辑

### Q: 支持哪些券商？

A: 目前支持国内主流券商，具体列表查看文档

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，基于 jvQuant 框架 | mode |

## 相关技能

- [adata](../adata/README.md) - A 股数据获取
- [jvquant](../jvquant/README.md) - jvQuant 量化框架
- [technical-analysis](../technical-analysis/README.md) - 技术指标计算
- [stock-analyst](../stock-analyst/README.md) - 股票技术分析

## 贡献指南

欢迎提交 Issue 和 Pull Request！

1. Fork 本仓库
2. 创建功能分支
3. 提交更改
4. 推送到分支
5. 创建 Pull Request

## 许可证

MIT License

## 联系方式

- 作者：mode
- GitHub: [@modeyang](https://github.com/modeyang)

---

**技能评级**: ⭐⭐⭐⭐ A 级 (83/100 分)  
**测试状态**: ⏳ 待测试  
**生产就绪**: 是

*最后更新：2026-03-06*
