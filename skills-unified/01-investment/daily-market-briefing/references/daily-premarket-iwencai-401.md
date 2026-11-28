# daily_premarket.main() 已知问题速查

> 来源：2026-05-13 cron 实战运行记录

---

## iwencai 401 错误（已知·不影响脚本执行）

```
[WARN] iwencai request failed: HTTP Error 401: Unauthorized
[WARN] iwencai request failed: HTTP Error 401: Unauthorized
...（重复多次）
```

**影响**：脚本继续执行，不崩溃，但以下数据字段为空/回退默认值：

| 字段 | 影响 |
|------|------|
| `mx_news` | 为空 → 新闻聚合内容缺失 |
| `commodities` | 可能为 null（Python None） |
| `market_recap` 部分板块数据 | 回退到 hardcoded fallback 值 |

**脚本行为**：正确回退到 hardcoded fallback，不中断执行。
- 脚本仍生成 `YYYY-MM-DD.md` + `YYYY-MM-DD.json`
- 持仓版盘前纪要内容完整（external_market + recap 部分有 fallback）

**Tencent API fallback 验证（2026-06-16）**：
- US indices (DJI/IXIC/INX): ✅ 通过 `qt.gtimg.cn` 成功获取
- Commodities (hf_CL/hf_GC/hf_HG): ✅ 成功获取 WTI/COMEX黄金/LME铜
- NVDA/TSLA 等个股: ✅ 成功获取涨跌幅
- A50 期货: ❌ 仍返回 N/A（Tencent API 无此品种，iwencai 也 401）
- A股昨日行情板块数据: ❌ `ashare_yesterday` 返回 error（需手动补充）

**状态**：已知问题，不阻塞任务。外部市场数据基本完整，A股板块/新闻/情绪数据需手动补充。可继续执行 Step 2-5。

---

## 输出完整性验证

```bash
# 检查 JSON 是否有外部市场数据
python3 -c "
import json
with open('/Users/yanggenxing/INVESTRAG/01_sources/research/daily/2026-05-13.json') as f:
    d = json.load(f)
payload = d.get('data', {})
em = payload.get('external_market', {})
print('overnight_bias:', em.get('overnight_bias', 'MISSING'))
print('key_moves count:', len(em.get('key_moves', [])))
"
# 期望：overnight_bias 有值，key_moves 非空
```

---

## 脚本执行流程（已验证 2026-05-13）

```
07:30 cron 触发
  → cd /Users/yanggenxing/agent_knb/scripts
  → python3 -m daily_premarket.main
  → iwencai 401 warnings（可忽略）
  → 输出 .md + .json 成功

07:31 人工（当前流程）
  → 读取 .json 检查数据完整性
  → 扫描 signals/ 目录当日新增
  → 手动构建 盘前扫描/latest.md
  → 发送飞书
  → git commit
```

---

## 脚本调用方式（已验证）

```bash
# ✅ 正确
cd /Users/yanggenxing/agent_knb/scripts
python3 -m daily_premarket.main

# ❌ 错误（文件不存在）
python3 .../combined_morning_scan.py

# ❌ 错误（相对导入失败）
cd .../daily_premarket && python3 main.py
```
