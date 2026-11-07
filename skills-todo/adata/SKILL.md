---
description: 基于 adata 开源库的 A 股数据获取技能，适用于 macOS/Linux 环境作为 xtdata 的替代方案。
authors: [YangGenxing, TraeAI]
version: 1.0.0
keywords: [adata, stock, finance, macos, alternative]
---

# Adata 数据技能

本技能基于开源项目 `adata`，提供纯 Python 实现的金融数据获取能力。
由于 `xtquant` 通常依赖 Windows 平台的 QMT 客户端，`adata` 成为在 macOS 和 Linux 环境下进行开发和回测的理想替代方案。

## 核心价值
- **跨平台**: 无需依赖特定客户端软件，可在 macOS/Linux/Windows 上直接运行
- **轻量级**: 纯 Python 实现，通过 HTTP 请求获取数据
- **数据全面**: 涵盖股票、基金、债券、概念板块、资金流向、财务数据、舆情数据等

---

## 功能概览

### 1. 股票信息（Stock Info）
- ✅ **股票列表**: `stock.info.all_code()` - 获取所有 A 股代码信息
- ✅ **股本信息**: `stock.info.get_stock_shares()` - 获取单只股票的股本信息
- ✅ **行业分类**: `stock.info.get_industry_sw()` - 获取申万一二级行业信息
- ✅ **概念信息-同花顺**: 
  - `stock.info.all_concept_code_ths()` - 获取所有 A 股概念代码信息
  - `stock.info.concept_constituent_ths()` - 获取同花顺概念指数的成分股
  - `stock.info.get_concept_ths()` - 获取单只股票所属的概念板块
- ✅ **概念信息-东方财富**: 
  - `stock.info.all_concept_code_east()` - 获取所有 A 股概念代码信息
  - `stock.info.concept_constituent_east()` - 获取东方财富概念指数的成分股
  - `stock.info.get_concept_east()` - 获取单只股票所属的概念板块
  - `stock.info.get_plate_east()` - 获取单只股票所属的板块（行业、地域、概念）
- ✅ **指数信息**: 
  - `stock.info.all_index_code()` - 获取所有 A 股市场的指数代码
  - `stock.info.index_constituent()` - 获取指数对应的成分股列表
- ✅ **交易日历**: `stock.info.trade_calendar()` - 获取股票交易日信息

### 2. 行情数据（Stock Market）

#### 2.1 个股行情
- ✅ **分红信息**: `stock.market.get_dividend()` - 获取单只股票的分红信息
- ✅ **K 线行情**: `stock.market.get_market()` - 获取日、周、月 K 线
- ✅ **分时行情**: `stock.market.get_market_min()` - 获取单个股票的今日分时行情
- ✅ **实时行情**: `stock.market.list_market_current()` - 获取多个股票最新行情信息
- ✅ **五档行情**: `stock.market.get_market_five()` - 获取单个股票的 5 档行情信息
- ✅ **分笔成交**: `stock.market.get_market_bar()` - 获取单个股票的分笔成交行情

#### 2.2 概念行情（同花顺）
- ✅ **K 线**: `stock.market.get_market_concept_ths()` - 获取单个同花顺概念的 K 线行情
- ✅ **分时**: `stock.market.get_market_concept_min_ths()` - 获取同花顺概念行情-当日分时
- ✅ **实时**: `stock.market.get_market_concept_current_ths()` - 获取同花顺当前的概念行情

#### 2.3 概念行情（东方财富）
- ✅ **K 线**: `stock.market.get_market_concept_east()` - 获取单个东方财富概念的 K 线行情
- ✅ **分时**: `stock.market.get_market_concept_min_east()` - 获取东方财富概念行情-当日分时
- ✅ **实时**: `stock.market.get_market_concept_current_east()` - 获取东方财富当前的概念行情

#### 2.4 指数行情
- ✅ **K 线**: `stock.market.get_market_index()` - 获取指数的 K 线行情
- ✅ **分时**: `stock.market.get_market_index_min()` - 获取指数的行情-当日分时
- ✅ **实时**: `stock.market.get_market_index_current()` - 获取当前的指数行情

