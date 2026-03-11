# A 股集合竞价分析器 (Auction Analyzer)

> 交易日 9:25 集合竞价结束后，一键获取大盘竞价分析、板块表现、持仓预判

## 📊 功能特性

- **大盘竞价概览** - 涨跌分布、量能对比、资金流向
- **板块竞价排行** - 行业/概念板块竞价表现 TOP10
- **持仓竞价分析** - 结合用户持仓给出个股竞价情况
- **当天走势预判** - 基于竞价数据的开盘预判和操作建议

## 🚀 快速开始

### 1. 安装依赖

```bash
cd ~/clawd/skills/auction-analyzer
pip install -r requirements.txt
# 或
uv pip install -r requirements.txt
```

### 2. 配置（可选）

```bash
# 复制配置模板
cp references/config.example.json references/config.json

# 编辑配置（如需持仓分析）
# - 配置 holdings_file 指向你的持仓文件
# - 可选配置 jvquant_token 作为备用数据源
```

### 3. 运行分析

```bash
# 完整分析（推荐）
python3 scripts/auction_analyzer.py

# 仅大盘概览
python3 scripts/auction_analyzer.py --overview

# 仅板块分析
python3 scripts/auction_analyzer.py --sectors

# 仅持仓分析
python3 scripts/auction_analyzer.py --holdings

# JSON 输出（便于程序处理）
python3 scripts/auction_analyzer.py --json
```

## 📖 使用说明

### 最佳调用时间

**交易日 9:25-9:35** - 集合竞价结束后，连续竞价开始前

- 9:25 集合竞价结束，数据完整
- 9:30 连续竞价开始，预判有价值

### 输出示例

```
==================================================
📊 A 股集合竞价分析报告
时间：2026-03-09T09:25
数据源：adata
==================================================

【大盘竞价概览】
----------------------------------------
涨跌分布:
  🔴 上涨：2850 家 (57.0%)
  🟢 下跌：1950 家 (39.0%)
  ⚪ 平盘：200 家

涨跌幅分布:
  涨停：45 家  |  跌停：12 家
  +5% 以上：380 家  |  -5% 以下：210 家

市场情绪：乐观 🔺

【行业板块竞价排行】
----------------------------------------
🔺 领涨 TOP5:
  1. 半导体 (+3.20%)
  2. 人工智能 (+2.80%)
  3. 新能源 (+2.10%)
  4. 医药生物 (+1.50%)
  5. 消费电子 (+1.20%)

🔻 领跌 TOP5:
  1. 银行 (-1.80%)
  2. 房地产 (-1.50%)
  3. 煤炭 (-1.20%)
  4. 钢铁 (-0.90%)
  5. 建材 (-0.75%)

【持仓竞价分析】
----------------------------------------
  贵州茅台 600519: +1.20%
  宁德时代 300750: +2.50% ⚠️
  招商银行 600036: -0.50%

持仓整体：平均 +1.07%

【当天走势预判】
----------------------------------------
开盘预判：大概率高开
市场情绪：乐观 🔺
置信度：高

操作建议：✅ 持仓待涨，主线板块可适度加仓

==================================================
⚠️  以上分析仅供参考，不构成投资建议
==================================================
```

## 📁 目录结构

```
auction-analyzer/
├── SKILL.md                    # Skill 说明
├── README.md                   # 本文件
├── requirements.txt            # Python 依赖
├── scripts/
│   └── auction_analyzer.py     # 核心分析脚本
├── references/
│   ├── config.example.json     # 配置模板
│   ├── data-schema.md          # 数据结构说明
│   ├── jvquant-api.md          # jvQuant API 参考
│   └── holdings.example.json   # 持仓文件示例
└── assets/                     # 资源文件（可选）
```

## 🔧 配置说明

### 配置文件位置

按以下优先级查找：
1. `--config` 参数指定的路径
2. `references/config.json`
3. `~/.agent_tech/auction_analyzer_config.json`

### 配置项

```json
{
  "jvquant_token": "",          // jvQuant Token（备用数据源）
  "holdings_file": "~/.agent_tech/holdings.json",  // 持仓文件路径
  "cache_enabled": true,        // 是否启用缓存
  "cache_ttl_minutes": 5        // 缓存有效期（分钟）
}
```

### 持仓文件格式

```json
[
  {
    "code": "600519",
    "name": "贵州茅台",
    "shares": 100,
    "cost": 170.00
  }
]
```

## 📊 数据源

### 主要数据源：adata

- **优势**: 免费、无需 token、数据全面
- **安装**: `pip install adata`
- **文档**: https://adata.org

### 备用数据源：jvQuant

- **优势**: 专业量化数据接口
- **配置**: 需要 Token（可选）
- **文档**: 参考 `references/jvquant-api.md`

### 故障切换机制

脚本会自动尝试多个数据源：
1. 优先使用 adata
2. adata 失败时尝试 jvQuant
3. 所有数据源失败时返回错误

## ⚠️ 注意事项

1. **数据时效性**: 竞价数据仅在 9:25 后完整，其他时间调用会提示
2. **非交易日**: 休市日调用会提示非交易时段
3. **持仓文件**: 持仓分析为可选功能，需手动维护持仓文件
4. **投资建议**: 所有分析仅供参考，不构成投资建议

## 🤝 与 OpenClaw 集成

在 OpenClaw 中自动触发：

- 交易日 9:25-9:35 期间询问"集合竞价"、"竞价分析"
- 询问"今天预判"、"持仓竞价"、"板块竞价"

## 📝 更新日志

### v1.0.0 (2026-03-09)
- 初始版本发布
- 支持 adata 和 jvQuant 双数据源
- 大盘概览、板块排行、持仓分析、走势预判
- 多数据源容错机制

## 📄 License

MIT
