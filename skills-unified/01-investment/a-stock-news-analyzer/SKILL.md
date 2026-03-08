---
name: "a-stock-news-analyzer"
description: "A股实时财经新闻获取与投资分析一体化工具。自动抓取市场快讯、财经新闻，通过LLM分析识别投资机会与风险，输出结构化分析报告。"
---

# A股新闻分析 Skill

实时获取财经新闻并利用 LLM 进行深度分析，识别 A 股市场投资机会与风险。

## 核心功能

1. **实时快讯抓取** - 从多个数据源获取实时财经快讯
2. **新闻批量获取** - 支持自定义来源批量抓取财经新闻  
3. **LLM 智能分析** - 利用大模型分析新闻，识别投资机会与风险
4. **结构化输出** - 生成 Markdown 格式的分析报告

## 环境配置

```bash
# 安装依赖
pip install requests beautifulsoup4 tqdm

# 配置环境变量
export DEEPSEEK_API_KEY="your_api_key"
```

## 使用方法

```bash
# 分析实时快讯
python -m a_stock_news_analyzer realtime

# 抓取财经新闻
python -m a_stock_news_analyzer crawl "https://finance.sina.com.cn/stock/"

# 完整分析流程
python -m a_stock_news_analyzer analyze

# 指定输出目录
python -m a_stock_news_analyzer analyze --output "./my_reports"

# 抓取财经新闻并指定输出目录
python -m a_stock_news_analyzer crawl "https://finance.sina.com.cn/stock/" --output "./crawled_news"
```

## 输出

生成包含以下内容的 Markdown 分析报告：
- 核心价值提炼
- 产业链影响分析
- 市场影响评估
- 历史参照
- 风险提示
- 后续跟踪建议
