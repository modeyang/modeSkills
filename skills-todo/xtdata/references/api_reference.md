# XtData API 参考手册

本手册基于 `xtquant.xtdata` 模块，提供常用数据获取功能的快速参考。

## 1. 数据下载

在使用数据前，建议先下载历史数据。

### 下载历史行情数据
```python
xtdata.download_history_data(stock_code, period, start_time='', end_time='')
```
- **stock_code**: 股票代码 (e.g., '600000.SH')
- **period**: 周期 ('1d', '1m', '5m', 'tick', 'announcement' 等)
- **start_time**: 开始时间 (格式 'YYYYMMDD' 或 'YYYYMMDDHHMMSS')
- **end_time**: 结束时间

### 下载板块数据
```python
xtdata.download_sector_data()
```
下载板块分类数据，用于 `get_stock_list_in_sector`。

### 下载节假日数据
```python
xtdata.download_holiday_data()
```
下载交易日历数据。

## 2. 基础信息查询

### 获取合约详情
```python
info = xtdata.get_instrument_detail(stock_code)
```
返回字典，包含 `InstrumentName` (名称), `OpenDate` (上市日), `ExpireDate` (到期日) 等。

### 获取板块成分股
```python
stock_list = xtdata.get_stock_list_in_sector(sector_name)
```
- **sector_name**: 板块名称 (e.g., '沪深A股', '沪深300')
- **返回**: 股票代码列表

### 获取交易日历
```python
dates = xtdata.get_trading_calendar(market, start_time='', end_time='')
```
- **market**: 市场代码 (e.g., 'SH', 'SZ')
- **返回**: 交易日时间戳列表

## 3. 行情数据获取

### 获取市场数据 (K线/分笔)
```python
data = xtdata.get_market_data_ex(field_list, stock_list, period='1d', start_time='', end_time='', count=-1, dividend_type='none', fill_data=True)
```
- **field_list**: 字段列表 (空列表 [] 表示获取所有字段)
- **stock_list**: 股票代码列表
- **period**: 周期 ('1d', '1m', 'tick' 等)
- **dividend_type**: 复权类型 ('none', 'front', 'back', 'front_ratio')
- **fill_data**: 是否填充停牌数据
- **返回**: 字典 `{stock_code: pd.DataFrame}`

### 获取最新全推数据
```python
data = xtdata.get_full_tick(stock_list)
```
- **返回**: 字典 `{stock_code: tick_data}`

## 4. 扩展数据

### 获取扩展数据
```python
value = xtdata.get_market_data_ex(..., period='1d', ...) # 扩展数据通常也通过通用接口获取，或特定接口
# 注意：文档中提到的 ext_data 是在策略环境中使用的全局函数，原生 Python 中通常使用 get_market_data_ex 获取扩展数据系列
```
*注：文档中提到的 `ext_data` 函数主要用于内置策略系统。在原生 Python 模式下，扩展数据通常通过配置好后作为一种特殊数据类型获取，或者使用 `get_market_data_ex` 配合特定的 period 参数。*

## 5. 常见数据字段

`get_market_data_ex` 返回的 DataFrame 常见列：
- `time`: 时间戳
- `open`, `high`, `low`, `close`: 开高低收
- `volume`: 成交量
- `amount`: 成交额
- `settelementPrice`: 结算价 (期货)
- `openInterest`: 持仓量 (期货)
