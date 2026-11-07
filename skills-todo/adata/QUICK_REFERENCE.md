# Adata 快速参考指南

## 常用 API 快速查询

---

## 股票信息

### 获取股票列表
```python
import adata
df = adata.stock.info.all_code()
```

### 获取股票所属概念
```python
# 东方财富
df = adata.stock.info.get_concept_east(stock_code="002837")

# 同花顺
df = adata.stock.info.get_concept_ths(stock_code="002837")
```

### 获取概念成分股
```python
# 东方财富
df = adata.stock.info.concept_constituent_east(concept_code="BK0488")

# 同花顺
df = adata.stock.info.concept_constituent_ths(index_code="885556")
```

### 获取所有概念列表
```python
# 东方财富
df = adata.stock.info.all_concept_code_east()

# 同花顺
df = adata.stock.info.all_concept_code_ths()
```

---

## 行情数据

### 个股 K 线
```python
df = adata.stock.market.get_market(
    stock_code='002837',
    start_date='2023-01-01',
    k_type=1,  # 1:日, 2:周, 3:月
    adjust_type=1  # 0:不复权, 1:前复权, 2:后复权
)
```

### 个股实时行情
```python
df = adata.stock.market.list_market_current(stock_codes=['002837.SZ', '600519.SH'])
```

### 概念 K 线
```python
# 东方财富
df = adata.stock.market.get_market_concept_east(
    index_code="BK0488",
    k_type=1
)

# 同花顺
df = adata.stock.market.get_market_concept_ths(
    index_code="885556",
    k_type=1
)
```

### 概念实时行情
```python
# 东方财富
df = adata.stock.market.get_market_concept_current_east(index_code="BK0488")

# 同花顺
df = adata.stock.market.get_market_concept_current_ths(index_code="885556")
```

---

## 资金流向

### 个股资金流向（日度）
```python
df = adata.stock.market.get_capital_flow(stock_code='002837')
```

### 个股资金流向（分时）
```python
df = adata.stock.market.get_capital_flow_min(stock_code='002837')
```

### 概念资金流向（近 N 日）
```python
# 1 日、5 日、10 日
df = adata.stock.market.all_capital_flow_east(days_type=10)
```

---

## 财务数据

### 获取核心财务数据
```python
df = adata.stock.finance.get_core_index(stock_code='300842')
```

---

## 可转债数据（新增）

### 获取可转债列表
```python
df = adata.bond.info.all_convert_code()
```

### 获取可转债实时行情
```python
df = adata.bond.market.list_market_current()
```

---

## 舆情数据（新增）

### 股票解禁
```python
# 最近一个月股票解禁列表
df = adata.sentiment.stock_lifting_last_month()
```

### 融资融券
```python
# 全市场融资融券余额数据
df = adata.sentiment.securities_margin()
```

### 北向资金
```python
# 当前流入
df = adata.sentiment.north.north_flow_current()

# 分时行情
df = adata.sentiment.north.north_flow_min()

# 历史流入
df = adata.sentiment.north.north_flow()
```

### 热度榜单
```python
# 东方财富人气 100 榜
df = adata.sentiment.hot.pop_rank_100_east()

# 同花顺热度 100 榜
df = adata.sentiment.hot.hot_rank_100_ths()

# 同花顺热门概念 20 榜
df = adata.sentiment.hot.hot_concept_20_ths()
```

### 龙虎榜
```python
# 龙虎榜列表
df = adata.sentiment.hot.list_a_list_daily()

# 龙虎榜详情
df = adata.sentiment.get_a_list_info(stock_code='002837', date='2023-01-01')
```

### 扫雷
```python
# 单只股票扫雷避险信息
df = adata.sentiment.mine.mine_clearance_tdx(stock_code='600811')
```

---

## ETF 数据（新增）

### 获取 ETF 列表
```python
df = adata.fund.info.all_etf_exchange_traded_info()
```

### ETF K 线
```python
df = adata.fund.market.get_market_etf(
    fund_code='512880',
    k_type=1  # 1:日, 2:周, 3:月
)
```

### ETF 分时
```python
df = adata.fund.market.get_market_etf_min(fund_code='512880')
```

### ETF 实时
```python
df = adata.fund.market.get_market_etf_current(fund_code='512880')
```

---

## 指数数据（新增）

### 获取指数列表
```python
df = adata.stock.info.all_index_code()
```

### 指数 K 线
```python
df = adata.stock.market.get_market_index(
    index_code='000001',
    start_date='2023-01-01',
    k_type=1
)
```

### 指数分时
```python
df = adata.stock.market.get_market_index_min(index_code='000001')
```

### 指数实时
```python
df = adata.stock.market.get_market_index_current(index_code='000001')
```

---

## 实战案例

### 案例 1: 获取商业航天概念成分股并分析
```python
import adata

# 1. 获取成分股
df = adata.stock.info.concept_constituent_east(concept_code="BK0488")
print(f"商业航天概念成分股数量: {len(df)}")

# 2. 获取实时行情
stock_codes = df['stock_code'].head(10).tolist()
stock_codes = [code + '.SZ' if code.startswith('0') or code.startswith('3') else code + '.SH' for code in stock_codes]
df_realtime = adata.stock.market.list_market_current(stock_codes=stock_codes)
print(df_realtime)

# 3. 获取概念 K 线
df_kline = adata.stock.market.get_market_concept_east(
    index_code="BK0488",
    k_type=1
)
print(df_kline.tail(10))
```