### 3. 资金流向（Capital Flow）
- ✅ **个股分时**: `stock.market.get_capital_flow_min()` - 获取单个股票的今日分时资金流向
- ✅ **个股日度**: `stock.market.get_capital_flow()` - 获取单个股票的资金流向历史日度数据
- ✅ **概念近 N 日**: `stock.market.all_capital_flow_east()` - 获取所有东财概念近 N 日资金流向

### 4. 财务数据（Stock Finance）
- ✅ **核心财务数据**: `stock.finance.get_core_index()` - 获取单只股票的核心财务数据

### 5. 舆情数据（Sentiment）

#### 5.1 股票解禁
- ✅ **最近一个月**: `sentiment.stock_lifting_last_month()` - 查询最近一个月的股票解禁列表

#### 5.2 融资融券
- ✅ **全市场列表**: `sentiment.securities_margin()` - 查询全市场融资融券余额列表

#### 5.3 北向资金
- ✅ **当前流入**: `sentiment.north.north_flow_current()` - 获取北向资金（沪深港通）当前流入资金的行情
- ✅ **分时行情**: `sentiment.north.north_flow_min()` - 获取北向资金分时行情
- ✅ **历史流入**: `sentiment.north.north_flow()` - 获取北向资金历史流入行情

#### 5.4 热度榜单
- ✅ **人气 100 榜**: `sentiment.hot.pop_rank_100_east()` - 东方财富人气 100 榜单
- ✅ **热度 100 榜**: `sentiment.hot.hot_rank_100_ths()` - 同花顺热度 100 排行榜
- ✅ **热门概念 20**: `sentiment.hot.hot_concept_20_ths()` - 同花顺热门概念板块 20 排行榜
- ✅ **龙虎榜列表**: `sentiment.hot.list_a_list_daily()` - 龙虎榜单列表
- ✅ **龙虎榜详情**: `sentiment.get_a_list_info()` - 单只股票龙虎榜信息详情

#### 5.5 扫雷
- ✅ **扫雷避险**: `sentiment.mine.mine_clearance_tdx()` - 单只股票的扫雷避险信息

### 6. 债券（Bond）
- ✅ **可转债代码**: `bond.info.all_convert_code()` - 获取所有 A 股市场的可转换债券代码信息
- ✅ **可转债行情**: `bond.market.list_market_current()` - 获取 A 股市场的可转换债券最新行情

### 7. 基金（ETF）
- ✅ **ETF 信息**: `fund.info.all_etf_exchange_traded_info()` - 获取场内可交易 ETF 基金列表
- ✅ **ETF K 线**: `fund.market.get_market_etf()` - 获取 ETF 的 K 线行情
- ✅ **ETF 分时**: `fund.market.get_market_etf_min()` - 获取 ETF 的分时行情
- ✅ **ETF 实时**: `fund.market.get_market_etf_current()` - 获取 ETF 的当前行情

---

## 安装说明

使用本技能前，请确保已安装 `adata` 库：

```bash
pip install adata
```

---

## 快速入门

### 1. 获取股票列表
```python
import adata
df = adata.stock.info.all_code()
print(df.head())
```

### 2. 获取日线数据
```python
# 获取贵州茅台 2023 年以来的日线数据（前复权）
df = adata.stock.market.get_market(
    stock_code='600519.SH',
    start_date='2023-01-01',
    k_type=1,
    adjust_type=1
)
```

### 3. 获取实时行情
```python
# 获取最新价格
df = adata.stock.market.list_market_current(stock_codes=['600519.SH', '000001.SZ'])
print(df)
```

### 4. 获取概念成分股（新增）
```python
# 获取商业航天概念成分股（东方财富）
df = adata.stock.info.concept_constituent_east(concept_code="BK0488")
print(df.head(10))
```

### 5. 获取概念行情（新增）
```python
# 获取商业航天概念 K 线数据
df = adata.stock.market.get_market_concept_east(index_code="BK0488", k_type=1)
print(df.tail())
```

### 6. 获取资金流向（新增）
```python
# 获取概念资金流向
df = adata.stock.market.all_capital_flow_east(days_type=10)
print(df.head())
```

