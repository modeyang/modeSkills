# XtQuant API 速查表

基于 XtQuant SDK 文档整理的常用常量与数据结构。

## 1. 常量定义 (`xtconstant`)

### 交易市场 (Market)
| 常量名 | 说明 |
| :--- | :--- |
| `SH_MARKET` | 上交所 |
| `SZ_MARKET` | 深交所 |
| `MARKET_ENUM_BEIJING` | 北交所 |
| `MARKET_ENUM_SHANGHAI_HONGKONG_STOCK` | 沪港通 |
| `MARKET_ENUM_SHENZHEN_HONGKONG_STOCK` | 深港通 |
| `MARKET_ENUM_SHANGHAI_FUTURE` | 上期所 |
| `MARKET_ENUM_INDEX_FUTURE` | 中金所 |

### 账号类型 (Account Type)
| 常量名 | 说明 |
| :--- | :--- |
| `SECURITY_ACCOUNT` | 股票账号 |
| `CREDIT_ACCOUNT` | 信用账号 |
| `FUTURE_ACCOUNT` | 期货账号 |
| `STOCK_OPTION_ACCOUNT` | 股票期权 |

### 委托类型 (Order Type) - 股票
| 常量名 | 说明 |
| :--- | :--- |
| `STOCK_BUY` | 买入 |
| `STOCK_SELL` | 卖出 |

### 委托类型 (Order Type) - 信用
| 常量名 | 说明 |
| :--- | :--- |
| `CREDIT_BUY` | 担保品买入 |
| `CREDIT_SELL` | 担保品卖出 |
| `CREDIT_FIN_BUY` | 融资买入 |
| `CREDIT_SLO_SELL` | 融券卖出 |
| `CREDIT_BUY_SECU_REPAY` | 买券还券 |
| `CREDIT_DIRECT_CASH_REPAY` | 直接还款 |

### 报价类型 (Price Type)
| 常量名 | 说明 |
| :--- | :--- |
| `FIX_PRICE` | 限价 |
| `LATEST_PRICE` | 最新价 |
| `MARKET_BEST` | 最优五档 |
| `MARKET_CANCEL` | 最优五档即时成交剩余撤销 |
| `MARKET_SPEC` | 对手方最优 |

## 2. 核心类与方法

### `XtQuantTrader`
主要交易控制类。

- `XtQuantTrader(path, session_id)`: 构造函数。
- `start()`: 启动交易线程。
- `connect()`: 连接 MiniQMT，返回 0 成功。
- `subscribe(account)`: 订阅账号，返回 0 成功。
- `register_callback(callback)`: 注册回调类。
- `order_stock(...)`: 同步下单，返回 `order_id`。
- `order_stock_async(...)`: 异步下单，返回 `seq`。
- `cancel_order_stock(account, order_id)`: 撤单。
- `query_stock_asset(account)`: 查询资产。
- `query_stock_positions(account)`: 查询持仓。
- `query_stock_orders(account, cancelable_only)`: 查询委托。
- `query_stock_trades(account)`: 查询成交。

### `StockAccount`
账号对象。

- `StockAccount(account_id, account_type)`: 构造函数。如果不传 `account_type`，默认为股票账号。

### `XtQuantTraderCallback`
回调基类，需继承并重写方法。

- `on_disconnected()`: 连接断开。
- `on_stock_order(order)`: 委托回报。
- `on_stock_trade(trade)`: 成交回报。
- `on_order_error(error)`: 下单错误。
- `on_cancel_error(error)`: 撤单错误。
- `on_account_status(status)`: 账号状态改变。

## 3. 数据结构

### `XtAsset` (资产)
- `account_id`: 账号
- `cash`: 可用资金
- `frozen_cash`: 冻结资金
- `market_value`: 持仓市值
- `total_asset`: 总资产

### `XtOrder` (委托)
- `order_id`: 订单编号
- `order_sysid`: 柜台编号
- `stock_code`: 证券代码
- `order_volume`: 委托数量
- `price`: 委托价格
- `traded_volume`: 成交数量
- `order_status`: 委托状态 (如 `xtconstant.ORDER_REPORTED`)

### `XtTrade` (成交)
- `traded_id`: 成交编号
- `traded_price`: 成交均价
- `traded_volume`: 成交数量
- `traded_amount`: 成交金额
