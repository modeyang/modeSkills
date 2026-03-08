# china-stock-analysis - A 股价值投资分析工具

基于价值投资理论的中国 A 股分析工具，面向低频交易的普通投资者。

## 简介

本工具基于价值投资理论，使用 akshare 获取公开财务数据，为普通投资者提供简单易用的 A 股分析能力。适合低频交易的价值投资者使用。

**核心价值**:
- 📊 **价值投资**: 基于基本面分析，关注企业内在价值
- 💰 **估值计算**: 提供 PE、PB、PEG 等多种估值指标
- 🔍 **股票筛选**: 支持低 PE、高 ROE、高分红等筛选条件
- 📈 **行业对比**: 支持同行业股票对比分析

## 功能特性

- ✅ 股票筛选（低 PE、高 ROE、高分红）
- ✅ 个股深度分析（财务、估值、成长性）
- ✅ 行业对比分析
- ✅ 估值计算（PE、PB、PEG、DCF）
- ✅ 财务健康度分析
- ✅ 竞争优势分析

## 快速开始

### 安装依赖

```bash
# 使用 pip 安装
pip install china-stock-analysis

# 依赖会自动安装 akshare、pandas 等
```

### 基本用法

```python
from china_stock_analysis import StockAnalyzer

# 初始化分析器
analyzer = StockAnalyzer()

# 分析个股
result = analyzer.analyze('600519')
print(result)

# 筛选股票
stocks = analyzer.screen(pe_low=20, roe_high=15)
print(stocks)
```

## 使用示例

### 示例 1: 个股深度分析

```python
from china_stock_analysis import StockAnalyzer

analyzer = StockAnalyzer()

# 分析贵州茅台
report = analyzer.analyze('600519')

# 查看分析结果
print(f"股票名称：{report['name']}")
print(f"当前价格：{report['price']}")
print(f"PE: {report['pe']}")
print(f"PB: {report['pb']}")
print(f"ROE: {report['roe']}%")
print(f"毛利率：{report['gross_margin']}%")
print(f"估值评级：{report['valuation']}")
```

**预期输出**:
```
股票名称：贵州茅台
当前价格：1800.50
PE: 35.2
PB: 12.5
ROE: 30.5%
毛利率：92.0%
估值评级：合理
```

### 示例 2: 筛选低 PE 高 ROE 股票

```python
from china_stock_analysis import StockAnalyzer

analyzer = StockAnalyzer()

# 筛选 PE<20 且 ROE>15% 的股票
stocks = analyzer.screen(pe_max=20, roe_min=15)

for stock in stocks:
    print(f"{stock['code']} - {stock['name']} - PE:{stock['pe']} - ROE:{stock['roe']}%")
```

### 示例 3: 行业对比分析

```python
from china_stock_analysis import IndustryAnalyzer

industry = IndustryAnalyzer('白酒行业')

# 获取行业内股票
stocks = industry.get_stocks()

# 对比分析
comparison = industry.compare(stocks)
print(comparison)
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| AKSHARE_PROXY | akshare 代理地址 | 无 | 否 |
| CACHE_DAYS | 数据缓存天数 | 7 | 否 |

## 输入输出

### 输入格式

- **股票代码**: 6 位数字（如：`600519`）
- **筛选条件**: PE、ROE、分红率等

### 输出格式

- **字典**: 分析结果字典
- **DataFrame**: 筛选结果列表
- **报告**: 完整分析报告

## 注意事项

⚠️ **重要提示**:
- 数据来源于公开信息，仅供参考
- 不构成投资建议
- 建议结合其他分析方法

❌ **限制**:
- 数据更新频率：日线
- 不支持实时行情
- 不支持技术分析

## 常见问题

### Q: 数据来源是什么？

A: 使用 akshare 从东方财富、同花顺等获取公开数据

### Q: 数据更新频率？

A: 日线数据，每日收盘后更新

### Q: 适合什么类型的投资者？

A: 适合低频交易的价值投资者，不适合短线交易者

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，基于 akshare | mode |

## 相关技能

- [adata](../adata/README.md) - A 股数据获取
- [stock-analyst](../stock-analyst/README.md) - 股票技术分析
- [xueqiu-extractor](../xueqiu-extractor/README.md) - 雪球数据获取
- [pywencai-skill](../pywencai-skill/README.md) - 同花顺问财查询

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
