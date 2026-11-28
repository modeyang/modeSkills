# INVESTRAG Workflow — Runbooks

> 从 SKILL.md 提取的执行手册。SKILL.md 中通过引用本文件访问。

---

## Pre-flight Audit（必须先执行）

> 2026-04-30 新增：避免无意义全量扫描
> 2026-05-02 扩展：同时检测抖音视频流水线 + 图片OCR流水线

**目的**：在启动完整工作流前，先快速判断是否有实际工作要做，避免每次cron都全量扫描。

**执行顺序**（必须按序执行）：

### Phase 0：双流水线检测（30秒内完成）

> 2026-05-02 新增：财经博主抖音监控 cron job 在 Phase 1 图片审计返回 [SILENT] 后直接退出，导致19个已下载视频从未进入 Step 3-7。
> 必须在现有 Phase 1 之前插入 Phase 0，检测 douyin-monitor SQLite 中的未处理视频。

```python
# 检测 douyin-monitor SQLite 中是否有未处理的视频
import sqlite3, os
db_path = os.path.expanduser("~/.hermes/skills/media/douyin-monitor/user-data/monitor.db")
if os.path.exists(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    # 统计未处理视频（按日期范围可选，此处检查最近7日）
    cur.execute("""
        SELECT COUNT(*) as cnt FROM videos v
        WHERE v.processed = 0
        AND v.create_time > (strftime('%s','now') - 7*86400)
    """)
    row = cur.fetchone()
    unproc = row['cnt'] if row else 0
    conn.close()
    if unproc > 0:
        print(f"⚠️ Douyin videos pending: {unproc} → 执行完整工作流")
    else:
        print(f"✅ Douyin DB clean: {unproc} pending")
else:
    unproc = 0
    print("ℹ️ Douyin monitor DB not found, skipping video check")
```

**关键教训（2026-05-02）**：
- `monitor latest --all` 只更新 `state.json` 的 `last_seen_video_id`，**不更新** `videos.processed` 标志
- cron job 每小时运行一次，每次都"看到"相同的视频（因为 `processed=0`），但从未触发后续 Step 3-7
- **解法**：在 preflight 中检测 SQLite `processed=0` 状态，如果有未处理视频，强制执行完整工作流

### Phase 1：DB 审计（图片OCR流水线，30秒内完成）

> ⚠️ 2026-04-30 修正：原 Phase 1 审计脚本有字符串匹配逻辑错误，会错误地报告 has_file=0，导致误判"truly missing OCR"数量。
>
> 📋 详细根因分析 + 验证命令见 `references/preflight-audit-verification-20260430.md`

```python
# 审计脚本：快速判断工作流是否有事可做
python3 -c "
import json, os

assets_dir = '/Users/yanggenxing/INVESTRAG/01_sources/raw/assets/'
db_path = os.path.join(assets_dir, '.processed_images.json')
extracted_dir = '/Users/yanggenxing/INVESTRAG/01_sources/extracted/'

with open(db_path, 'r') as f:
    db = json.load(f)
processed = db.get('processed', {})

# 建立 extracted 文件名列表（保留完整格式用于 substring 匹配）
extracted_files = sorted([f for f in os.listdir(extracted_dir) if f.startswith('asset_') and f.endswith('.md')])

without_rating = {k:v for k,v in processed.items() if not v.get('rating')}
has_file = 0
for v in without_rating.values():
    db_file = v.get('file', '')
    # DB file (e.g. 微信图片_20260424102341_155845_2154.png) 是否在 extracted 文件名中
    # extracted 文件名格式: asset_YYYYMMDD_HHMMSS_原文件名.png.md
    found = any(db_file in ef for ef in extracted_files)
    if found:
        has_file += 1

truly_missing = len(without_rating) - has_file
print(f'Total in DB: {len(processed)}')
print(f'With rating: {len(processed) - len(without_rating)}')
print(f'Without rating: {len(without_rating)}')
print(f'  └─ has extracted file: {has_file}')
print(f'  └─ truly missing OCR: {truly_missing}')
"
```

### ⚠️ 关键教训（2026-04-30 初校，2026-05-01 再校）：
- ❌ 固定 offset 方法（`f[11:-3]`、`f[22:-3]` 等）：微信图片文件名中间含时间戳 `asset_YYYYMMDD_HHMMSS_原文件名.png.md`，offset 取决于日期位数，不可靠
- ✅ 正确方法：**substring match** — 用完整 extracted 文件名列表，逐一检查 `db_file in ef`
- 示例：`db_file='微信图片_20260424102341_155845_2154.png'` 在 `asset_20260424_102800_微信图片_20260424102341_155845_2154.png.md` 中
- 实战结果（2026-05-01）：137条记录，substring match 正确识别所有已有文件

