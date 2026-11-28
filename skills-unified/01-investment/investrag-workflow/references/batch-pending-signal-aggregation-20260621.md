# Batch Pending Signal Aggregation 工作流

> 2026-06-21 实战沉淀：从 pending signal candidates 批量创建聚合 Signal 的完整流程

## 触发条件

OCR 脚本返回 0 新图片，但 `extracted/` 中有大量 `signal_created: false` 的 B+/A- 候选未创建 Signal。

## 完整步骤

### Step 1: 发现 Pending Candidates

```bash
find ~/INVESTRAG/01_sources/extracted -name "*.md" -mtime -7 | \
  xargs grep -l "signal_created: false" | while read f; do
    rating=$(grep "^rating:" "$f" | head -1 | awk '{print $2}')
    if [ "$rating" = "B+" ] || [ "$rating" = "A-" ] || [ "$rating" = "A" ]; then
      echo "$f | $rating"
    fi
  done
```

### Step 1.5: 已有 Signal 去重（必须在创建前执行）

**关键教训（2026-06-22 实测）**：扫描到 pending candidates 后，**先检查是否已有同主题 Signal**，再决定是否创建。本次 7 个 B+/A 文件中，5 个已有对应 Signal（存储扩产/PCB上游材料/江丰电子/SOFC），仅 1 个需要新建。

```python
import os
signals_dir = "/Users/yanggenxing/INVESTRAG/03_memory/signals"
existing_signals = os.listdir(signals_dir)

# 对每个 pending candidate，用关键词匹配检查是否有同主题 Signal
for fname, rating, title in pending_candidates:
    title_keywords = [w for w in re.split(r'[\s,，、：:]+', title) if len(w) >= 2]
    possible_dups = []
    for sig in existing_signals:
        for kw in title_keywords[:3]:
            if kw in sig:
                possible_dups.append(sig)
                break
    if possible_dups:
        print(f"⚠️ 已有Signal: {fname} → {possible_dups}")
        # 只 patch signal_created: true，不创建新 Signal
    else:
        print(f"🆕 需新建Signal: {fname}")
```

**注意**：部分文件没有 `signal_created` 字段（不是 `false`），而是从未被脚本处理过。patch 时需同时处理两种情况：
- `signal_created: false` → 替换为 `true`
- 无 `signal_created` 字段 → 在 frontmatter 末尾追加

**实战数据（2026-06-22）**：7 个 pending → 5 个已有 Signal（跳过新建）+ 1 个新建聚合 Signal + 7 个全部 patch `signal_created: true`

### Step 1.5: 已有 Signal 去重（必须在创建前执行）

**关键教训（2026-06-22 实测）**：扫描到 pending candidates 后，**先检查是否已有同主题 Signal**，再决定是否创建。本次 7 个 B+/A 文件中，5 个已有对应 Signal（存储扩产/PCB上游材料/江丰电子/SOFC），仅 1 个需要新建。

```python
import os
signals_dir = "/Users/yanggenxing/INVESTRAG/03_memory/signals"
existing_signals = os.listdir(signals_dir)

for fname, rating, title in pending_candidates:
    title_keywords = [w for w in re.split(r'[\s,，、：:]+', title) if len(w) >= 2]
    possible_dups = []
    for sig in existing_signals:
        for kw in title_keywords[:3]:
            if kw in sig:
                possible_dups.append(sig)
                break
    if possible_dups:
        print(f"⚠️ 已有Signal: {fname} → {possible_dups}")
        # 只 patch signal_created: true，不创建新 Signal
    else:
        print(f"🆕 需新建Signal: {fname}")
```

**注意**：部分文件没有 `signal_created` 字段（不是 `false`），而是从未被脚本处理过。patch 时需同时处理两种情况：
- `signal_created: false` → 替换为 `true`
- 无 `signal_created` 字段 → 在 frontmatter 末尾追加

**实战数据（2026-06-22）**：7 个 pending → 5 个已有 Signal（跳过新建）+ 1 个新建聚合 Signal + 7 个全部 patch `signal_created: true`

### Step 2: 按源图片去重（关键步骤）

同一源图片可能有 5-20 个 OCR 副本（不同时间戳的处理尝试）。**必须按 `source_basename` 去重**：

