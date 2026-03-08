# jina-reader - Jina 网页读取工具

使用 jina.ai Reader API 获取网页内容。

## 功能描述

基于 jina.ai Reader API 的网页读取工具，支持提取网页内容。

## 安装依赖

```bash
pip install requests
```

## 使用方法

```python
from jina_reader import JinaReader

reader = JinaReader()
content = reader.read('https://example.com')
```

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本 | mode |

## 相关技能

- [web-reader](../web-reader/README.md)
- [tavily-search](../tavily-search/README.md)

---

*最后更新：2026-03-06*
