# 核心机器数据契约规范 (Machine Data Contracts)

> **定位**：定义模块间通信的标准 JSON 结构，确保数据采集、对账、复盘与规则演进之间的边界清晰、强类型校验、无二义性。

---

## 契约 1：双向对账报告 (`ReconciliationReport`)

由 `portfolio-sync reconcile` 生成，供 `invest-review` 判定数据质量门。

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "ReconciliationReport",
  "type": "object",
  "required": [
    "target_date",
    "reconciled_at",
    "is_reconciled",
    "local_state",
    "remote_state",
    "discrepancies",
    "data_gate_verdict"
  ],
  "properties": {
    "target_date": { "type": "string", "format": "date", "description": "目标交易日 YYYY-MM-DD" },
    "reconciled_at": { "type": "string", "format": "date-time", "description": "核验执行时间戳 (ISO 8601)" },
    "is_reconciled": { "type": "boolean", "description": "两端数据是否完全对齐一致" },
    "local_state": {
      "type": "object",
      "required": ["cursor", "outbox_max_seq", "observed_trades_count", "observed_snapshots_count"],
      "properties": {
        "cursor": { "type": "integer", "description": "本地同步游标" },
        "outbox_max_seq": { "type": "integer", "description": "本地待发布队列最大序号" },
        "observed_trades_count": { "type": "integer", "description": "本地已记录的当日成交条数" },
        "observed_snapshots_count": { "type": "integer", "description": "本地已记录的当日快照份数" }
      }
    },
    "remote_state": {
      "type": "object",
      "required": ["events_max_seq", "remote_trades_count", "remote_snapshots_count"],
      "properties": {
        "events_max_seq": { "type": "integer", "description": "远端最新事件序号" },
        "remote_trades_count": { "type": "integer", "description": "远端已发布的当日成交条数" },
        "remote_snapshots_count": { "type": "integer", "description": "远端已发布的当日快照份数" }
      }
    },
    "discrepancies": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["code", "severity", "description"],
        "properties": {
          "code": { "type": "string", "enum": ["UNACKNOWLEDGED_OUTBOX", "REMOTE_LAG", "TRADE_MISMATCH", "SNAPSHOT_MISSING"] },
          "severity": { "type": "string", "enum": ["P0", "P1", "P2"] },
          "count": { "type": "integer" },
          "description": { "type": "string" }
        }
      }
    },
    "data_gate_verdict": {
      "type": "string",
      "enum": ["PASSED", "BLOCKED_DISCREPANCY", "BLOCKED_UNPROVEN"],
      "description": "PASSED 时允许计算收益，否则强制为 N/A"
    }
  }
}
```

---

## 契约 2：归档元数据清单 (`ArchiveManifest`)

由 `agent-archive` 生成，记录单日全量保全事实。

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "ArchiveManifest",
  "type": "object",
  "required": [
    "archive_version",
    "target_date",
    "timezone",
    "window_utc",
    "exported_at",
    "summary",
    "coverage",
    "files"
  ],
  "properties": {
    "archive_version": { "type": "string", "default": "1.0.0" },
    "target_date": { "type": "string", "format": "date" },
    "timezone": { "type": "string", "example": "Asia/Shanghai" },
    "window_utc": {
      "type": "object",
      "required": ["start", "end"],
      "properties": {
        "start": { "type": "string", "format": "date-time" },
        "end": { "type": "string", "format": "date-time" }
      }
    },
    "summary": {
      "type": "object",
      "required": ["records", "sessions"],
      "properties": {
        "records": { "type": "integer" },
        "sessions": { "type": "integer" }
      }
    },
    "coverage": {
      "type": "object",
      "required": ["layers", "gaps"],
      "properties": {
        "layers": { "type": "object" },
        "gaps": { "type": "array", "items": { "type": "string" } }
      }
    },
    "files": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["path", "source", "layer", "record_count", "checksum"],
        "properties": {
          "path": { "type": "string" },
          "source": { "type": "string" },
          "layer": { "type": "string" },
          "record_count": { "type": "integer" },
          "checksum": { "type": "string", "pattern": "^sha256:[a-f0-9]{64}$" }
        }
      }
    }
  }
}
```

---

## 契约 3：计划与执行匹配矩阵 (`PlanExecutionMatrix`)

