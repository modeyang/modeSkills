# Cron Mode Batch Processing — Mixed-Rating Multi-Image Pattern

**Session**: 2026-06-02 09:30 cron tick
**Pattern**: 3 unprocessed images → mixed ratings (A- + B+ + B) → 11 files written in ~2 min

## 适用场景

cron job 整点触发，发现 1-5 张未入库图片，**评级混合**（含 A- + B+ + B），且**多只公司在 KB 中 MISSING** 需要新建公司卡。

## 完整执行链路

### Step 1: 扫描（双目录）
```bash
ASSETS_DIR="/Users/yanggenxing/INVESTRAG/01_sources/raw/assets"
IMAGES_DIR="/Users/yanggenxing/INVESTRAG/01_sources/raw/images"
find "$ASSETS_DIR" -type f \( -iname "*.jpg" -o -iname "*.png" \) -mtime -1 | sort
find "$IMAGES_DIR" -type f \( -iname "*.jpg" -o -iname "*.png" \) -mtime -1 | sort
```

### Step 2: HOLD 判断
- 用 `os.path.splitext()` 取 basename 集合
- 在 `extracted/` + `source_index/` 中查匹配
- 0 张未入库 → 输出 `HOLD`
- ≥1 张未入库 → 继续

### Step 3: OCR 批量（execute_code 优先）
```python
import subprocess, json, os
for img_path in unprocessed:
    r = subprocess.run(
        ["timeout", "45", "mmx", "vision", "describe", "--image", img_path,
         "--prompt", "请提取图片中所有投资相关内容..."],
        capture_output=True, text=True, timeout=50
    )
    d = json.loads(r.stdout)
    content = d.get("content", "NO CONTENT")
```

**耗时基准**：3 张图 ~50-60 秒（含 mmx vision API 调用）

### Step 4: 评级 + Derive + Verify（**关键：此步最容易超时**）

**对每张图快速判断**：

| 评级 | 判定特征 | 处理深度 |
|------|---------|---------|
| A- | 深度单股研究，含估值/TAM/财务预测 | extracted + new 公司卡 + Signal（**inline thesis 替代五维报告**，详见下方） |
| B+ | 主题 + 多 A 股标的 + 选股框架 | extracted + new 公司卡 × N + Signal |
| B | 行业级信息，无具体 A 股标的 | extracted（不建公司卡） + **不建 Signal** |

**A- 内容的 cron 模式特殊处理**（核心 lesson）：

> ⚠️ **Cron 模式 A- Signal 跳过独立五维报告**
>
> 交互式会话中，A- 内容应生成 `01_sources/deep_companies/{公司}_{代码}/五维分析报告.md`（subagent 派生执行）。
> **cron 模式无交互、无 subagent 委托可行性**，必须**把投资观点/预期差/风险/关键价位全部 inline 到 Signal 的 frontmatter**：
>
> ```yaml
> signal_targets:
>   tier1: ["星环科技(688031.SH)"]
>   tier2: []
>   tier3: ["达梦数据(688692.SH) — 同方向受益，需独立验证"]
> investment_thesis:
>   - "AI Agent 时代刚需..."
>   - "技术壁垒三重护城河..."
> expected_differentials:
>   - "云版本上线进度"
> risks:
>   - "海外推广不及预期"
> key_levels:
>   - "稳态市值 1000-2000 亿，当前 60 亿"
> ```
>
> 优点：cron 模式也能保留完整投资逻辑，不依赖后续五维报告
> 缺点：Signal 文件较长（3-4KB），未来可考虑 subagent 补做五维

**Verify 多家公司（KB MISSING 时）**：

```python
import subprocess, os
env = os.environ.copy()
with open(os.path.expanduser("~/.hermes/.env")) as f:
    for line in f:
        if '=' in line and not line.startswith('#'):
            k, v = line.split('=', 1)
            env[k.strip()] = v.strip()

HITHINK_CLI = "/Users/yanggenxing/agent_knb/skills/hithink-basicinfo-query/scripts/cli.py"
for name in ["星环科技", "海量数据", "博睿数据"]:
    r = subprocess.run(["python3", HITHINK_CLI, "--query", name, "--limit", "5"],
                       capture_output=True, text=True, env=env)
    d = json.loads(r.stdout)
    # 取 datas[0] 验证
```

### Step 5: 批量写入（execute_code 内 Python `open().write()`，不用 patch）

**核心策略**：3 张图 + 3 个新公司卡 + 2 个 Signal，**全部用 Python `open(path, 'w').write(content)`**，不用 patch 工具（patch 适合追加到现有文件，新建场景 write_file 等价但更直接）。

**命名规范**：
- extracted: `asset_{HHMM}_{原图名}.md`（HHMM = `base[13:17]`）
- 同一分钟多图：HHMM+末位秒（`09301`, `09303`），区别于示例的 `2052{SS}` 完整 2 位
- source_index: `asset_{YYYY-MM-DD}_{原图名}.md`
- 新公司卡: `{code}_{name}.md`（code-first 避免与已有 name-first 卡冲突）

