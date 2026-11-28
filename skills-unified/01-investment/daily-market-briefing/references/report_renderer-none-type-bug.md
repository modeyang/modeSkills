# report_renderer.py commodities NoneType Bug

**文件**：`/Users/yanggenxing/agent_knb/scripts/daily_premarket/report_renderer.py`

**问题**：`AttributeError: 'NoneType' object has no attribute 'get'`

**触发位置**：`_extract_sententiment_line()` 函数，约第86行。

## 根因

```python
# 崩溃代码（line ~86）
raw_text = data.get("commodities", {}).get("data", {}).get("raw_text", "")
```

当 `commodities["data"]` 的值为 `None`（而非 dict）时：
- `data.get("commodities", {})` → 返回 `{"data": None}`（dict）
- `{"data": None}.get("data", {})` → 返回 `None`（不是 `{}`！）
- `None.get("raw_text", "")` → **AttributeError**

⚠️ 注意：`get("data", {})` 的默认值 `{}` 只在 key 不存在时生效；key 存在且值为 `None` 时，返回 `None`。

## 完整崩溃堆栈

```
File ".../daily_premarket/main.py", line 208, in build_enhanced_report_payload
    recap_lines = _build_recap_lines(recap_source, recap, collected_data)
File ".../daily_premarket/main.py", line 174, in _build_recap_lines
    sentiment = _extract_sentiment_line(data)
File ".../report_renderer.py", line 86, in _extract_sentiment_line
    raw_text = data.get("commodities", {}).get("data", {}).get("raw_text", "")
AttributeError: 'NoneType' object has no attribute 'get'
```

## 正确修复

在 `_extract_sentiment_line` 函数开头加防御：

```python
def _extract_sentiment_line(data: dict) -> str:
    raw_text = ""
    commodities_data = data.get("commodities", {})
    if isinstance(commodities_data, dict):
        raw_text = commodities_data.get("data", "") or ""
        if isinstance(raw_text, dict):
            raw_text = raw_text.get("raw_text", "") or ""
    elif isinstance(commodities_data, str):
        raw_text = commodities_data
    if not isinstance(raw_text, str) or not raw_text:
        return "情绪数据缺失，盘中以盘口强弱验证为准。"
    # ... 后续正则匹配逻辑不变 ...
```

## 临时 workaround（不修改代码）

当 `main.py` 崩溃时，直接从 hot-topics raw 文件手动编译报告：

```bash
# 读取 hot-topics 原始数据
cat /Users/yanggenxing/agent_knb/SHARED/新闻聚合/raw_hot_topics_YYYYMMDD.txt

# Signal 扫描
find /Users/yanggenxing/INVESTRAG/03_memory/signals \
  -name "signal_2026*.md" \
  -newer /Users/yanggenxing/INVESTRAG/01_sources/daily/盘前扫描/latest.md

# 持仓文件
cat /Users/yanggenxing/INVESTRAG/01_sources/daily/每日交易明细/latest-holdings.md

# 重建报告到
/Users/yanggenxing/INVESTRAG/01_sources/daily/盘前扫描/latest.md
```

## 预防

此 bug 会在 `commodities.data` 为 `None` 时触发（hot-topics 正常返回但 commodities 字段异常）。由于是数据源波动而非代码逻辑错误，建议在 `collect_all()` 的返回值层面加防御，而非仅在 `_extract_sentiment_line` 内修补。
