---
name: wechat-image-hhmm-extraction-bug
description: 微信图片HHMM提取Bug — OCR批次extracted文件名出现双下划线 或 偏移1位
tags: [investrag, bug, ocr]
created: 2026-05-27
updated: 2026-06-01
---

# 微信图片 HHMM 提取 Bug（2026-05-27 + 2026-06-01 扩展）

## 症状

OCR 批次的 extracted 文件名出现：
- 双下划线 `asset__微信图片_...`，HHMM 为空
- 或 HHMM 偏移 1 位（如期望 `1248` 实际 `2481`）

## 根因（两种典型错误模式）

微信图片命名固定格式：
```
微信图片_YYYYMMDDHHMMSS_NNNN_NNN.png
```

例如 `微信图片_20260601124836_178061_2154.png`：
- `微信图片_` → 5 个字符（注意 `_` 是第 5 个字符，不是第 4 个）
- `20260601124836` → 14 位 datetime（YYYYMMDDHHMMSS）
- `178061` → 文件 ID
- `2154` → 设备 ID

### 模式 1：split 索引错（2026-05-27 实战）

```python
# ❌ 错误：取到了文件 ID 段
hhmm = fname.split("_")[2][8:12]  # "1743" 或索引越界

# ✅ 正确：从 datetime 段提取
datetime_str = fname.split("_")[1]  # "20260527090516"
hhmm = datetime_str[8:12]          # "0905"
```

### 模式 2：直接 slice 偏移 1 位（2026-06-01 实战）

```python
base = os.path.splitext(fname)[0]  # 去 .png

# ❌ 错误：起点错了 — 12 实际指向 datetime 的中间，HHMM 是 13:17
hhmm = base[12:16]  # 返回 "2481" 之类的偏移值

# ✅ 正确：5 个中文字符 + 1 个下划线 = 6 字符后才是 datetime
# Python 字符串索引按 Unicode 码点，"微"是 1 个码点
hhmm = base[13:17]  # 返回 "1248"
ss = base[17:19]    # 返回 "36"
```

**位置速查表**（按 Unicode 码点，文件名 `微信图片_YYYYMMDDHHMMSS_NNNN_NNN.png`）：

| 位置 | 内容 | 切片 |
|------|------|------|
| 0-4 | `微信图片`（5 字符） | `base[0:5]` |
| 5 | `_` | `base[5]` |
| 6-19 | `YYYYMMDDHHMMSS`（14 字符） | `base[6:20]` |
| **13-16** | **`HHMM`（4 字符）** | **`base[13:17]`** |
| 17-18 | `SS`（2 字符） | `base[17:19]` |

## 验证

`hhmm` 必须是 4 位数字（00-23 × 00-59），且必须在合理时间范围：
- ✅ `0905`、`1248`、`1823`
- ❌ `1743`（ID 段，模式 1 错）
- ❌ `2481`（偏移 1 位，模式 2 错）

**自动化验证脚本**（每次 OCR 前必跑）：

```python
def is_valid_hhmm(s):
    return (
        len(s) == 4
        and s.isdigit()
        and 0 <= int(s[0:2]) <= 23
        and 0 <= int(s[2:4]) <= 59
    )

base = os.path.splitext(fname)[0]
hhmm = base[13:17]  # 用最终方案
assert is_valid_hhmm(hhmm), f"INVALID HHMM {hhmm!r} from {fname!r}"
```

## ⚠️ 信任磁盘文件而非 source_index 字段（2026-06-01 新增）

source_index 的 `extracted_path` 字段**可能与实际 extracted 文件名不一致**：
- 本轮发现 source_index 提示 `asset_1248_36_*.md`（带 SS 后缀）
- 实际磁盘上已有 `asset_1248_*.md`（无 SS 后缀，HHMM 唯一）
- 按 source_index 路径新建会**产生重复文件**

**根因**：source_index 是过去某次 batch 写入的命名规则，可能与当下 extracted 实际命名规则不一致。

**防御**：去重检测时**只检查磁盘**，不依赖 source_index 字段：

```python
# ✅ 正确：实际扫描磁盘上的 extracted 文件
ext_files = [f for f in os.listdir(extracted_dir)
             if base in f and f.endswith('.md')]
# 任何包含原图 basename 的 .md 文件都算已入库

# ❌ 错误：依赖 source_index.extracted_path 字段
expected = f"asset_{hhmm}_{ss}_{base}.md"  # 假设的命名，可能与实际不符
```
