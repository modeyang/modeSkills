# jvquant 交易接口技能 - 更新指南

## 概述

我已经为您构建并配置了完整的 jvquant 交易接口技能，现在向您详细介绍如何使用。

## 技能位置

- **技能目录**: `/Users/yanggenxing/.openclaw/skills/jvquant/`
- **配置文件**: `/Users/yanggenxing/.openclaw/skills/jvquant/config.json`

## 文件结构

```
/Users/yanggenxing/.openclaw/skills/jvquant/
├── SKILL.md           # 技能描述文档
├── README.md          # 使用说明文档
├── USAGE_GUIDE.md     # 详细使用指南
├── jvquant_api.py     # 核心API实现
├── config.json        # 配置文件模板
└── example_usage.py   # 使用示例脚本
```

## 配置步骤

### 1. 获取 jvquant 服务
- 访问 https://jvquant.com 获取服务
- 获得专属的柜台服务器地址
- 获取 API token

### 2. 配置文件设置
编辑 `/Users/yanggenxing/.openclaw/skills/jvquant/config.json`：

```json
{
  "server_url": "http://your-jvquant-server.com",
  "api_token": "your-api-token-here",
  "default_account": {
    "account_number": "your-account-number",
    "password": "your-password"
  },
  "trading_limits": {
    "max_single_order_amount": 1000000,
    "max_daily_amount": 10000000
  },
  "risk_controls": {
    "stop_loss_rate": 0.05,
    "take_profit_rate": 0.10,
    "max_position_ratio": 0.2
  }
}
```

## 使用方法

### 1. 导入模块
```python
import sys
sys.path.append('/Users/yanggenxing/.openclaw/skills/jvquant')
from jvquant_api import JvQuantTrader
```

### 2. 初始化交易客户端
```python
trader = JvQuantTrader(
    server_url="your_server_address",
    token="your_api_token"
)
```

### 3. 登录获取交易凭证
```python
result = trader.login("your_account", "your_password")
if result['code'] == '0':
    print("登录成功")
else:
    print("登录失败:", result['message'])
```

### 4. 执行交易操作

#### 买入操作
```python
result = trader.buy(
    code="000001",      # 证券代码
    name="平安银行",     # 证券名称
    price=10.50,        # 委托价格
    volume=1000         # 委托数量
)
```

#### 卖出操作
```python
result = trader.sell(
    code="000001",      # 证券代码
    name="平安银行",     # 证券名称
    price=11.00,        # 委托价格
    volume=500          # 委托数量
)
```

#### 撤销委托
```python
result = trader.cancel_order("order_id_to_cancel")
```

### 5. 查询功能

#### 查询持仓
```python
holdings = trader.get_holdings()
print(f"总资产: {holdings['total']}")
print(f"可用资金: {holdings['usable']}")
```

#### 查询交易记录
```python
records = trader.get_trade_records()
for record in records['list']:
    print(f"证券: {record['name']}, 状态: {record['status']}")
```

## 功能特性

1. **登录认证** - 连接券商柜台并获取交易凭证
2. **交易委托** - 支持买入和卖出操作
3. **订单管理** - 支持撤销已提交的委托
4. **持仓查询** - 实时获取账户持仓信息
5. **交易记录** - 查询历史交易详情

## 安全注意事项

- 请妥善保管交易凭证和密码信息
- 交易凭证(ticket)有有效期，需注意及时更新
- 建议在非交易时间先进行测试
- 设置适当的风险控制参数

## 结合X博主信息

您可以结合之前构建的X博主监听功能，利用博主提供的市场信息，通过jvquant技能自动执行交易策略。例如：

1. 当X博主(@twikejin、@kst51886等)发布股票分析时
2. 分析博主的观点和推荐
3. 通过jvquant API执行相应的买入或卖出操作
4. 实现自动化的量化交易策略

## 故障排除

- 如果遇到连接问题，请确认服务器地址和网络连接
- 如果认证失败，请检查token和账户信息
- 如果交易失败，请检查证券代码、价格和数量是否符合交易所规则

要开始使用，请先完成配置文件设置，然后根据需求调用相应的交易接口。