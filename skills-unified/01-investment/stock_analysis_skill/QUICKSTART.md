# 快速开始指南

## 📦 安装

1. 下载并解压 `stock_analysis_skill.zip`
2. 进入解压后的目录

```bash
unzip stock_analysis_skill.zip
cd stock_analysis_skill
```

## 🚀 三种使用方式

### 方式一：在Manus中使用（推荐）

直接向Manus Agent发送指令：

```
这是我的持仓截图，请帮我分析并生成买卖建议报告。
```

或者提供CSV文件：

```
我有一个持仓CSV文件，请使用持仓股票智能分析助手帮我分析。
```

### 方式二：独立运行Python脚本

```bash
# 安装依赖
pip install requests beautifulsoup4 pandas

# 准备持仓CSV文件（参考 examples/holdings_template.csv）
# 运行分析
python3 scripts/analyze_holdings.py --csv 你的持仓.csv --output ./结果
```

### 方式三：自定义集成

参考 `manus_prompt.md` 中的工作流程，将分析逻辑集成到您自己的系统中。

## 📋 CSV文件格式

```csv
股票代码,股票名称,持仓数量,成本价,最新价,盈亏比例
600105,永鼎股份,700,28.09,27.32,-2.75
600118,中国卫星,200,94.25,99.00,5.04
```

## 📊 输出文件

运行完成后，将生成以下文件：

- `analysis_report.md` - 完整的分析报告（主要输出）
- `stock_news.csv` - 个股新闻数据
- `market_news.txt` - 市场新闻汇总
- `opening_data.txt` - 开盘数据记录

## 💡 提示

1. 建议在交易日早上9:30后运行，以获取最新的集合竞价数据
2. 周末运行时，将重点分析周末新闻对下周开盘的影响
3. 可以定期运行（如每日、每周），跟踪持仓变化

## ⚠️ 免责声明

本工具生成的所有分析和建议仅供参考，不构成投资建议。股市有风险，投资需谨慎。
