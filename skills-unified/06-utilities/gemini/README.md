# gemini - Gemini CLI 工具

Gemini CLI for one-shot Q&A, summaries, and generation.

## 功能描述

Gemini CLI 工具，用于问答、摘要和生成。

## 安装依赖

```bash
pip install google-generativeai
```

## 使用方法

```python
from gemini import GeminiCLI

cli = GeminiCLI(api_key='xxx')
result = cli.ask('question')
```

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本 | mode |

## 相关技能

- [LLM](../LLM/README.md)
- [web-reader](../web-reader/README.md)

---

*最后更新：2026-03-06*
