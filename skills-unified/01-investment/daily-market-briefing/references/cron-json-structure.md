# Cron输出JSON结构解析 (2026-05-28 实测)

## JSON文件位置

```
/Users/yanggenxing/INVESTRAG/01_sources/research/daily/YYYY-MM-DD/snapshot.json
```

每个cron执行日生成两个文件：`.md`（持仓版盘前纪要）和 `.json`（原始数据快照）。

## JSON结构

```json
{
  "summary": { ... },        // 人工可读摘要（持仓动作、主题、风险）
  "external_market": { ... }, // 外围市场数据
  "details": { ... },        // 详细展开
  "raw": {                   // ⚠️ 关键：各数据源状态
    "mx_sectors": { "status": "ok"|"error", ... },
    "commodities": { "status": "ok"|"error", ... },
    "news": { "status": "ok"|"error", ... },
    "mx_news": { "status": "ok"|"error", ... },
    "overnight_events": { "status": "ok"|"error", ... },
    "us_indices": { "status": "ok"|"error", ... },
    "ashare_yesterday": { "status": "ok"|"error", ... }
  }
}
```

## 状态判断规则

| status | 含义 | 处理方式 |
|--------|------|---------|
| `ok` | 数据获取成功 | 直接使用 |
| `error` | 数据获取失败 | 用 `details` 中的降级数据（如旧版 recap/overnight）|

## 典型失败模式（2026-05-28）

```json
"mx_news": { "status": "ok", "msg": "MX资讯获取成功", "data": { "items": [] } }
// → API Key过期，返回空items但status仍ok
// → details.mx_news 可能有旧数据

"overnight_events": { "status": "error", "msg": "重大事项获取失败" }
// → 用 details.overnight（旧版映射数据）代替

"us_indices": { "status": "error", "msg": "美股/A50获取失败" }
// → 用 details.mappings 中的 external_market 数据
```

## 今日（2026-05-28）实测状态

- `mx_sectors`: ok（板块数据来自hhxg-market）
- `commodities`: error（hhxg-market脚本路径不存在）
- `news`: error（news-aggregator not found）
- `mx_news`: ok但items空（EM_API_KEY过期）
- `overnight_events`: error
- `us_indices`: error
- `ashare_yesterday`: error

尽管多个数据源失败，`summary.external_market` 和 `details.overnight` 仍有可用的旧版数据，说明cron有降级设计。

## 正确工作流

1. **读取JSON** → 检查 raw.* 各数据源状态
2. **优先用 summary**（人工摘要最可靠）
3. **降级用 details**（旧版原文作为fallback）
4. **raw仅用于交叉验证**，不作为唯一数据源

## 何时需要手动补充

当 `summary` 过于简略（如只有"跟踪"无市场判断）且 `details` 大量依赖旧版数据时，应：
- 调用 hithink-market-query 获取昨日真实行情
- 调用 hithink-event-query 获取重大事项
- 补充到盘前扫描的"昨日盘面"部分