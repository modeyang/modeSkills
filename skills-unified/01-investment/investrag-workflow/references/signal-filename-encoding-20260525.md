# Signal 文件名含中文 Unicode 导致 FileNotFoundError（2026-05-25 实测）

## 问题

在 `execute_code` 的 subprocess sandbox 中写入 Signal 文件：

```python
path = os.path.join(signals_dir, "2026-05-25_光隔离器涨价：东田微+福晶科技迎来双击窗口.md")
with open(path, 'w') as f:
    f.write(content)
# → FileNotFoundError: [Errno 2] No such file or directory
```

## 根因

`execute_code` 的 sandbox 环境对文件路径编码处理与 host macOS 不同，中文 Unicode 字符在 sandbox 文件系统层面失败，但 ASCII 路径正常。

**现象**：
- `signals_dir` 存在且可写（`os.access(signals_dir, os.W_OK)` = True）
- 同目录 ASCII 文件写入成功（`tmp_sig3.md` 写入成功）
- 中文文件名失败（`❌ FileNotFoundError`）
- 重命名 ASCII 临时文件为中文目标文件名也失败（`os.rename()` 失败）

## 正确做法

**始终使用 ASCII-safe 文件名**，避免 Signal 标题中的中文/标点进入文件系统路径：

```python
# ❌ 错误：中文标题直接用作文件名
fname = f"2026-05-25_{title}.md"  # title 含中文 → FileNotFoundError

# ✅ 正确：用简短 ASCII key 代替中文标题
fname = f"2026-05-25_{ascii_key}_Bplus.md"

# Signal 的 title 在 frontmatter 的 title: 字段中体现，不是文件名
```

**Signal frontmatter 中的 `title:` 字段**才是完整的标题来源，文件名可以短且 ASCII-only。

## 防御规范

1. **文件名只用 ASCII**：数字、字母、`_`、`-`、`.`
2. **完整标题存在 frontmatter `title:` 字段**
3. Signal 列表展示时读取 `title:` 字段，不依赖文件名

## 验证脚本

```python
import os

signals_dir = "/Users/yanggenxing/INVESTRAG/03_memory/signals"
test_path = os.path.join(signals_dir, "test_中文_20260525.md")

try:
    with open(test_path, 'w') as f:
        f.write("test")
    print("✅ ASCII+Chinese path works")
    os.remove(test_path)
except Exception as e:
    print(f"❌ Chinese path fails: {e}")

# Always use this pattern:
safe_fname = "2026-05-25_signal_key_Bplus.md"
with open(os.path.join(signals_dir, safe_fname), 'w') as f:
    f.write("---\ntitle: \"完整的中文标题在这里\"\n---\ncontent")
print("✅ Safe ASCII fname works")
```