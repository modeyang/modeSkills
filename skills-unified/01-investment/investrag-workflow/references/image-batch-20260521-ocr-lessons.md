# 微信图片批量OCR入库复盘（2026-05-21）

## 批次概况

| 批次 | 日期 | 图片数 | 处理方式 | 结果 |
|------|------|--------|---------|------|
| Batch 1 | 2026-05-10 | 4张 | subagent (Batch 1/3) | ✅ 完成但缺扩展名 |
| Batch 2 | 2026-05-11 | 5张 | subagent (Batch 2/3) | ❌ 仅有 source_index，无 extracted |
| Batch 3 | 2026-05-12 | 16张 | subagent (Batch 3/3) | ⚠️ 超时，7/16完成 |
| 补处理 | 2026-05-12 | 7张 | execute_code | ✅ 全部完成 |
| 补处理 | 2026-05-11 | 5张 | execute_code | ✅ 全部完成 |

## 核心教训

### 1. execute_code 优于 subagent 的场景边界

- **5-9张图片**：execute_code 直接调用 mmx vision，~90秒完成5张，无超时风险
- **10+张图片**：subagent 可选但需监控超时；推荐分批（每批≤5张）
- **subagent 超时临界**：600s iteration limit，16张图 subagent 超时仅完成7张

### 2. 扩展名陷阱

subagent 写入的文件扩展名不一致：
- extracted 写成 `asset_2052_微信图片_20260510205233_164369_2154.png`（缺 `.md`）
- source_index 写成 `asset_2026-05-11_微信图片_...png.md`（多 `.md` 后缀）

**修正脚本**：
```python
import os
extracted_dir = "/Users/yanggenxing/INVESTRAG/01_sources/extracted"
source_dir = "/Users/yanggenxing/INVESTRAG/01_sources/source_index"

# 缺 .md 的文件补全
for f in os.listdir(extracted_dir):
    if not f.endswith('.md'):
        os.rename(os.path.join(extracted_dir, f), os.path.join(extracted_dir, f + '.md'))
        print(f"Fixed: {f}")

# 多 .md 的文件修正（去掉重复）
for f in os.listdir(source_dir):
    if f.endswith('.md.md'):
        new = f.replace('.md.md', '.md')
        os.rename(os.path.join(source_dir, f), os.path.join(source_dir, new))
        print(f"Fixed: {f} -> {new}")
```

### 3. 验证必须用 os.listdir()

subagent 报告完成后，主会话必须用实际文件系统查询验证：
```python
extracted = set(os.listdir(extracted_dir))
source_files = set(os.listdir(source_dir))
# 用 set 做 membership 检查，不依赖 subagent 报告
```

## 处理流程（推荐）

```
1. 扫描图片 -> 得到 unprocessed 列表
2. 判断数量：
   - 1-5张：execute_code 直接处理
   - 6-9张：execute_code + 适当分片
   - 10+张：subagent 分批（每批≤5张）+ execute_code 兜底超时批次
3. 每批完成后立即 os.listdir() 验证
4. 发现缺扩展名 -> 立即修正
5. 全部验证通过 -> 进入 Derive 步骤
```

## 本次处理结果

### 2026-05-10（4张）— subagent 完成
- asset_2052_微信图片_20260510205233_164369_2154.png.md ✅
- asset_2052_微信图片_20260510205242_164371_2154.png.md ✅
- asset_2052_微信图片_20260510205257_164372_2154.png.md ✅
- asset_2053_微信图片_20260510205309_164373_2154.png.md ✅

### 2026-05-11（5张）— execute_code 完成
- 0905: 康宁+英伟达光通信工厂，炬光/腾景/东山
- 0906: 大位科技AIDC逻辑
- 0908: 宇瞳光学硅透镜供需缺口
- 2015: 炬光科技CPO/OCS进展
- 2049: 法拉第旋光片供货

### 2026-05-12（16张）— subagent 完成7张 + execute_code 补全7张
- 2123: 3张（完成）
- 2124: 7张（完成）
- 2125: 3张（完成）
- 2126: 1张（完成）
- 2131: 1张（完成）
- 2132: 1张（完成）
