# Adata API 参考手册

本手册基于 `adata` 库，提供 A 股数据获取功能的快速参考。`adata` 是一个纯 Python 实现的开源金融数据库，无需依赖特定客户端，非常适合在 macOS/Linux 环境下使用。

## 1. 股票信息 (Stock Info)

### 获取所有股票代码
```python
import adata
df = adata.stock.info.all_code()
# 返回列: stock_code, short_name, exchange, list_date
```

### 获取股本结构
```python
df = adata.stock.info.get_stock_shares(stock_code='600001', is_history=True)
# 返回列: stock_code, change_date, total_shares, list_a_shares, ...
```

### 获取所属行业 (申万)
```python
df = adata.stock.info.get_industry_sw(stock_code='300033')
# 返回列: stock_code, sw_code, industry_name, industry_type, source
```

### 获取交易日历
```python
df = adata.stock.info.trade_calendar(year=2024)
# 返回列: trade_date, trade_status (1交易日, 0非交易日), day_week
```

## 2. 概念与板块 (Concept & Plate)

### 同花顺概念
- **所有概念代码**: `adata.stock.info.all_concept_code_ths()`
- **概念成分股**: `adata.stock.info.concept_constituent_ths(index_code="885556")`
- **个股所属概念**: `adata.stock.info.get_concept_ths(stock_code="300033")`

### 东方财富概念
- **所有概念代码**: `adata.stock.info.all_concept_code_east()`
- **概念成分股**: `adata.stock.info.concept_constituent_east(index_code="BK0637")`
- **个股所属概念**: `adata.stock.info.get_concept_east(stock_code="600020")`
- **个股所属板块**: `adata.stock.info.get_plate_east(stock_code="600020", plate_type=1)` (1:行业, 2:地域, 3:概念)

### 百度概念
- **个股所属概念**: `adata.stock.info.get_concept_baidu(stock_code="600020")`

## 3. 指数信息 (Index Info)

### 获取指数代码
```python
df = adata.stock.info.all_index_code()
```

### 获取指数成分股
```python
df = adata.stock.info.index_constituent(index_code='000823')
```

## 4. 市场行情 (Market Data)

### K线行情 (日/周/月/分钟)
```python
df = adata.stock.market.get_market(
    stock_code='000001', 
    start_date='2021-01-01', 
    k_type=1,      # 1.日; 2.周; 3.月; 5.5分钟; 15.15分钟; 30.30分钟; 60.60分钟
    adjust_type=1  # 1.前复权; 2.后复权; 0.不复权
)
```

### 当日分时行情
```python
df = adata.stock.market.get_market_min(stock_code='000001')
```

### 实时行情 (最新价)
```python
df = adata.stock.market.list_market_current(stock_codes=['000001', '600000'])
```

### 五档行情
```python
df = adata.stock.market.get_market_five(stock_code='000001')
```

### 分笔成交
```python
df = adata.stock.market.get_market_bar(stock_code='000001')
```

## 5. 资金流向 (Capital Flow)

- **个股资金流 (日)**: `adata.stock.market.get_capital_flow(stock_code='000001')`
- **个股分时资金流**: `adata.stock.market.get_capital_flow_min(stock_code='000001')`
- **概念资金流**: `adata.stock.market.all_capital_flow_east()`

## 6. 财务数据 (Finance)

### 核心财务指标
```python
df = adata.stock.finance.get_core_index(stock_code='000001')
```

## 7. 基金与债券

- **ETF行情**: `adata.fund.market.get_market_etf(stock_code='510300')`
- **可转债行情**: `adata.bond.market.list_market_current()`

## 8. 舆情与特色数据

- **解禁列表**: `adata.sentiment.stock_lifting_last_month()`
- **融资融券**: `adata.sentiment.securities_margin()`
- **北向资金**: `adata.sentiment.north.north_flow()`
- **龙虎榜**: `adata.sentiment.hot.list_a_list_daily()`
