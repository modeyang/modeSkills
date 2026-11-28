# mmx vision vs tesseract 工具选择与命名差异（2026-05-14）

## 工具选择

| 工具 | 适用场景 | 局限性 |
|------|---------|--------|
| `mmx vision describe` | **首选** — 持仓表、产业链图、新闻截图；输出JSON含`content`字段 | 需要解析JSON；中文识别偶有错别字 |
| `tesseract` | 纯文字、无结构图片；微信压缩图准确率下降 | 错读率高（1-2字符错读）；行拼接丢失空格 |

## mmx vision 输出格式

```json
{
  "content": "投资相关内容（markdown格式）...",
  "base_resp": {"status_code": 0, "status_msg": "success"}
}
```

**必须从 `content` 字段提取文本**，不要把整个JSON当作文本处理。

## extracted/source_index 命名差异（mmx vs tesseract产出）

| 类型 | 命名格式 | 示例 |
|------|---------|------|
| extracted | `asset_{HHMM}_{原图名}.md` | `asset_2050_微信图片_20260513205048_167299_2154.jpg.md` |
| source_index | `asset_{YYYY-MM-DD}_{原图名}.md` | `asset_2026-05-14_微信图片_20260514094708_167414_2154.png.md` |

> ⚠️ **source_index 使用 `YYYY-MM-DD` 日期格式**，而 extracted 使用 `HHMM`。两者不能混淆。

## 本批次验证清单

```python
import os

INVESTRAG = "/Users/yanggenxing/INVESTRAG"
source_index_dir = f"{INVESTRAG}/01_sources/source_index"
extracted_dir = f"{INVESTRAG}/01_sources/extracted"

# 检查 source_index 是否缺失（文件名匹配）
raw_img = "微信图片_20260514094708_167414_2154.png"
idx_files = os.listdir(source_index_dir)
found = any(raw_img.replace('.png','') in f.replace('.png','') for f in idx_files if f.endswith('.md'))
print("source_index OK" if found else "MISSING source_index!")

# 检查 extracted 是否存在
ext_files = os.listdir(extracted_dir)
# mmx产出的extracted可能是 .png.md 或 .jpg.md 后缀
found_ext = any(raw_img in f or raw_img.replace('.png','.png.png') in f for f in ext_files)
```

## mmx vision 超时问题（2026-05-17 实测更新）

**症状**：部分图片触发 `mmx vision describe` 超时，进程被 `timeout` 杀死（exit 124），返回 `JSONDecodeError`（因为 stdout 是 timeout 报错文本，非 JSON）。

**实测超时临界值**：
- 45s：部分复杂图片仍超时（算力市场现状、密集产业链文字）
- 简单截图（SpaceX新闻）也可能在45s边缘超时
- 50s+：基本覆盖大多数图片

**超时时的 JSONDecodeError 表现**：
```
json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
```
这是因为 `mmx vision` 被 timeout 杀死时，stdout 不是 JSON，而是 timeout 报错文本。

**正确处理**：捕获 `JSONDecodeError`，将图片标记为 `rating: D`。
```python
try:
    d = json.loads(stdout)
    content = d.get('content', '')
except (json.JSONDecodeError, ValueError):
    content = '[TIMEOUT - OCR failed]'
```

**批次处理要点**：
1. 每张图单独调用，勿在单次调用中传多图
2. 对每张图用 `timeout 50` 限制（50s 优于 45s，实测更安全）
3. 超时 ≠ 图片无投资内容，只是 OCR 失败，需记录备人工复核

| 模式 | 命名示例 | 说明 |
|------|---------|------|
| 正确规范 | `asset_20260514_微信图片_20260514104719_167533_2154.png.md` | date用YYYYMMDD |
| 实际存在 | `asset_2026-05-14_微信图片_20260514104719_167533_2154.png.md` | date用YYYY-MM-DD（含连字符） |

| 模式 | 命名示例 | 说明 |
|------|---------|------|
| 正确规范 | `asset_20260514_微信图片_20260514104719_167533_2154.png.md` | date用YYYYMMDD |
| 实际存在 | `asset_2026-05-14_微信图片_20260514104719_167533_2154.png.md` | date用YYYY-MM-DD（含连字符） |

两种都在KB中实际存在，grep匹配时用 `in` 而非 `==` 避免漏检。