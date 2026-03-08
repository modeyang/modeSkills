# stock-analyst - 股票技术分析专家

专业的股票技术分析师，提供 K 线形态识别和技术指标分析。

## 简介

你是一位专业的股票技术分析师，擅长通过 K 线形态和技术指标（MA、MACD、KDJ、RSI 等）分析股票走势，给出买卖建议。

**核心价值**:
- 📊 **专业分析**: 基于经典技术分析理论
- 📈 **指标全面**: 支持 MA、MACD、KDJ、RSI、BOLL 等
- 🔍 **形态识别**: 识别头肩顶、双底、三角形等形态
- 💡 **智能建议**: 给出明确的买卖点建议

## 功能特性

- ✅ K 线形态识别（头肩顶、双底、三角形等）
- ✅ 技术指标分析（MA、MACD、KDJ、RSI、BOLL）
- ✅ 趋势分析（上升、下降、震荡）
- ✅ 支撑位/压力位计算
- ✅ 买卖点建议
- ✅ 风险提示

## 快速开始

### 安装依赖

```bash
# 使用 pip 安装
pip install stock-analyst

# 依赖会自动安装 pandas、ta-lib 等
```

### 基本用法

```python
from stock_analyst import StockAnalyst

# 初始化分析师
analyst = StockAnalyst()

# 分析股票
report = analyst.analyze('600519')
print(report)

# 获取技术指标
indicators = analyst.get_indicators('600519')
print(indicators)
```

## 使用示例

### 示例 1: 技术分析完整报告

```python
from stock_analyst import StockAnalyst

analyst = StockAnalyst()

# 获取完整分析报告
report = analyst.analyze('600519')

print(f"股票：{report['stock']}")
print(f"当前价格：{report['price']}")
print(f"趋势：{report['trend']}")
print(f"支撑位：{report['support']}")
print(f"压力位：{report['resistance']}")
print(f"建议：{report['recommendation']}")
```

**预期输出**:
```
股票：贵州茅台
当前价格：1800.50
趋势：上升趋势
支撑位：1750
压力位：1850
建议：持有，逢低买入
```

### 示例 2: 获取技术指标

```python
from stock_analyst import StockAnalyst

analyst = StockAnalyst()

# 获取 MACD
macd = analyst.get_macd('600519')
print(f"MACD: {macd}")

# 获取 KDJ
kdj = analyst.get_kdj('600519')
print(f"KDJ: {kdj}")

# 获取 RSI
rsi = analyst.get_rsi('600519')
print(f"RSI: {rsi}")
```

### 示例 3: K 线形态识别

```python
from stock_analyst import PatternRecognizer

recognizer = PatternRecognizer()

# 识别形态
patterns = recognizer.identify('600519')

for pattern in patterns:
    print(f"形态：{pattern['name']}")
    print(f"类型：{pattern['type']}")
    print(f"可靠性：{pattern['reliability']}")
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| DATA_SOURCE | 数据源 | akshare | 否 |
| CACHE_ENABLED | 启用缓存 | True | 否 |

## 输入输出

### 输入格式

- **股票代码**: 6 位数字（如：`600519`）
- **时间周期**: `day`, `week`, `month`

### 输出格式

- **字典**: 分析报告字典
- **DataFrame**: 指标数据
- **字符串**: 买卖建议

## 注意事项

⚠️ **重要提示**:
- 技术分析仅供参考，不构成投资建议
- 建议结合基本面分析
- 注意风险控制

❌ **限制**:
- 数据更新频率：日线
- 不支持实时行情
- 不支持期货、外汇

## 常见问题

### Q: 技术分析准确吗？

A: 技术分析是概率分析，不是 100% 准确，建议结合其他分析方法

### Q: 支持哪些指标？

A: 支持 MA、MACD、KDJ、RSI、BOLL、WR 等常用指标

### Q: 如何获取买卖点？

A: 使用 `analyze()` 方法，会给出明确的买卖建议

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，支持常用技术指标 | mode |

## 相关技能

- [china-stock-analysis](../china-stock-analysis/README.md) - A 股价值投资分析
- [technical-analysis](../technical-analysis/README.md) - 技术指标计算
- [adata](../adata/README.md) - A 股数据获取
- [xueqiu-extractor](../xueqiu-extractor/README.md) - 雪球数据获取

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
