---
description: 专门用于 XtQuant 平台行情数据获取、历史数据下载和基础信息查询的技能。
authors: [YangGenxing, TraeAI]
version: 1.0.0
keywords: [xtquant, xtdata, 行情, 数据下载, 量化交易]
---

# XtQuant 数据技能 (xtdata)

本技能提供使用 `xtquant.xtdata` 模块进行金融数据处理的最佳实践。

## 核心能力
- **数据管理**: 下载历史行情、板块数据、除权除息数据。
- **行情查询**: 获取 K 线、分笔、实时行情。
- **基础信息**: 查询合约详情、交易日历、板块成分股。

## 常用模式

### 1. 数据初始化与下载
在使用任何行情数据前，**必须**确保数据已下载到本地。

```python
from xtquant import xtdata

# 下载特定股票的历史数据
xtdata.download_history_data(stock_code='600000.SH', period='1d', start_time='20230101')

# 下载板块列表数据
xtdata.download_sector_data()

# 下载交易日历
xtdata.download_holiday_data()
```

### 2. 获取历史行情
获取数据通常使用 `get_market_data_ex`。

```python
# 获取日线数据，前复权
data = xtdata.get_market_data_ex(
    field_list=[],           # 空列表表示获取所有字段
    stock_list=['600000.SH'], 
    period='1d', 
    start_time='20230101', 
    count=-1,                # -1 表示获取范围内所有数据
    dividend_type='front',   # 复权类型: none, front, back
    fill_data=True           # 是否填充停牌
)
df = data['600000.SH']
```

### 3. 查询基础信息
```python
# 获取板块成分股
stocks = xtdata.get_stock_list_in_sector('沪深300')

# 获取合约详情
detail = xtdata.get_instrument_detail('000001.SZ')

# 获取交易日历
dates = xtdata.get_trading_calendar('SH', start_time='20240101', end_time='20241231')
```

## 注意事项
1. **数据下载**: `get_market_data` 和 `get_market_data_ex` 仅从本地读取数据，如果本地没有数据，返回将为空或不完整。务必先调用 `download_history_data`。
2. **复权处理**: 推荐在获取数据时指定 `dividend_type`，而不是手动计算。
3. **路径配置**: 确保 `xtquant` 库已正确安装，且能够访问到 MiniQMT 或 投研端的数据目录。

## 参考资源
- [API 参考手册](./references/api_reference.md)
- [常量定义](./references/constants.md)
- [完整示例脚本](./src/demo_xtdata.py)