**详细验证命令见**：`references/preflight-audit-verification-20260501.md`（含完整 Phase 1-4 审计脚本 + 决策树 + 实战输出）

### Phase 2：决策树

```
Phase 0 检测结果 → 判断
    │
    ├─ 抖音未处理视频 > 0
    │   → 有实际工作，执行完整工作流（包含 Step 3-7 视频处理）
    │
    └─ 抖音未处理视频 = 0
        → 继续 Phase 1（图片 OCR 流水线）

Phase 1+2 图片审计结果 → 判断
    │
    ├─ truly missing OCR > 0
    │   → 有实际工作，执行完整工作流（Phase 3）
    │
    ├─ has extracted file == len(without_rating)  ← 全部已有extracted但无rating
    │   → 只需要补录rating到DB（简单循环，不走完整工作流）
    │   → 逐个读取 extracted/.md 文件 → 判断rating → 更新DB
    │
    ├─ B+ items exist with missing extracted files  ← rating已给但OCR未做
    │   → 这3个文件需要立即OCR
    │   → OCR完成后按评级入库
    │
    └─ without_rating == 0  ← 全部已有rating
        → [SILENT] 直接返回，不做任何处理
```

**⚠️ B+ items missing extracted file（2026-05-01 新增）**：
- 现象：DB中已有 `rating: B+` 记录，但 `.md` 抽取文件不存在
- 根因：可能是 rating 被前序会话凭上下文猜值写入，但实际 OCR 未成功；或是早期的中间态残留
- 判断：`processed[k].get('rating') in ['B+', 'A']` 且对应的 extracted 文件不存在
- 解法：**立即对这3个文件执行 OCR**，不能跳过
- 注意：这些文件有 rating 说明前序 agent 已判断有价值，不能因为"rating 存在"就认为工作已完成
- 验证命令：
  ```python
  b_plus_missing = [(k,v) for k,v in processed.items() 
                    if v.get('rating') in ['B+','A'] 
                    and not any(v.get('file','') in ef for ef in extracted_files)]
  ```

**关键教训（2026-04-30 修正）**：
- `without_rating` 不等于"需要OCR"，其中大部分**已有 extracted 文件**（只是前序会话创建了文件但漏了写rating）
- 只有 `without_rating - has_file` 才是**真正需要新OCR**的图片
- **⚠️ 原审计脚本有 bug**：`v.get('file','').replace('.png','').replace('.jpg','') + '.md'` 无法正确匹配 extracted 文件名格式，导致 has_file 始终为 0
- 修正后：先从 extracted 目录建立 `orig_suffix` 格式的集合，再用 `base in extracted_bases` 匹配
- 实战结果（修正后）：131条记录，31有rating，100无rating，其中88个已有extracted文件，真正missing仅12个

### Phase 3：真正的新图片（无DB记录）

```python
# 找出完全没有DB记录的真正新图片
python3 -c "
import json, os, hashlib

assets_dir = '/Users/yanggenxing/INVESTRAG/01_sources/raw/assets/'
db_path = os.path.join(assets_dir, '.processed_images.json')

with open(db_path, 'r') as f:
    db = json.load(f)
in_db = set(db.get('processed', {}).keys())

all_images = []
for f in os.listdir(assets_dir):
    if f.endswith(('.png','.jpg','.jpeg','.webp')):
        path = os.path.join(assets_dir, f)
        md5 = hashlib.md5(open(path,'rb').read()).hexdigest()
        all_images.append((md5, f))

unprocessed = [(md5, f) for md5, f in all_images if md5 not in in_db]
print(f'Unprocessed (no DB record): {len(unprocessed)}')
for md5, f in unprocessed:
    print(f'  {f} | {md5}')
"
```

---

## 批量执行策略（v3.7 新增）

> 处理 14+ 行业 / 80+ 文件时的并行化方案

### subagent 并行参数

```
max_concurrent_children = 3   # 每批最多3个并行（config限制）
max_iterations = 80           # 大批次任务需要较高迭代次数
```

### 批次规划原则

1. **按文件数量分批**：储能(21)/光通信(16)/算力租赁(10) 各单独一批
2. **小行业合并**：文件数≤5的行业可合并到同一批
3. **每批3个**：既不超出并发限制，又能充分利用并行

### 批次示例（14个行业）

| 批次 | 行业 | 策略 |
|------|------|------|
| Batch 1-3 | 储能/光通信/算力租赁 | 各单独一批（大文件数） |
| Batch 4-6 | 风光电储/算电协同/商业航天 | 3行业合并 |
| Batch 7-8 | 泛AI硬件 + 8个小行业 | 泛AI硬件单独一批，剩余8个小行业合并 |
