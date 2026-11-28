# MCP vision_analyze vs CLI mmx vision describe (2026-06-10 新增)

## 症状

`vision_analyze` MCP tool 返回"看不到图片"，但 CLI `mmx vision describe --image <path>` 成功返回内容。

飞书消息传入的图片（通过 cron deliver 附带图片路径）使用 `vision_analyze` 分析时失败。

## 根因

`vision_analyze` MCP 在飞书/图片传入场景下失败原因不明，但 CLI 正常。

## 正确流程

```bash
# CLI 方式（已验证成功）
mmx vision describe --image ~/.hermes/image_cache/img_xxxx.jpg \
  --prompt "请详细描述图片中所有内容，包括股票名称、代码、涨跌幅、持仓数据、行情数据等所有可见文字。请完整输出。" \
  2>&1 | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('content','NO CONTENT'))"
```

## 判断规则

**飞书消息传入的图片优先用 CLI 方式**，不要依赖 MCP `vision_analyze`。

对于本地图片路径（`/Users/yanggenxing/INVESTRAG/...`）也推荐 CLI，因为 MCP 传输可能有路径解析问题。

## mmx vision 输出格式

```json
{
  "content": "投资相关内容（markdown格式）...",
  "base_resp": {"status_code": 0, "status_msg": "success"}
}
```

**必须从 `content` 字段提取文本**，不要把整个 JSON 当作文本处理：

```python
d = json.loads(r.stdout)
content = d.get("content", "NO CONTENT")[:2000]
```

## JSON parse 错误处理

如果 `json.loads` 失败（异常对象含 `{` `}` 导致 f-string 解析问题），先提取错误消息：

```python
try:
    d = json.loads(r.stdout)
    content = d.get("content", "NO CONTENT")
except Exception as e:
    err_msg = str(e)[:100]  # 先提取，不要在同一行构造 dict
    content = f"PARSE ERROR: {err_msg}"
```
