# 每日盘前整合扫描 故障排查手册

> 来源：2026-04-30 session 修复记录
> 脚本：`/Users/yanggenxing/agent_knb/scripts/daily_premarket/combined_morning_scan.py`

---

## Bug 1: Signal持仓关联永远为0（严重）

**文件**：`scan_signals_7d()` 函数
**问题**：循环变量 `f` 在外层for循环定义，但在内层匹配循环中被错误引用（Python闭包late binding问题）

```python
# ❌ 错误代码（第88行）
for s in signals:
    c = f.read_text(encoding="utf-8")   # f是外层循环最后的值！
    for h in holdings:
        if h["code"] in c or h["name"] in c:
            matched.append({**s, "holding": h["name"]})

# ✅ 正确代码
for s in signals:
    sfile = SIGNALS_DIR / s["file"]
    scontent = sfile.read_text(encoding="utf-8")
    for h in holdings:
        key = f"{h['code']}-{s['title']}"
        if (h["code"] in scontent or h["name"] in scontent) and key not in seen:
            seen.add(key)
            matched.append({**s, "holding": h["name"]})
```

**影响**：持仓关联 `matched_count` 始终为0
**验证**：`cd /Users/yanggenxing/agent_knb && python3 scripts/daily_premarket/combined_morning_scan.py` 检查输出中 `matched_count` > 0

---

## Bug 2: Signal评级判断错误（tier字段解析）

**文件**：`_extract_signal_summary()` + `scan_signals_7d()`
**问题**：Signal文档使用多种tier字段名，代码只匹配一种

**Signal tier字段的多种格式**：

| 格式 | 示例 | 来源 |
|------|------|------|
| `tier: A` | `signal_20260430_四大云厂Capex空前回天.md` | frontmatter正文 |
| `rating: B+` | `signal_20260430_deepseekv4_科创板抱团.md` | frontmatter |
| `signal_tier: B+` | 某些Signal | frontmatter |
| **A级** | 某些Signal | frontmatter（中文） |
| **B+级** | 某些Signal | frontmatter（中文） |

**修复代码**：
```python
tier = "B"
for line in content.splitlines():
    l = line.strip().lower()
    raw = line.strip()
    if l.startswith("tier:") and "signal" not in l:
        tier = raw.split(":", 1)[-1].strip().split()[0]
    elif l.startswith("rating:") and "memory" not in l:
        tier = raw.split(":", 1)[-1].strip().split()[0]
    elif l.startswith("signal_tier:"):
        tier = raw.split(":", 1)[-1].strip().split()[0]
    # 中文等级
    tier_map = {"A级": "A", "B+级": "B+", "B级": "B", "C级": "C"}
    for cn, en in tier_map.items():
        if cn in raw:
            tier = en
            break
```

---

## Bug 3: Summary提取误抓frontmatter YAML

**问题**：`_extract_signal_summary()` 在frontmatter结束后错误地将YAML键值对当成正文内容

**修复**：使用正则跳过YAML格式行 + 跳过表格行/blockquote/代码块
```python
yaml_re = re.compile(r"^\s*[a-zA-Z_][a-zA-Z0-9_]*\s*:\s*")
# ...
stripped = line.strip()
if (yaml_re.match(line)
        or stripped.startswith("|")       # 表格行
        or stripped.startswith(">")        # blockquote
        or stripped.startswith("```")     # 代码块
        or stripped.startswith("- ") and len(stripped) < 60
        or not stripped):
    continue
```

---

## Bug 4: archived Signal未被排除

**问题**：未读取 `status:` 字段，导致archived信号混入统计
**修复**：读取status并过滤
```python
status = "active"
for line in content.splitlines():
    if line.strip().lower().startswith("status:"):
        status = line.split(":", 1)[-1].strip()
# ...
active = [s for s in signals if s.get("status", "active") != "archived"]
```

---

## Bug 8: HOLDINGS_PATH 指向不存在的文件（2026-06-15 确认）

**文件**：`main.py` 第25行
**问题**：`HOLDINGS_PATH` 硬编码为 `/Users/yanggenxing/INVESTRAG/01_sources/daily/每日交易明细/latest-holdings.md`，但该文件不存在。
**实际位置**：`/Users/yanggenxing/INVESTRAG/_archive/daily_raw/每日交易明细/latest-holdings.md`
**错误信息**：`FileNotFoundError: [Errno 2] No such file or directory: '...latest-holdings.md'`
**影响**：脚本在 `build_enhanced_report_payload()` → `load_holdings_rows(HOLDINGS_PATH)` 处崩溃，exit_code=1，无法生成任何输出。即使 iwencai 401 仅是 warning（不影响 exit），此 bug 会导致整个脚本失败。

**Workaround**（2026-06-16 验证）：创建缺失文件，脚本即可正常运行：
```bash
mkdir -p /Users/yanggenxing/INVESTRAG/01_sources/daily/每日交易明细
printf '| 代码 | 名称 |\n|------|------|\n' > /Users/yanggenxing/INVESTRAG/01_sources/daily/每日交易明细/latest-holdings.md
```
空表格（仅表头）是安全的 — `load_holdings_rows()` 返回空列表，脚本以无持仓上下文继续执行。详见 `references/premarket-session-patterns-20260616.md` 第 7 节。

---

## 路径Bug: ClawdInvestment vs INVESTRAG

**文件**：`main.py` 和 `saver.py`

| 文件 | 错误路径 | 正确路径 |
|------|---------|---------|
| `main.py` | `ClawdInvestment/INVESTRAG/...` | `INVESTRAG/...` |
| `saver.py` | `ClawdInvestment/INVESTRAG/...` | `INVESTRAG/...` |

**正确路径**：
- 持仓：~~`/Users/yanggenxing/INVESTRAG/01_sources/daily/每日交易明细/latest-holdings.md`~~ → **实际在** `/Users/yanggenxing/INVESTRAG/_archive/daily_raw/每日交易明细/latest-holdings.md`（见 Bug 8）
- 盘前纪要：`/Users/yanggenxing/INVESTRAG/01_sources/research/daily/{YYYY-MM-DD}/`（saver.py 写入路径，每天一个子目录）

---

## lark-cli 正确用法

```bash
# ✅ 正确：需要 + 前缀，且参数为 --chat-id（不是 --id）
lark-cli im +messages-send --chat-id "oc_2dacf1e9a6b5e7d0263847d25123e27a" --markdown "$(cat '/path/to/report.md')"