由 `invest-review` 提取对话与流水生成，区分讨论与真实交易。

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "PlanExecutionMatrix",
  "type": "object",
  "required": ["target_date", "items", "unplanned_trades_count", "unexecuted_plans_count"],
  "properties": {
    "target_date": { "type": "string", "format": "date" },
    "items": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["symbol", "name", "classification", "details"],
        "properties": {
          "symbol": { "type": "string" },
          "name": { "type": "string" },
          "classification": {
            "type": "string",
            "enum": [
              "EXECUTED_AS_PLANNED",
              "EXECUTED_WITH_SLIPPAGE",
              "PLANNED_BUT_NOT_EXECUTED",
              "UNPLANNED_IMPULSE_TRADE"
            ]
          },
          "details": {
            "type": "object",
            "properties": {
              "plan_source": { "type": "string", "description": "建议来源的会话文件与时间戳" },
              "planned_action": { "type": "string", "enum": ["BUY", "SELL", "HOLD", "REDUCE", "ADD"] },
              "planned_price_range": { "type": "string" },
              "actual_trades": {
                "type": "array",
                "items": {
                  "type": "object",
                  "properties": {
                    "time": { "type": "string" },
                    "side": { "type": "string" },
                    "price": { "type": "number" },
                    "quantity": { "type": "number" }
                  }
                }
              },
              "divergence_reason": { "type": "string", "description": "偏离原因（如价格未达标、用户主动放弃等）" }
            }
          }
        }
      }
    },
    "unplanned_trades_count": { "type": "integer" },
    "unexecuted_plans_count": { "type": "integer" }
  }
}
```

---

## 契约 4：四维收益归因拆解 (`ReturnAttribution`)

由 `invest-review` 计算，解耦真实驱动因素。

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "ReturnAttribution",
  "type": "object",
  "required": [
    "target_date",
    "total_pnl",
    "total_return_pct",
    "attribution_components",
    "residual_unexplained"
  ],
  "properties": {
    "target_date": { "type": "string", "format": "date" },
    "total_pnl": { "type": "number", "description": "当日总盈亏金额（元）" },
    "total_return_pct": { "type": "number", "description": "当日总收益率（%）" },
    "attribution_components": {
      "type": "object",
      "required": ["market_beta_pnl", "sector_beta_pnl", "stock_alpha_pnl", "timing_pnl", "costs_pnl"],
      "properties": {
        "market_beta_pnl": { "type": "number", "description": "大盘指数基准变动带来的被动盈亏" },
        "sector_beta_pnl": { "type": "number", "description": "所属行业板块共振超额盈亏" },
        "stock_alpha_pnl": { "type": "number", "description": "个股相对板块的独立超额盈亏" },
        "timing_pnl": { "type": "number", "description": "日内择时与交易时点带来的增益/损耗" },
        "costs_pnl": { "type": "number", "description": "佣金、印花税、过户费及融资利息摩擦（负值）" }
      }
    },
    "residual_unexplained": { "type": "number", "description": "未能解释的误差（必须 < 0.1%）" }
  }
}
```

---

## 契约 5：结构化候选规则 (`CandidateRule`)

由复盘提取，供 `rule-evaluator` 分级转化验证。

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "CandidateRule",
  "type": "object",
  "required": [
    "rule_id",
    "type",
    "domain",
    "hypothesis",
    "evidence_source",
    "verification_method",
    "status",
    "created_at"
  ],
  "properties": {
    "rule_id": { "type": "string", "pattern": "^RULE-[0-9]{8}-[0-9]{2}$" },
    "type": { "type": "string", "enum": ["MECHANICAL_GATE", "STATISTICAL_HYPOTHESIS", "HEURISTIC_LESSON"] },
    "domain": { "type": "string", "enum": ["TRADING", "ENGINEERING", "AGENT_COLLABORATION", "DATA_INTEGRITY"] },
    "hypothesis": { "type": "string", "description": "核心假设与陈述" },
    "evidence_source": { "type": "string", "description": "催生此假设的原始复盘文件与事件 ID" },
    "verification_method": {
      "type": "object",
      "required": ["target_tool", "criteria", "sample_window"],
      "properties": {
        "target_tool": { "type": "string", "description": "CI Check / Quant Backtest / Manual Review" },
        "criteria": { "type": "string", "description": "通过门槛，如胜率 > 55%、盈亏比 > 1.8，或 100% 阻断拦截" },
        "sample_window": { "type": "string", "description": "验证样本区间，如 2026-11-01 至 2026-12-01" }
      }
    },
    "status": { "type": "string", "enum": ["CANDIDATE", "TESTING", "PROMOTED_TO_RULE", "REJECTED_FALSE_PREMISE"] },
    "created_at": { "type": "string", "format": "date-time" }
  }
}
```