```python
pending = {}  # source_basename -> (rating, files[], source_path)

for fname in os.listdir(extracted_dir):
    with open(fpath) as f:
        content = f.read(2000)
    if 'signal_created: false' not in content:
        continue
    rating = re.search(r'^rating:\s*(.+)', content, re.MULTILINE)
    if rating.group(1).strip() not in ('B+', 'A-', 'A'):
        continue
    source_m = re.search(r'^source_basename:\s*(.+)', content, re.MULTILINE)
    key = source_m.group(1).strip() if source_m else fname
    if key not in pending:
        pending[key] = {'rating': rating, 'files': [], 'source_path': ...}
    pending[key]['files'].append(fname)
```

**实战数据（2026-06-21）**：35 个 pending files → 去重后 14 个唯一源图片

### Step 3: 读取代表文件内容，按主题聚合

每个源图片只读 **1 个代表文件**（通常选最新的），分析内容主题：

```python
# 读取每个 pending candidate 的内容
for rating, fname in representative_files:
    with open(fpath) as f:
        content = f.read()
    # 提取结构化提取部分
    llm_section = content.split("## 结构化提取")[1][:2000] if "## 结构化提取" in content else content[:2000]
```

### Step 4: 按主题聚合创建 Signal

参考 investrag-workflow 的"批量图片 Signal 数量决策"规则：

| 主题相关性 | Signal 数量 | 本批次案例 |
|-----------|------------|---------|
| 强相关（同主题不同图） | 1 个聚合 | 光通信 CPO/NPO 3 个源图片 → 1 个 A- Signal |
| 弱相关（同产业链不同逻辑） | 2-4 个拆分 | 半导体设备 + 锡膏 分属不同产业链 → 各 1 个 Signal |
| 完全独立（跨产业链） | 每主题 1 个 | 14 个源图片 → 5 个聚合 Signal |

**本批次聚合结果**：
- 光通信/CPO/NPO 生态竞争：3 张图 → 1 A- Signal
- 先进封装/PLP/陶瓷 PCB：1 张图 → 1 B+ Signal
- 存储/德明利：1 张图 → 1 B+ Signal
- 半导体设备/WFE：1 张图 → 1 A- Signal
- 锡膏/焊接材料：1 张图 → 1 B+ Signal
- 盘前策略/投资心理/纯技术分析（3 张图）→ Signal=NO

### Step 5: 创建 Signal 文件

```python
signals_dir = "/Users/yanggenxing/INVESTRAG/03_memory/signals"

frontmatter = {
    "signal_tier": rating,
    "signal_push_allowed": True,
    "pushed": False,
    "signal_targets": {"tier1": [...], "tier2": [], "tier3": []},
    "trigger_conditions": [...],
    "risk_flags": [...],
    "evidence_refs": source_files,  # 列出所有相关源文件
    "created": "2026-06-21",
    "content_source": "image_ocr_batch_pending"
}
```

### Step 6: 更新代表文件的 signal_created

**只更新代表文件**，不更新同源图片的其他副本：

```python
for sig in signals_to_create:
    for src in sig['sources']:  # 每个主题只选 1 个代表文件
        fpath = os.path.join(extracted_dir, src)
        content = content.replace('signal_created: false', 'signal_created: true')
```

**为什么只更新代表文件**：
- 同源图片的其他副本（如 7 个副本中只更新 1 个）不影响 Signal 有效性
- 批量更新所有副本会引入大量 I/O 且收益为零
- 下次扫描时，已更新的代表文件会被跳过，其他副本虽然仍是 `false` 但已无意义（因为 Signal 已存在）

## B+ Signal=NO 判断标准（本批次实战）

| 文件类型 | 评级 | 是否创建 Signal | 原因 |
|---------|------|----------------|------|
| 盘前策略/早盘观察 | A- | ❌ | 纯策略类，无具体标的+时间窗口 |
| 投资心理讨论（付鹏等） | A- | ❌ | 无具体标的 |
| PCB 板块（仅提"几个票"） | B+ | ❌ | 无具体公司名 |
| 风华高科纯技术分析 | B+ | ❌ | 纯短线技术，无基本面逻辑 |
| NPO/CPO/OCS 生态竞争 | A- | ✅ | 有具体产业链环节+2027Q1 时间窗口 |
| 先进封装/PLP | B+ | ✅ | 有具体公司（科翔股份）+台积电 PLP 时间表 |
| 半导体设备/WFE | A- | ✅ | 花旗报告+具体设备公司 |

## 本批次数据

- Pending candidates 总数：35 个文件
- 去重后唯一源图片：14 个
- 创建 Signal：5 个（2 A- + 3 B+）
- 不创建 Signal：9 个（评级低或无具体标的）
- 更新 extracted 文件：7 个代表文件
