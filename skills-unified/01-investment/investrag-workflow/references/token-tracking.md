# Token 用量追踪

> 每步估算，JSONL 行日志。零依赖。

## 文件

```
INVESTRAG/00_meta/token_usage.jsonl
```

## 格式

每行一条 JSON，每步一行 + 最后一行 total：

```jsonl
{"ts":"2026-07-04T23:50","step":"1-gate","rating":"A","read_kb":0,"written_kb":0,"tools":2,"est_tokens":1800}
{"ts":"2026-07-04T23:52","step":"2-exhaust","tickers":11,"t1":11,"t2":0,"t3":0,"read_kb":0,"written_kb":0,"tools":4,"est_tokens":2200}
{"ts":"2026-07-04T23:54","step":"3-anchor","verified":11,"new":2,"kb_hit":9,"read_kb":0,"written_kb":0,"tools":3,"est_tokens":1500}
{"ts":"2026-07-04T23:55","step":"4-record","extracted_kb":3,"read_kb":0,"written_kb":3,"tools":1,"est_tokens":800}
{"ts":"2026-07-04T23:57","step":"5-patch","cards_patched":9,"cards_new":2,"read_kb":5,"written_kb":4,"tools":3,"est_tokens":3000}
{"ts":"2026-07-04T23:58","step":"6-decide","signal":"NO","reason":"总览普及型","read_kb":2,"written_kb":0,"tools":1,"est_tokens":600}
{"ts":"2026-07-04T23:59","step":"7-push","log_prepended":true,"read_kb":0,"written_kb":2,"tools":2,"est_tokens":500}
{"ts":"2026-07-04T23:59","step":"total","est_tokens":10400,"companies":11,"rating":"A","signal":"NO"}
```

## 字段说明

| 字段 | 必填 | 说明 |
|------|------|------|
| `ts` | ✅ | ISO 8601 时间戳 |
| `step` | ✅ | `1-gate` ~ `7-push` 或 `total` |
| `read_kb` | ✅ | 本步骤读取文件的 KB 数（估算） |
| `written_kb` | ✅ | 本步骤写入文件的 KB 数（估算） |
| `tools` | ✅ | 本步骤工具调用次数 |
| `est_tokens` | ✅ | 估算 token 消耗 |
| 其他 | 按步 | 步骤特有字段（rating/tickers/signal 等） |

## 估算公式

```
est_tokens = written_kb × 500 + read_kb × 300 + tools × 400
```

| 系数 | 含义 |
|------|------|
| `written_kb × 500` | 写文件 token（中文 1KB ≈ 500 tokens） |
| `read_kb × 300` | 读文件 token（只读不生成，系数较低） |
| `tools × 400` | 工具调用 token（prompt 组装 + 返回解析） |

## 聚合

```bash
python3 scripts/token_report.py
```
