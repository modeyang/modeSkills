# 非微信命名图片的 extracted/source_index 命名规范（2026-05-22）

## 背景

微信图片命名格式：`微信图片_YYYYMMDDHHMMSS_NNNN_NNN.png`
- HHMM 可从 `_YYYYMMDDHHMMSS_NNNN_NNN.png` 中提取第5-8位
- extracted 前缀：`asset_{HHMM}_{原图名去掉.png}.md`
- source_index 前缀：`asset_{YYYY-MM-DD}_{原图名去掉.png}.md`

## 非微信命名文件的问题

研讯社等来源的图片命名格式示例：
- `yanxunshe_MLCC_价值量182%_20260522.png`
- 无 HHMMSS 时间戳，只有日期 `20260522`

## 正确处理流程

### 解析函数

```python
import re

def parse_wechat_img(fname):
    """微信图片: 微信图片_YYYYMMDDHHMMSS_NNNN_NNN.png"""
    m = re.search(r'_(\d{8})(\d{6})_(\d+)_\d+\.png$', fname)
    if m:
        date8 = m.group(1)        # YYYYMMDD
        hhmmss = m.group(2)       # HHMMSS
        hhmm = hhmmss[:4]         # 取前4位 HHMM
        full_date = f"{date8[:4]}-{date8[4:6]}-{date8[6:8]}"
        return full_date, hhmm
    return None, None

def parse_other_img(fname):
    """非微信图片: xxx_YYYYMMDD.png 或其他格式"""
    m = re.search(r'_(\d{8})\.png$', fname)
    if m:
        d = m.group(1)
        return f"{d[:4]}-{d[4:6]}-{d[6:8]}", None  # date, hhmm=None
    return None, None
```

### extracted 命名

| 类型 | 命名规则 | 示例 |
|------|---------|------|
| 微信图片 | `asset_{HHMM}_{原图名去掉.png}.md` | `asset_1038_微信图片_20260522103826_171815_2154.md` |
| 非微信 | `asset_{整点HHMM}_{原图名去掉.png}.md` | `asset_0900_yanxunshe_MLCC_价值量182%_20260522.md` |

**注意**：非微信文件 hhmm=None 时，用当日整点补位（如 `0900`）。不要留空或使用 None。

### source_index 命名

| 类型 | 命名规则 | 示例 |
|------|---------|------|
| 所有 | `asset_{YYYY-MM-DD}_{原图名去掉.png}.md` | `asset_2026-05-22_yanxunshe_MLCC_价值量182%_20260522.md` |

## 本次实践（2026-05-22）

- `yanxunshe_MLCC_价值量182%_20260522.png` → date=2026-05-22, hhmm=None
- extracted: `asset_0900_yanxunshe_MLCC_价值量182%_20260522.md`（补位 0900）
- source_index: `asset_2026-05-22_yanxunshe_MLCC_价值量182%_20260522.md`