### Step 6: log.md prepend
```python
import re
new_log = re.sub(r'(?m)^## \[', entry + '\n## [', log_content, count=1)
```
或更简单：
```python
m = re.search(r'^## \[', log, re.MULTILINE)
new_log = log[:m.start()] + entry + '\n' + log[m.start():]
```

### Step 7: 文件验证
```python
files_to_verify = [
    f"{EXTRACTED_DIR}/asset_0929_*.md", ...
    f"{COMPANIES_DIR}/688031_星环科技.md", ...
    f"{SIGNALS_DIR}/2026-06-02_*.md", ...
]
for f in files_to_verify:
    print(f"{'✅' if os.path.exists(f) else '❌'} {os.path.basename(f)}")
```

## 实战耗时基准（2026-06-02 实测）

| 步骤 | 耗时 |
|------|------|
| 扫描 + HOLD 判断 | 1-2s |
| OCR 3 张图 | 50-60s |
| hithink 验证 3 家公司 | 2-3s |
| 写入 3 extracted + 3 source_index | <1s |
| 写入 3 新公司卡 | <1s |
| 写入 2 Signal | <1s |
| log.md prepend | <1s |
| 文件验证 | <1s |
| **总耗时** | **~60-70s** |

**结论**：3 张图混合评级 batch，**单次 execute_code 串行完成所有写入**，无需 subagent 委托。10 张以上再考虑 subagent 分批。

## 关键陷阱

### 陷阱 1：HHMM 提取错位
**症状**：`base[12:16]` → 拿到 `2481`（datetime 后段 4 位）→ 看起来像 HHMM 但实际错位
**正确**：`base[13:17]`（`微信图片_` 是 5 字符 + 1 下划线 = 6 字符，datetime 从 index 6 开始，HHMM 在 13-17）
**验证脚本**：
```python
print(f"[0:6]='{fname[0:6]}'")  # 应是 微信图片_2（注意中文字符）
print(f"[13:17]='{fname[13:17]}'")  # 应是 HHMM
```

### 陷阱 2：同一分钟多图命名冲突
**症状**：连续 2-3 张图在同一分钟内发送，HHMM 全部相同 → extracted 文件名冲突
**正确**：
```python
# 完整 SS 后缀
hhmm_ss = fname[13:19]  # 092957
asset_id = f"asset_{fname[13:17]}{fname[19]}"  # 09301, 09303 (HHMM + 末位秒)
```
**或简化为 HHMM + 文件名差异**（本 session 采用）—— 因为 extracted 文件名已含完整原图名，实际不会冲突，HHMM 只是前缀。

### 陷阱 3：cron 模式误调用 send_message
**症状**：在 cron 任务中调用 `hermes send` 或 `lark-cli im +messages-send`
**结果**：报 `cron_auto_delivery_duplicate_target` 被跳过
**正确**：cron job 自动通过 `Deliver` 配置推送，**不要额外调用任何 send 工具**

### 陷阱 4：A- 内容误生成五维报告 subagent
**症状**：cron 模式派生 subagent 跑五维分析 → 600s 超时中断
**根因**：cron 无交互，subagent 完成后无法返回用户确认
**正确**：把五维内容 **inline 到 Signal frontmatter**（见 Step 4）

## 复用检查清单

处理 cron 多图 batch 时，逐项确认：
- [ ] 双目录扫描执行
- [ ] extracted/source_index 去重检查（用 basename 不用完整文件名）
- [ ] mmx vision 用 `timeout 45` 限流
- [ ] 超时图标记为 `rating: D`
- [ ] 多公司 KB MISSING 时用 hithink 验证（不依赖 KB 目录）
- [ ] A- 内容 inline thesis 到 Signal frontmatter
- [ ] B 内容无 A 股标的时 **不建 Signal**
- [ ] 多文件用 Python `open().write()` 不用 patch
- [ ] log.md prepend 到头部（不用 `>>` 追加）
- [ ] 全部文件 `os.path.exists()` 验证通过
- [ ] **不调用 send_message**（cron auto-delivery）

## 实战案例文件

- extracted: `01_sources/extracted/asset_0929_微信图片_20260602092957_178395_2154.md` (A-)
- extracted: `01_sources/extracted/asset_09301_微信图片_20260602093011_178396_2154.md` (B+)
- extracted: `01_sources/extracted/asset_09303_微信图片_20260602093030_178397_2154.md` (B)
- 公司卡: `02_knowledge/companies/688031_星环科技.md`, `603138_海量数据.md`, `688229_博睿数据.md`
- Signal: `03_memory/signals/2026-06-02_星环科技认知数据库云版本_Aminus.md`
- Signal: `03_memory/signals/2026-06-02_AI软件叙事切换_AI_Infra选股框架_Bplus.md`
