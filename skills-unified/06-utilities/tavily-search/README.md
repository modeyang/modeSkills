# tavily-search - Tavily 网页搜索工具

Tavily Web Search 工具，提供网页搜索功能。

## 功能描述

基于 Tavily API 的网页搜索工具，提供快速准确的搜索结果。

## 安装依赖

```bash
pip install requests
```

## 使用方法

```python
from tavily_search import TavilySearch

search = TavilySearch(api_key='xxx')
results = search.search('query')
```

## 配置说明

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| TAVILY_API_KEY | API 密钥 | 无 | 是 |

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本 | mode |

## 相关技能

- [find-skills](../find-skills/README.md)
- [web-search](../web-search/README.md)

---

*最后更新：2026-03-06*