### 7. 获取可转债信息（新增）
```python
# 获取所有可转债列表
df = adata.bond.info.all_convert_code()
print(df.head(10))
```

### 8. 获取可转债行情（新增）
```python
# 获取可转债实时行情
df = adata.bond.market.list_market_current()
print(df.head(10))
```

### 9. 获取舆情数据（新增）
```python
# 获取最近一个月股票解禁列表
df = adata.sentiment.stock_lifting_last_month()
print(df.head(10))

# 获取北向资金实时流入
df = adata.sentiment.north.north_flow_current()
print(df)

# 获取东方财富人气 100 榜
df = adata.sentiment.hot.pop_rank_100_east()
print(df.head(10))

# 获取龙虎榜列表
df = adata.sentiment.hot.list_a_list_daily()
print(df.head(10))
```

### 10. 获取 ETF 信息（新增）
```python
# 获取场内可交易 ETF 列表
df = adata.fund.info.all_etf_exchange_traded_info()
print(df.head(10))

# 获取 ETF K 线行情
df = adata.fund.market.get_market_etf(fund_code='512880', k_type=1)
print(df.tail(10))

# 获取 ETF 实时行情
df = adata.fund.market.get_market_etf_current(fund_code='512880')
print(df)
```

---

## 数据源说明

| 数据类别 | 数据源 |
|---------|--------|
| **股票信息** | 东方财富、百度股市通 |
| **概念信息-同花顺** | 同花顺公开数据 |
| **概念信息-东方财富** | 东方财富 |
| **指数信息** | 同花顺 |
| **股票行情** | 新浪、腾讯 |
| **五档行情** | 腾讯、百度 |
| **分笔成交** | 百度股市通 |
| **资金流向** | 东方财富 |
| **财务数据** | 东方财富 |
| **北向资金** | 东方财富 |
| **热度榜单** | 东方财富、同花顺 |
| **龙虎榜** | 东方财富 |
| **扫雷** | 通达信 |
| **可转债** | 同花顺 |
| **ETF** | 同花顺 |

---

## 与 XtData 的对比

| 特性 | XtData (xtquant) | Adata |
| :--- | :--- | :--- |
| **运行环境** | 依赖 Windows + QMT 客户端 | 跨平台 (macOS/Linux/Windows) |
| **数据源** | 券商直连/迅投服务器 | 互联网公开接口 (东财/同花顺/百度等) |
| **实时性** | 极高 (Tick 级推送) | 较高 (轮询模式) |
| **交易能力** | 支持实盘/仿真交易 | 仅数据获取 (无交易功能) |
| **适用场景** | 实盘交易、高频策略 | 历史回测、数据分析、非实盘环境开发 |
| **覆盖范围** | 股票、指数 | 股票、基金、债券、舆情 |

---

## 目录结构
- [API 参考手册](./references/api_reference.md): 详细的 API 参数与返回值说明
- [示例脚本](./src/demo_adata.py): 包含基础信息、行情、资金流向的完整演示代码
- [快速参考](./QUICK_REFERENCE.md): 常用 API 快速查询

---

## 注意事项
- `adata` 数据来源于公开网络接口，可能会受到反爬策略影响，建议合理控制请求频率
- 部分数据（如概念成分股）可能会随时间变化，建议定期更新
- 本技能主要作为 macOS 下的**数据备用方案**，如需进行实盘交易，最终仍需部署到 Windows 环境使用 `xtquant`
- 可转债交易优势：手续费低，T+0 灵活操作，无涨跌幅限制
- ETF 交易优势：交易手续费低，T+0 灵活操作，适合方向性投资

---

## 完整 API 文档

详细的 API 文档请参考：
- [数据列表](https://adata.30006124.xyz/dic/dataList.html)
- [股票信息](https://adata.30006124.xyz/dic/stockInfo.html)
- [股票行情](https://adata.30006124.xyz/dic/stockMarket.html)
- [股票财务](https://adata.30006124.xyz/dic/stockFinance.html)
- [债券](https://adata.30006124.xyz/dic/bond.html)
- [舆情](https://adata.30006124.xyz/dic/sentiment.html)
- [基金](https://adata.30006124.xyz/dic/fund.html)