# ❌ 错误：缺少 +
lark-cli im messages-send --chat-id ...   # Unknown flag

# ❌ 错误：参数名错误
lark-cli im +messages-send --id ...          # unknown flag: --id
```

**发送markdown内容**：`--markdown "$(cat 'file.md')"` - 注意引号嵌套

---

## Bug 5: commodities返回None导致AttributeError（严重·2026-05-11）

**文件**：`main.py` → `_extract_sentiment_line()`
**根因**：`data.get("commodities")` 在 commodities=null 时返回 Python `None`，而 `None` 没有 `.get()` 方法

```python
# ❌ 错误代码（触发 AttributeError: 'NoneType' object has no attribute 'get'）
raw_text = data.get("commodities", {}).get("data", {}).get("raw_text", "")
# 当 commodities=null 时：None.get("data", {}) → AttributeError

# ✅ 正确代码
commodities = data.get("commodities") if isinstance(data.get("commodities"), dict) else {}
raw_text = commodities.get("data", {}).get("raw_text", "") if isinstance(commodities.get("data"), dict) else ""
```

**触发条件**：当 iwencai 返回 null（即 `None` 而不是 `{}`）时，静默崩溃

**诊断症状**：
```
AttributeError: 'NoneType' object has no attribute 'get'
  File "main.py", line 86, in _extract_sentiment_line
    raw_text = data.get("commodities", {}).get("data", {}).get("raw_text", "")
```

**验证**：
```python
# 在 collector 返回结果中检查 commodities 类型
collected = collect_all()
commodities = collected.get("data", {}).get("commodities")
print(type(commodities))  # 应该是 dict，不应该是 NoneType
```

---

## Bug 6: combined_morning_scan.py 不存在（路径陷阱·2026-05-11）

**问题**：`combined_morning_scan.py` 这个文件从未存在，不能直接执行

**正确执行方式**：使用 `python3 -m daily_premarket.main`

```bash
# ✅ 正确：从 scripts/ 父目录运行包
cd /Users/yanggenxing/agent_knb/scripts
python3 -m daily_premarket.main

# ❌ 错误：直接运行不存在的脚本
python3 /Users/yanggenxing/agent_knb/scripts/daily_premarket/combined_morning_scan.py  # 文件不存在
```

**如果 main() 导入报错（relative import）**：需要从 `scripts/` 目录运行包模块
```bash
cd /Users/yanggenxing/agent_knb/scripts
python3 -m daily_premarket.main
```

---

## Bug 7: 输出路径有两个（盘前扫描 vs 每日盘前纪要·2026-05-11）

**问题**：两个不同的输出路径，容易混淆

| 脚本 | 输出路径 | 内容 |
|------|---------|------|
| `daily_premarket.main()` | `INVESTRAG/01_sources/research/daily/YYYY-MM-DD/report.md` | 持仓版盘前纪要（带持仓动作） |
| **手动组合** | `INVESTRAG/01_sources/daily/盘前扫描/latest.md` | 韭研+Signal+持仓整合扫描 |

**注意**：
- `research/daily/` 是 cron job `d9a9312823d3` 自动运行的原始输出（每天一个子目录）
- `盘前扫描/` 是本次手动整合扫描的输出，手动发送飞书前应先更新此文件
- 两者内容不同：前者是系统自动生成的持仓版，后者是整合韭研+Signal的增强版

**更新流程**：
```bash
# 1. 运行 main() 生成原始盘前纪要（系统cron已做）
# 2. 手动构建增强版整合报告到 盘前扫描/latest.md
# 3. 发送飞书
```

---

## 验证命令

```bash
# 1. 验证main()能正常运行（不报AttributeError）
cd /Users/yanggenxing/agent_knb/scripts
python3 -m daily_premarket.main

# 2. 验证commodities类型（不应该是NoneType）
python3 -c "
import sys; sys.path.insert(0, '/Users/yanggenxing/agent_knb/scripts')
from daily_premarket.collector import collect_all
r = collect_all()
c = r.get('data', {}).get('commodities')
print('commodities type:', type(c).__name__)  # 期望: dict, 实际可能是: NoneType
"

# 3. 验证matched非0
cd /Users/yanggenxing/agent_knb && python3 scripts/daily_premarket/combined_morning_scan.py
# 应输出: "matched_count": 10  (不是 0)

# 4. 验证A/B+级分类正确（8A级47B+级）
# 查看输出的盘前扫描文件

# 5. 验证飞书发送
lark-cli im +messages-send --chat-id "oc_2dacf1e9a6b5e7d0263847d25123e27a" --text "test"
```
