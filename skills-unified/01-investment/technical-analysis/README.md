# technical-analysis - 技术指标计算工具

Calculates technical indicators (MACD, RSI, Bollinger Bands, etc.) from market data.

## 简介

此工具提供技术指标计算功能，支持 MACD、RSI、BOLL、KDJ、WR 等常用技术指标的计算和分析。

**核心价值**:
- 📊 **指标全面**: 支持 20+ 种技术指标
- ⚡ **计算快速**: 优化的计算算法
- 📈 **可视化**: 支持指标图表展示
- 🔧 **易于集成**: 简单的 API 接口

## 功能特性

- ✅ 趋势指标（MA、MACD、ADX）
- ✅ 动量指标（RSI、KDJ、WR）
- ✅ 波动率指标（BOLL、ATR）
- ✅ 成交量指标（OBV、VOL）
- ✅ 指标组合分析
- ✅ 图表可视化

## 快速开始

### 安装依赖

```bash
# 使用 pip 安装
pip install technical-analysis

# 依赖会自动安装 pandas、ta-lib 等
```

### 基本用法

```python
from technical_analysis import TechnicalAnalyzer

# 初始化分析器
analyzer = TechnicalAnalyzer()

# 获取数据
data = analyzer.get_data('600519', start='2023-01-01')

# 计算 MACD
macd = analyzer.calculate_macd(data)
print(macd)

# 计算 RSI
rsi = analyzer.calculate_rsi(data, period=14)
print(rsi)

# 计算布林带
boll = analyzer.calculate_bollinger(data)
print(boll)
```

## 使用示例

### 示例 1: 计算 MACD

```python
from technical_analysis import TechnicalAnalyzer

analyzer = TechnicalAnalyzer()

# 获取数据
data = analyzer.get_data('600519')

# 计算 MACD
macd = analyzer.calculate_macd(data)

print(f"DIF: {macd['dif']}")
print(f"DEA: {macd['dea']}")
print(f"MACD: {macd['macd']}")
```

**预期输出**:
```
DIF: 12.34
DEA: 10.56
MACD: 3.56
金叉/死叉：金叉
```

### 示例 2: 计算 RSI

```python
from technical_analysis import TechnicalAnalyzer

analyzer = TechnicalAnalyzer()

# 获取数据
data = analyzer.get_data('600519')

# 计算 RSI（14 日）
rsi = analyzer.calculate_rsi(data, period=14)

print(f"RSI: {rsi}")

if rsi > 70:
    print("超买")
elif rsi < 30:
    print("超卖")
else:
    print("中性")
```

### 示例 3: 计算布林带

```python
from technical_analysis import TechnicalAnalyzer

analyzer = TechnicalAnalyzer()

# 获取数据
data = analyzer.get_data('600519')

# 计算布林带
boll = analyzer.calculate_bollinger(data)

print(f"上轨：{boll['upper']}")
print(f"中轨：boll['middle']}")
print(f"下轨：{boll['lower']}")
```

### 示例 4: 多指标组合分析

```python
from technical_analysis import TechnicalAnalyzer

analyzer = TechnicalAnalyzer()

# 获取数据
data = analyzer.get_data('600519')

# 计算多个指标
indicators = analyzer.calculate_all(data)

# 综合分析
analysis = analyzer.analyze(indicators)
print(f"趋势：{analysis['trend']}")
print(f"信号：{analysis['signal']}")
print(f"建议：{analysis['recommendation']}")
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| DATA_SOURCE | 数据源 | akshare | 否 |
| CACHE_ENABLED | 启用缓存 | True | 否 |

### 指标参数

| 指标 | 默认参数 | 说明 |
|------|---------|------|
| MACD | (12, 26, 9) | 快线、慢线、信号线 |
| RSI | 14 | 周期 |
| BOLL | (20, 2) | 周期、标准差倍数 |
| KDJ | (9, 3, 3) | 周期、K 平滑、D 平滑 |

## 输入输出

### 输入格式

- **股票代码**: 6 位数字（如：`600519`）
- **数据**: DataFrame 格式（包含 open, high, low, close, volume）

### 输出格式

- **字典**: 指标值
- **DataFrame**: 指标时间序列
- **字符串**: 分析建议

## 注意事项

⚠️ **重要提示**:
- 技术指标仅供参考，不构成投资建议
- 建议结合基本面分析
- 注意指标滞后性

❌ **限制**:
- 需要足够的历史数据
- 极端行情可能失真
- 不适用于所有市场环境

## 常见问题

### Q: 支持哪些指标？

A: 支持 MACD、RSI、BOLL、KDJ、WR、ADX、ATR、OBV 等 20+ 种指标

### Q: 数据从哪里获取？

A: 默认使用 akshare，也支持传入自定义数据

### Q: 如何可视化指标？

A: 使用 `plot()` 方法生成图表

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，支持常用技术指标 | mode |

## 相关技能

- [stock-analyst](../stock-analyst/README.md) - 股票技术分析
- [china-stock-analysis](../china-stock-analysis/README.md) - A 股价值投资分析
- [adata](../adata/README.md) - A 股数据获取
- [invest-master](../invest-master/README.md) - 量化交易基础设施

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

**技能评级**: ⭐⭐⭐⭐ 待评估  
**测试状态**: ⏳ 待测试  
**生产就绪**: 是

*最后更新：2026-03-06*