### 案例 2: 分析个股所属概念并统计涨跌
```python
import adata

# 1. 获取股票所属概念
df_concepts = adata.stock.info.get_concept_east(stock_code="002837")
print(f"英维克所属概念数量: {len(df_concepts)}")

# 2. 遍历每个概念，获取成分股
for _, row in df_concepts.iterrows():
    concept_code = row['concept_code']
    concept_name = row['name']
    
    # 获取成分股
    df_constituents = adata.stock.info.concept_constituent_east(
        concept_code=concept_code
    )
    
    # 获取实时行情
    stock_codes = df_constituents['stock_code'].tolist()
    stock_codes = [code + '.SZ' if code.startswith('0') or code.startswith('3') else code + '.SH' for code in stock_codes[:10]]
    
    df_realtime = adata.stock.market.list_market_current(stock_codes=stock_codes)
    
    # 统计涨跌
    up_count = len(df_realtime[df_realtime['change_pct'] > 0])
    down_count = len(df_realtime[df_realtime['change_pct'] < 0])
    
    print(f"{concept_name}: 上涨 {up_count} 家, 下跌 {down_count} 家")
```

### 案例 3: 筛选主力资金净流入的概念
```python
import adata

# 获取所有概念近 10 日资金流向
df = adata.stock.market.all_capital_flow_east(days_type=10)

# 筛选主力资金净流入 > 0
df_inflow = df[df['main_net_inflow'] > 0]

# 按主力净流入排序
df_sorted = df_inflow.sort_values('main_net_inflow', ascending=False)

# 输出前 20
print(df_sorted.head(20))
```

### 案例 4: 可转债分析（新增）
```python
import adata

# 1. 获取所有可转债列表
df_bonds = adata.bond.info.all_convert_code()
print(f"可转债总数: {len(df_bonds)}")

# 2. 获取可转债实时行情
df_market = adata.bond.market.list_market_current()

# 3. 筛选价格低于 100 的可转债
df_under_100 = df_market[df_market['price'] < 100]
print(f"价格低于 100 的可转债: {len(df_under_100)}")
print(df_under_100.head(10))
```

### 案例 5: ETF 分析（新增）
```python
import adata

# 1. 获取所有 ETF 列表
df_etf = adata.fund.info.all_etf_exchange_traded_info()
print(f"ETF 总数: {len(df_etf)}")

# 2. 筛选科技类 ETF
tech_etf = df_etf[df_etf['short_name'].str.contains('科技')]
print(f"科技类 ETF: {len(tech_etf)}")
print(tech_etf.head(10))

# 3. 获取科技类 ETF 实时行情
fund_codes = tech_etf['fund_code'].tolist()
df_etf_realtime = adata.fund.market.get_market_etf_current(fund_code=fund_codes[0])
print(df_etf_realtime)
```

### 案例 6: 舆情监控（新增）
```python
import adata

# 1. 获取最近一个月股票解禁列表
df_lifting = adata.sentiment.stock_lifting_last_month()

# 2. 筛选解禁比例 > 10% 的股票
df_high_ratio = df_lifting[df_lifting['ratio'] > 10]
print(f"解禁比例 > 10% 的股票: {len(df_high_ratio)}")
print(df_high_ratio.head(10))

# 3. 获取北向资金流向
df_north = adata.sentiment.north.north_flow_current()
print("北向资金流向:")
print(df_north)

# 4. 获取龙虎榜
df_dragon = adata.sentiment.hot.list_a_list_daily()
print("龙虎榜:")
print(df_dragon.head(10))
```

---

## 常见问题

### Q1: 概念代码从哪里获取？
```python
# 东方财富
df = adata.stock.info.all_concept_code_east()

# 同花顺
df = adata.stock.info.all_concept_code_ths()
```

### Q2: 如何获取多个股票的实时行情？
```python
stock_codes = ['002837.SZ', '600519.SH', '688256.SH']
df = adata.stock.market.list_market_current(stock_codes=stock_codes)
```

### Q3: K 线数据的 k_type 参数说明？
- `k_type=1`: 日 K
- `k_type=2`: 周 K
- `k_type=3`: 月 K
- `k_type=5`: 5 分钟
- `k_type=15`: 15 分钟
- `k_type=30`: 30 分钟
- `k_type=60`: 60 分钟

### Q4: 复权类型说明？
- `adjust_type=0`: 不复权
- `adjust_type=1`: 前复权（推荐）
- `adjust_type=2`: 后复权

### Q5: 可转债有什么优势？
- 交易手续费低
- T+0 灵活操作
- 无涨跌幅限制
- 风险相对可控

### Q6: ETF 有什么优势？
- 交易手续费低
- T+0 灵活操作
- 分散风险
- 适合方向性投资

---

## 数据源说明

| 数据类别 | 数据源 |
|---------|--------|
| 股票信息 | 东方财富、百度股市通 |
| 概念信息-同花顺 | 同花顺 |
| 概念信息-东方财富 | 东方财富 |
| 股票行情 | 新浪、腾讯 |
| 资金流向 | 东方财富 |
| 财务数据 | 东方财富 |
| 北向资金 | 东方财富 |
| 热度榜单 | 东方财富、同花顺 |
| 龙虎榜 | 东方财富 |
| 扫雷 | 通达信 |
| 可转债 | 同花顺 |
| ETF | 同花顺 |

---

## 完整文档链接

- [数据列表](https://adata.30006124.xyz/dic/dataList.html)
- [股票信息](https://adata.30006124.xyz/dic/stockInfo.html)
- [股票行情](https://adata.30006124.xyz/dic/stockMarket.html)
- [股票财务](https://adata.30006124.xyz/dic/stockFinance.html)
- [债券](https://adata.30006124.xyz/dic/bond.html)
- [舆情](https://adata.30006124.xyz/dic/sentiment.html)
- [基金](https://adata.30006124.xyz/dic/fund.html)
