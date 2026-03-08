# Adata 快速参考

本速查表提供 adata 库最常用 API 的快速查阅，帮助开发者快速找到所需的函数。

## 目录
- [股票信息](#股票信息)
- [行情数据](#行情数据)
- [概念板块](#概念板块)
- [资金流向](#资金流向)
- [财务数据](#财务数据)
- [舆情数据](#舆情数据)
- [指数数据](#指数数据)
- [基金与债券](#基金与债券)

---

## 股票信息

### 获取股票列表
```python
import adata

df = adata.stock.info.all_code()
# 返回: stock_code, short_name, exchange, list_date
```

### 获取股本信息
```python
df = adata.stock.info.get_stock_shares(
    stock_code='600001',
    is_history=True  # 是否获取历史股本
)
# 返回: total_shares, list_a_shares, change_date, change_reason
```

### 获取行业信息
```python
df = adata.stock.info.get_industry_sw(stock_code='300033')
# 返回: sw_code, industry_name, industry_type, source
```

### 获取交易日历
```python
df = adata.stock.info.trade_calendar(year=2024)
# 返回: trade_date, trade_status (1=交易日, 0=非交易日)
```

---

## 行情数据

### 日K线（最常用）
```python
df = adata.stock.market.get_market(
    stock_code='600519',      # 股票代码
    start_date='2023-01-01',   # 开始日期
    end_date='2023-12-31',     # 结束日期（可选）
    k_type=1,                  # 1=日, 2=周, 3=月, 5/15/30/60=分钟
    adjust_type=1              # 0=不复权, 1=前复权, 2=后复权
)
# 返回: trade_date, open, close, high, low, volume, amount, change_pct
```

### 分时行情
```python
df = adata.stock.market.get_market_min(stock_code='000001')
# 返回当日每分钟行情
```

### 实时行情（最新价）
```python
df = adata.stock.market.list_market_current(
    stock_codes=['000001', '600519']  # 最多500个
)
# 返回: stock_code, price, change, change_pct, volume
```

### 五档行情
```python
df = adata.stock.market.get_market_five(stock_code='000001')
# 返回买卖五档价格和量
```

### 分笔成交
```python
df = adata.stock.market.get_market_bar(stock_code='000001')
# 返回最近200笔成交记录
```

### 分红信息
```python
df = adata.stock.market.get_dividend(stock_code='000001')
# 返回历史分红送股信息
```

---

## 概念板块

### 同花顺概念

| 功能 | API | 说明 |
|------|-----|------|
| 所有概念 | `stock.info.all_concept_code_ths()` | 概念代码8开头 |
| 成分股 | `stock.info.concept_constituent_ths(index_code='885556')` | 获取成分列表 |
| 个股概念 | `stock.info.get_concept_ths(stock_code='300033')` | 获取所属概念 |
| 概念K线 | `stock.market.get_market_concept_ths(index_code='886041')` | 日/周/月K |
| 概念分时 | `stock.market.get_market_concept_min_ths(index_code='886041')` | 当日分时 |
| 概念实时 | `stock.market.get_market_concept_current_ths(index_code='886041')` | 最新行情 |

### 东方财富概念

| 功能 | API | 说明 |
|------|-----|------|
| 所有概念 | `stock.info.all_concept_code_east()` | 概念代码BK开头 |
| 成分股 | `stock.info.concept_constituent_east(concept_code='BK0637')` | 获取成分列表 |
| 个股概念 | `stock.info.get_concept_east(stock_code='600020')` | 获取所属概念 |
| 个股板块 | `stock.info.get_plate_east(stock_code='600020', plate_type=1)` | 1=行业, 2=地域, 3=概念 |
| 概念K线 | `stock.market.get_market_concept_east(index_code='BK0612')` | 日/周/月K |
| 概念分时 | `stock.market.get_market_concept_min_east(index_code='BK0612')` | 当日分时 |
| 概念实时 | `stock.market.get_market_concept_current_east(index_code='BK0612')` | 最新行情 |
| 概念资金流 | `stock.market.all_capital_flow_east(days_type=5)` | 近1/5/10日 |

### 百度概念
```python
df = adata.stock.info.get_concept_baidu(stock_code='600020')
```

---

## 资金流向

### 个股资金流
```python
# 分时资金流（当日）
df = adata.stock.market.get_capital_flow_min(stock_code='000001')

# 日度资金流（历史）
df = adata.stock.market.get_capital_flow(
    stock_code='000001',
    start_date='2023-01-01'
)
# 返回: main_net_inflow, max_net_inflow, lg_net_inflow, mid_net_inflow, sm_net_inflow
```

### 概念资金流
```python
# 近N日所有概念资金流向
df = adata.stock.market.all_capital_flow_east(days_type=5)  # 1/5/10
```

---

## 财务数据

### 核心财务指标
```python
df = adata.stock.finance.get_core_index(stock_code='000001')
# 返回: eps, roe, gross_margin, net_margin, total_rev, net_profit 等45个指标
```

---

## 舆情数据

### 股票解禁
```python
df = adata.sentiment.stock_lifting_last_month()
# 返回最近一个月解禁股票
```

### 融资融券
```python
df = adata.sentiment.securities_margin(start_date='2022-01-01')
# 全市场融资融券余额
```

### 北向资金
```python
# 实时流向
df = adata.sentiment.north.north_flow_current()

# 分时流向
df = adata.sentiment.north.north_flow_min()

# 历史流向
df = adata.sentiment.north.north_flow(start_date='2023-01-01')
```

### 热门榜单
```python
# 东方财富人气榜TOP100
df = adata.sentiment.hot.pop_rank_100_east()

# 同花顺热股TOP100
df = adata.sentiment.hot.hot_rank_100_ths()

# 同花顺热门概念TOP20
df = adata.sentiment.hot.hot_concept_20_ths()
```

### 龙虎榜
```python
# 每日龙虎榜列表
df = adata.sentiment.hot.list_a_list_daily(report_date='2024-07-04')

# 单只股票龙虎榜详情
df = adata.sentiment.hot.get_a_list_info(
    stock_code='600297',
    report_date='2024-07-12'
)
```

### 扫雷信息
```python
df = adata.sentiment.mine.mine_clearance_tdx(stock_code='600811')
# 返回财务、经营等各类风险信息
```

---

## 指数数据

| 功能 | API | 说明 |
|------|-----|------|
| 所有指数 | `stock.info.all_index_code()` | 获取指数列表 |
| 指数成分股 | `stock.info.index_constituent(index_code='000823')` | 获取成分列表 |
| 指数K线 | `stock.market.get_market_index(index_code='000001')` | 日/周/月K |
| 指数分时 | `stock.market.get_market_index_min(index_code='000001')` | 当日分时 |
| 指数实时 | `stock.market.get_market_index_current(index_code='000001')` | 最新行情 |

---

## 基金与债券

### ETF

| 功能 | API | 说明 |
|------|-----|------|
| ETF列表 | `fund.info.all_etf_exchange_traded_info()` | 所有场内ETF |
| ETF K线 | `fund.market.get_market_etf(fund_code='512880')` | 日/周/月K |
| ETF分时 | `fund.market.get_market_etf_min(fund_code='512880')` | 当日分时 |
| ETF实时 | `fund.market.get_market_etf_current(fund_code='512880')` | 最新行情 |

### 可转债

| 功能 | API | 说明 |
|------|-----|------|
| 可转债列表 | `bond.info.all_convert_code()` | 所有可转债 |
| 可转债行情 | `bond.market.list_market_current()` | 实时行情 |

---

## 常用参数速查

### K线类型 (k_type)
```python
1   # 日K
2   # 周K
3   # 月K
5   # 5分钟
15  # 15分钟
30  # 30分钟
60  # 60分钟
```

### 复权类型 (adjust_type)
```python
0  # 不复权
1  # 前复权（推荐用于技术分析）
2  # 后复权（推荐用于收益计算）
```

### 板块类型 (plate_type)
```python
1  # 行业板块
2  # 地域板块
3  # 概念板块
```

### 资金流天数 (days_type)
```python
1   # 近1日
5   # 近5日
10  # 近10日
```

---

## 常用代码片段

### 批量获取股票列表的行情
```python
import adata

# 获取所有股票代码
all_stocks = adata.stock.info.all_code()
codes = all_stocks['stock_code'].tolist()[:10]  # 取前10只

# 批量获取实时行情
quotes = adata.stock.market.list_market_current(stock_codes=codes)
print(quotes)
```

### 获取概念成分股并分析
```python
import adata

# 获取所有东方财富概念
concepts = adata.stock.info.all_concept_code_east()

# 获取某个概念的成分股
concept_stocks = adata.stock.info.concept_constituent_east(
    concept_code='BK0637'
)

# 获取成分股实时行情
codes = concept_stocks['stock_code'].tolist()
quotes = adata.stock.market.list_market_current(stock_codes=codes)
```

### 分析资金流向
```python
import adata

# 获取个股近5日资金流向
flow = adata.stock.market.get_capital_flow(
    stock_code='000001',
    start_date='2024-01-01'
)

# 统计净流入
total_inflow = flow['main_net_inflow'].sum()
print(f"主力净流入: {total_inflow:.2f} 元")
```

### 北向资金分析
```python
import adata

# 获取北向资金历史流向
north = adata.sentiment.north.north_flow(start_date='2024-01-01')

# 计算累计净流入
total = north['net_tgt'].sum()
print(f"北向累计净流入: {total:.2f} 元")

# 分析沪港通vs深港通
sh_ratio = north['net_hgt'].sum() / north['net_tgt'].sum() * 100
print(f"沪港通占比: {sh_ratio:.1f}%")
```

---

## 实用工具函数

### 使用 data_tools 工具类
```python
from skills.adata.src.data_tools import AdataTools, quick_download

# 方式1: 使用工具类
tools = AdataTools()

# 获取股票信息（带缓存）
info = tools.get_stock_info('600519')

# 批量下载行情
market_data = tools.batch_download_market(
    stock_codes=['600519', '000001'],
    start_date='2023-01-01'
)

# 方式2: 快速下载
data = quick_download(['600519', '000001'], '2023-01-01')
```

### 缓存管理
```python
from skills.adata.src.data_tools import AdataTools

tools = AdataTools()

# 查看缓存信息
cache_info = tools.cache_manager.get_cache_info()
print(cache_info)

# 清理过期缓存
tools.cache_manager.clear_cache(older_than_days=7)
```

---

## 注意事项

1. **请求频率**: 建议每次请求间隔 0.5 秒以上，避免触发反爬
2. **实时行情**: `list_market_current()` 最多支持 500 个股票代码
3. **概念代码**:
   - 同花顺概念：8开头（如 885556）
   - 东方财富概念：BK开头（如 BK0637）
4. **数据限制**:
   - 资金流向数据只能获取最近 2-3 年
   - 分笔成交只返回最近 200 条
5. **交易日历**: 使用 `trade_calendar()` 检查某日是否为交易日

---

## 完整文档

- [API 详细参考](./api_reference.md)
- [常量定义](./constants.md)
- [主文档](../SKILL.md)
