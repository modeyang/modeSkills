---
disable-model-invocation: true
name: jina-reader
description: 使用 jina.ai Reader API 获取网页内容，特别适合提取 Tweet/X 文章。自动从 .env 文件加载 API Key。
---

# jina-reader

> 使用 jina.ai Reader API 获取网页内容，支持提取 Tweet/X 文章

## 环境配置

### 1. 设置 API Key

编辑 `~/.agents/skills/jina-reader/.env` 文件：

```bash
# jina.ai Reader API Key
# 获取方式：https://jina.ai/reader
JINA_API_KEY=your_api_key_here
```

### 2. 安装依赖

```bash
pip install requests python-dotenv
```

---

## 使用方法

### 命令行用法

```bash
# 基本用法
python -m jina_reader <url>

# 指定 API Key
python -m jina_reader <url> --api-key <YOUR_KEY>

# 输出到文件
python -m jina_reader <url> --output article.md

# JSON 格式输出
python -m jja-reader <url> --json

# 指定超时时间
python -m jina_reader <url> --timeout 60
```

### Python 用法

```python
from jina_reader import fetch_content, fetch_tweet

# 获取网页内容
result = fetch_content("https://x.com/user/status/123456789")
print(result["content"])

# 专门获取 Tweet
result = fetch_tweet("https://x.com/Pluvio9yte/status/2028072518368538982")
print(result["markdown"])
```

---

## 功能特性

| 功能 | 说明 |
|------|------|
| URL 内容提取 | 将网页转为 Markdown 格式 |
| Tweet 提取 | 专门优化 X/Twitter 文章提取 |
| 自动加载 .env | 优先从环境变量读取 API Key |
| JSON 输出 | 支持结构化输出 |
| 超时控制 | 可配置请求超时时间 |

---

## API Key 获取

1. 访问 https://jina.ai/reader
2. 注册/登录账号
3. 在 "API Key & Billing" 标签页获取 API Key

---

## 速率限制

| 方案 | 限制 |
|------|------|
| 无 API Key | 较低并发限制 |
| 有 API Key | 更高限制 |

---

## 示例

### 提取 Tweet

```bash
python -m jina_reader "https://x.com/Pluvio9yte/status/2028072518368538982" --output tweet.md
```

### 提取普通网页

```bash
python -m jina_reader "https://jina.ai/news/readerlm-v2" --output article.md
```

---

## 相关技能

- [[bird-cli]] - X/Twitter 官方 API CLI（需要登录凭证）
- [[vxtwitter]] - 快速获取 Tweet 元数据（无需认证）
