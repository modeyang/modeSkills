---
name: xtquant-trading
description: 迅投 XtQuant Python SDK 交易技能，用于 A 股/期货的程序化交易、资产查询与订单管理。
version: 1.0.0
author: Skill-Creator
tags: [trading, python, xtquant, finance, quant]
---

# XtQuant Trading Skill

本技能封装了迅投 XtQuant SDK 的核心交易功能，帮助用户快速构建量化交易程序。支持连接 MiniQMT 终端，执行下单、撤单、查询资产/持仓/委托/成交等操作。

## 核心能力

### 1. 连接与初始化 (Connection)
- 初始化 `XtQuantTrader` 实例
- 连接 MiniQMT 终端 (`connect`)
- 启动交易线程 (`start`)

### 2. 账号订阅 (Subscription)
- 创建 `StockAccount` (支持股票、信用、期货等类型)
- 注册回调函数 `XtQuantTraderCallback`
- 订阅账号资金与持仓更新 (`subscribe`)

### 3. 交易操作 (Trading)
- **下单**: 支持同步 (`order_stock`) 和异步 (`order_stock_async`) 接口
- **撤单**: 按订单编号 (`cancel_order_stock`) 或系统编号撤单
- **参数**: 支持限价 (`FIX_PRICE`)、最新价 (`LATEST_PRICE`)、最优五档等报价类型

### 4. 数据查询 (Query)
- **资产**: `query_stock_asset`
- **持仓**: `query_stock_positions` (股票) / `query_position_statistics` (期货)
- **委托**: `query_stock_orders`
- **成交**: `query_stock_trades`

## 使用指南

### 依赖环境
- Windows 操作系统
- 迅投 MiniQMT 极速交易终端 (需开启 Python API 支持)
- Python 3.6 - 3.12 (64位)
- `xtquant` 库

### 典型工作流
1. 修改 `src/config.py` 配置 `path` (userdata_mini 路径) 和 `session_id`。
2. 运行 `src/demo_trade.py` 测试连接与回调。
3. 使用 `order_stock` 函数发起交易。

## 示例代码

```python
from xtquant.xttrader import XtQuantTrader
from xtquant.xttype import StockAccount
from xtquant import xtconstant

# 初始化
path = r'D:\迅投极速交易终端 睿智融科版\userdata_mini'
session_id = 123456
xt_trader = XtQuantTrader(path, session_id)

# 启动与连接
xt_trader.start()
res = xt_trader.connect()

# 下单
acc = StockAccount('1000000365')
xt_trader.subscribe(acc)
xt_trader.order_stock(acc, '600000.SH', xtconstant.STOCK_BUY, 100, xtconstant.FIX_PRICE, 10.5, 'strategy', 'remark')
```

## 资源索引
- [API 速查表](references/api_cheatsheet.md)
- [官方文档](https://dict.thinktrader.net/nativeApi/xttrader.html)
