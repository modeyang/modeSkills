---
name: stock-txapi
description: "腾讯股票API封装 - 提供实时行情、K线、资金流向、龙虎榜等数据"
---

# 腾讯股票API Skill

基于腾讯财经API封装，提供A股、港股、美股的实时行情和数据分析。

## 功能列表

### 1. 实时行情
```python
get_realtime_quote("sz000001")  # 平安银行
get_realtime_quote("sh600519")  # 贵州茅台
get_realtime_quote("00700.HK")  # 腾讯控股
```

### 2. K线数据
```python
get_kline("sz000001", "day", 100)    # 日K
get_kline("sz000001", "week", 50)    # 周K
get_kline("sz000001", "month", 24)  # 月K
get_kline("sz000001", "5m", 100)     # 5分钟K
```

### 3. 资金流向
```python
get_money_flow("sz000001")
```

### 4. 龙虎榜
```python
get_longhu_list()           # 当日龙虎榜
get_longhu_detail("代码")   # 个股龙虎榜
```

### 5. 大单交易
```python
get_big_deals("sz000001")
```

### 6. 公司信息
```python
get_company_info("sh600519")
```

### 7. 盘口数据
```python
get_depth("sz000001")
```

## 股票代码格式

- A股深圳: `sz` + 代码，如 `sz000001`
- A股上海: `sh` + 代码，如 `sh600519`
- 港股: 股票代码 + `.HK`，如 `00700.HK`
- 美股: 股票代码 + `.O`，如 `AAPL.O`

## 使用示例

直接调用Python模块：
```bash
python3 -c "
from stock_txapi import get_realtime_quote
data = get_realtime_quote('sz000001')
print(data)
"
```
