# 微信文章 Unicode 路径解析（2026-05-22 实录）

## 问题

微信标题含 `？` 等Unicode字符（如"没有利空？为何大跌？"），opencli web read 输出的 saved 路径无法直接通过 shell 拼接访问。

**错误尝试**：
```bash
# ❌ 失败：目录存在但 ls/cat 均无法定位
ls /Users/yanggenxing/.hermes/web-articles/ | grep "没有利空"  # 无输出
cat "/Users/yanggenxing/.hermes/web-articles/没有利空？为何大跌？/没有利空？为何大跌？.md"  # 失败
```

**根因**：`opencli web read` 将文章保存到了**不同的实际目录**，而不是 `~/.hermes/web-articles/没有利空？为何大跌？/`。

## 解决：Python os.listdir 扫描

```python
import os
base = os.path.expanduser("~/.hermes/web-articles")

# 用关键词扫描所有条目
entries = [e for e in os.listdir(base) if '标题关键词' in e]
if not entries:
    print("未找到")
else:
    article_dir = os.path.join(base, entries[0])
    article_path = os.path.join(article_dir, entries[0] + '.md')
    with open(article_path, 'r', encoding='utf-8') as f:
        content = f.read()
```

## 本次实战

- 文章标题：`没有利空？为何大跌？`
- opencli 输出 saved 字段包含中文标题
- `os.listdir(base)` 能看到实际目录名：`封测厂商"疯狂"扩产，供应链却还没准备好`（上一次遗留的缓存条目）
- 本次文章实际也保存成功，但目录名与标题可能有细微差异

## 教训

1. **永远用 Python os.listdir** 扫描 web-articles 目录，不要假设目录名等于标题
2. opencli 的 `saved` 字段只是**元信息提示**，实际路径需要扫描确认
3. 微信文章的标题 `？` 本身不是障碍——opencli 确实保存了文件，只是目录名可能与标题有差异

## 防御

微信文章抓取后的标准读取流程：
```python
import os
base = os.path.expanduser("~/.hermes/web-articles")
all_entries = os.listdir(base)
# 按修改时间倒序，找最新的
all_entries.sort(key=lambda e: os.path.getmtime(os.path.join(base, e)), reverse=True)
latest = os.path.join(base, all_entries[0])
md_files = [f for f in os.listdir(latest) if f.endswith('.md')]
if md_files:
    article_path = os.path.join(latest, md_files[0])
    # read content
```
