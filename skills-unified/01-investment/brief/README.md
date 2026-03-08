# brief - 投资简报生成工具

生成每日投资简报，为投资者提供市场概览、持仓分析和操作建议。

## 简介

此工具自动生成每日投资简报，包含市场概览、持仓分析、热点追踪和操作建议，帮助投资者快速了解市场动态。

**核心价值**:
- 📊 **市场概览**: 快速了解市场整体情况
- 💼 **持仓分析**: 分析当前持仓表现
- 🔥 **热点追踪**: 追踪市场热点和机会
- 💡 **操作建议**: 提供投资建议

## 功能特性

- ✅ 市场概览（指数、涨跌统计）
- ✅ 持仓分析（收益、风险）
- ✅ 热点追踪（板块、概念）
- ✅ 操作建议（买入、卖出、持有）
- ✅ 自动生成简报
- ✅ 支持多种格式输出

## 快速开始

### 安装依赖

```bash
# 使用 pip 安装
pip install brief
```

### 基本用法

```python
from brief import BriefGenerator

# 初始化生成器
generator = BriefGenerator()

# 生成简报
brief = generator.generate()

# 查看简报
print(brief)
```

## 使用示例

### 示例 1: 生成每日简报

```python
from brief import BriefGenerator

generator = BriefGenerator()

# 生成今日简报
brief = generator.generate(date='2026-03-06')

print(brief)
```

**预期输出**:
```
════════════════════════════════════
📊 投资简报 - 2026-03-06
════════════════════════════════════

【市场概览】
上证指数：3000.00 (+1.0%)
深证成指：10000.00 (+1.5%)
创业板指：2000.00 (+2.0%)

涨跌统计：
上涨：3000 家
下跌：1500 家
涨停：50 家
跌停：5 家

【持仓分析】
总市值：100,000 元
今日收益：+2,000 元 (+2.0%)
累计收益：+10,000 元 (+11.1%)

【热点追踪】
热门板块：
1. 人工智能 (+5.0%)
2. 新能源 (+3.5%)
3. 消费 (+2.0%)

【操作建议】
1. 贵州茅台：持有
2. 宁德时代：加仓
3. 招商银行：减持

════════════════════════════════════
```

### 示例 2: 持仓分析

```python
from brief import BriefGenerator

generator = BriefGenerator()

# 分析持仓
analysis = generator.analyze_holdings([
    {'code': '600519', 'name': '贵州茅台', 'cost': 1500, 'current': 1800},
    {'code': '300750', 'name': '宁德时代', 'cost': 200, 'current': 220}
])

print(analysis)
```

### 示例 3: 导出简报

```python
from brief import BriefGenerator

generator = BriefGenerator()

# 生成简报
brief = generator.generate()

# 导出为 Markdown
generator.export_markdown(brief, 'brief.md')

# 导出为 PDF
generator.export_pdf(brief, 'brief.pdf')
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| HOLDINGS_FILE | 持仓文件路径 | ./holdings.json | 否 |
| OUTPUT_FORMAT | 输出格式 | text | 否 |

### 持仓文件格式

```json
{
  "holdings": [
    {
      "code": "600519",
      "name": "贵州茅台",
      "cost": 1500,
      "shares": 100
    }
  ]
}
```

## 输入输出

### 输入格式

- **持仓列表**: 股票列表和成本价
- **日期**: 简报日期

### 输出格式

- **文本**: 纯文本简报
- **Markdown**: Markdown 格式
- **PDF**: PDF 文档

## 注意事项

⚠️ **重要提示**:
- 简报仅供参考，不构成投资建议
- 数据可能有延迟
- 建议结合其他分析

❌ **限制**:
- 数据更新频率：日线
- 不支持实时行情
- 建议仅供参考

## 常见问题

### Q: 如何更新持仓？

A: 编辑 holdings.json 文件

### Q: 简报多久生成一次？

A: 建议每日收盘后生成

### Q: 支持自定义模板吗？

A: 支持，使用 `set_template()` 方法

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，支持简报生成 | mode |

## 相关技能

- [scan](../scan/README.md) - 市场扫描与推荐
- [review](../review/README.md) - 周期性复盘分析
- [trade](../trade/README.md) - 交易记录
- [china-stock-analysis](../china-stock-analysis/README.md) - A 股价值投资分析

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
