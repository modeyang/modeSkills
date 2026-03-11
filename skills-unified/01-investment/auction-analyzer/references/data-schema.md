# 数据结构说明

## 大盘概览数据 (Overview)

```json
{
  "timestamp": "2026-03-09T09:25:00+08:00",
  "source": "adata",
  "total_stocks": 5000,
  "up": 2850,
  "down": 1950,
  "flat": 200,
  "up_ratio": 57.0,
  "down_ratio": 39.0,
  "limit_up": 45,
  "limit_down": 12,
  "up_5_pct": 380,
  "down_5_pct": 210,
  "total_amount": 4580000000,
  "sentiment": "乐观 🔺"
}
```

### 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| timestamp | string | 数据时间戳 |
| source | string | 数据源 (adata/jvQuant) |
| total_stocks | int | 全市场股票总数 |
| up | int | 上涨家数 |
| down | int | 下跌家数 |
| flat | int | 平盘家数 |
| up_ratio | float | 上涨占比 (%) |
| down_ratio | float | 下跌占比 (%) |
| limit_up | int | 涨停家数 |
| limit_down | int | 跌停家数 |
| up_5_pct | int | 涨幅 5% 以上家数 |
| down_5_pct | int | 跌幅 5% 以上家数 |
| total_amount | float | 总成交额 (元) |
| sentiment | string | 市场情绪判断 |

---

## 板块数据 (Sectors)

```json
{
  "timestamp": "2026-03-09T09:25:00+08:00",
  "source": "adata",
  "top_sectors": [
    {
      "name": "半导体",
      "code": "BK0917",
      "pct_chg": 3.2,
      "amount": 520000000
    }
  ],
  "bottom_sectors": [
    {
      "name": "银行",
      "code": "BK0902",
      "pct_chg": -1.8,
      "amount": 230000000
    }
  ]
}
```

### 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| name | string | 板块名称 |
| code | string | 板块代码 |
| pct_chg | float | 涨跌幅 (%) |
| amount | float | 成交额 (元) |

---

## 持仓分析数据 (Holdings)

```json
{
  "holdings_analysis": [
    {
      "code": "600519",
      "name": "贵州茅台",
      "price": 178.50,
      "pct_chg": 1.2,
      "volume": 125000,
      "alert": false
    }
  ],
  "avg_pct_chg": 1.07,
  "count": 3,
  "outperform_market": true
}
```

### 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| code | string | 股票代码 |
| name | string | 股票名称 |
| price | float | 当前价格 |
| pct_chg | float | 涨跌幅 (%) |
| volume | float | 成交量 (股) |
| alert | bool | 是否异常 (涨跌幅>3%) |
| avg_pct_chg | float | 持仓平均涨跌幅 |
| count | int | 持仓股票数量 |
| outperform_market | bool | 是否跑赢大盘 |

---

## 走势预判数据 (Prediction)

```json
{
  "open_prediction": "大概率高开",
  "sentiment": "乐观 🔺",
  "confidence": "高",
  "suggestion": "✅ 持仓待涨，主线板块可适度加仓"
}
```

### 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| open_prediction | string | 开盘预判 |
| sentiment | string | 市场情绪 |
| confidence | string | 预判置信度 (高/中/低) |
| suggestion | string | 操作建议 |

---

## 情绪判断规则

| 条件 | 情绪 |
|------|------|
| 上涨占比 > 60% | 乐观 🔺 |
| 上涨占比 45%-60% | 中性 ⚪ |
| 上涨占比 < 45% | 谨慎 🔻 |

---

## 预判置信度规则

| 条件 | 置信度 |
|------|------|
| 上涨占比 > 65% 或 < 35% | 高 |
| 上涨占比 > 50% 或 < 50% | 中 |
| 其他 | 低 |
