# WeChat Intake: opencli web read CLI (2026-05-19 验证)

## 结论

`opencli web read --url <wechat_url>` 可绕过微信封锁，成功提取文章内容。

**web_extract 结果**: `Blocked: URL targets a private or internal network address`
**opencli web read 结果**: ✅ 成功，6KB 内容

## 正确调用方式

```bash
# ✅ 正确（--url 是必须的）
opencli web read --url "https://mp.weixin.qq.com/s/XXXXXXXXXXXX"

# ❌ 错误：缺少 --url flag
opencli web read "https://mp.weixin.qq.com/s/XXXXXXXXXXXX"
```

## 输出位置

文章保存到 `~/.hermes/web-articles/`（**不是** `~/agent_knb/web-articles/`，后者是旧路径）：

```
~/.hermes/web-articles/{文章标题}/{文章标题}.md
```

## 读取方法（重要：Unicode路径处理）

微信标题常含 `？` 等Unicode字符，直接 shell 拼接路径会失败。

**✅ 正确：用 Python os.listdir 查找**
```python
import os
base = os.path.expanduser("~/.hermes/web-articles")
entries = [e for e in os.listdir(base) if '标题关键词' in e]
article_dir = os.path.join(base, entries[0])
article_path = os.path.join(article_dir, entries[0] + '.md')
with open(article_path, 'r', encoding='utf-8') as f:
    content = f.read()
```

**❌ 错误：直接 cat Unicode 路径**
```bash
cat "~/.hermes/web-articles/没有利空？为何大跌？/没有利空？为何大跌？.md"  # 失败
```

## 后续处理

原始文件复制到 INVESTRAG：
```bash
cp "/Users/yanggenxing/.hermes/web-articles/{标题}/{标题}.md" \
  "/Users/yanggenxing/INVESTRAG/01_sources/raw/transcripts/wechat_{日期}_{标题}.md"
```
