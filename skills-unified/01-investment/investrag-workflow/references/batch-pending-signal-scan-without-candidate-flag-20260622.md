# Pending Signal 无 signal_candidate 标记的兜底扫描

> 2026-06-22 新增：大量 A-/B+ 级文件有 `signal_created: false` 但无 `signal_candidate: true` 标记

## 背景

OCR 脚本在新图片处理时标记 `signal_candidate: true`，但之前多个 session 处理的 A-/B+ 级图片**从未被标记**（脚本只在首次 OCR 时标记，之后不再回溯）。这些文件的 `signal_created` 保持 `false` 但缺少 `signal_candidate` 标记。

## 两轮扫描模式

### 第一轮：快速路径（signal_candidate: true AND signal_created: false）
```bash
find ~/INVESTRAG/01_sources/extracted -name "*.md" -mtime -7 | \
  xargs grep -l "signal_candidate: true" | while read f; do
    created=$(grep -m1 "signal_created:" "$f" | awk '{print $2}')
    if [ "$created" = "false" ] || [ -z "$created" ]; then
      echo "$f"
    fi
  done
```

### 第二轮：兜底路径（signal_created: false OR 无字段 + 评级过滤）
```bash
find ~/INVESTRAG/01_sources/extracted -name "*.md" -mtime -3 | while read f; do
  # 跳过已有 signal_created: true 的
  grep -q "signal_created: true" "$f" 2>/dev/null && continue
  rating=$(grep -m1 "rating:" "$f" | awk '{print $2}' | tr -d '"')
  if [ "$rating" = "B+" ] || [ "$rating" = "A-" ] || [ "$rating" = "A" ]; then
    echo "$f | rating=$rating"
  fi
done
```

## 关键注意事项

### signal_created 字段三种状态
| 状态 | 含义 | 处理 |
|------|------|------|
| `signal_created: true` | 已创建 Signal | 跳过 |
| `signal_created: false` | 脚本已标记，Agent 未创建 | 需处理 |
| **无字段** | 脚本从未处理（手动创建/旧格式） | 需处理 |

扫描时不能只 grep `signal_created: false`，必须同时覆盖无字段文件。

### 已有 Signal 去重（Step 1.5，2026-06-22 新增）
**必须在创建新 Signal 前检查是否已有同主题 Signal**：
```python
signals_dir = "/Users/yanggenxing/INVESTRAG/03_memory/signals"
existing = os.listdir(signals_dir)
for candidate in pending:
    keywords = extract_keywords(candidate['title'])[:3]
    dups = [s for s in existing if any(kw in s for kw in keywords)]
    if dups:
        # 已有 Signal → 只 patch signal_created: true
        patch_signal_created(candidate['file'], True)
    else:
        # 无 Signal → 创建新 Signal + patch signal_created
        create_signal(candidate)
        patch_signal_created(candidate['file'], True)
```

**实战数据（2026-06-22）**：
- 7 个 B+/A pending files
- 5 个已有 Signal（存储扩产/PCB上游材料/江丰电子/SOFC）→ 跳过新建
- 1 个新建聚合 Signal（大猫每日信息0618 七大投资线索）
- 7 个全部 patch `signal_created: true`

### patch signal_created 的两种模式
```python
with open(fpath) as f:
    content = f.read()

if "signal_created: false" in content:
    # 模式A：替换 false → true
    content = content.replace("signal_created: false", "signal_created: true")
elif "signal_created:" not in content:
    # 模式B：在 frontmatter 末尾追加
    parts = content.split('---', 2)
    if len(parts) >= 3:
        content = parts[0] + '---\n' + parts[1].rstrip() + '\nsignal_created: true\n---' + parts[2]

with open(fpath, 'w') as f:
    f.write(content)
```

### 日交易笔记排除
盘前策略/早盘观察等多主题日交易笔记，即使 A-/B+ 也不建 Signal。

### 源图去重
同一源图片可能有多个 OCR 版本，必须按 `source_basename` 去重后只处理代表文件。详见 `references/batch-pending-signal-aggregation-20260621.md` Step 2。
