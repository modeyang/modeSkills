# Adata 常量定义

本文档定义了 adata 库中常用的常量值，避免在代码中使用魔法数字。

## 1. K线类型 (k_type)

用于 `get_market()`, `get_market_concept_ths()`, `get_market_concept_east()`, `get_market_index()` 等函数。

| 值 | 类型 | 说明 |
|---|------|------|
| 1 | 日K | 日线数据，最常用 |
| 2 | 周K | 周线数据 |
| 3 | 月K | 月线数据 |
| 4 | 季K | 季度数据 |
| 5 | 5分钟 | 5分钟K线 |
| 6 | 15分钟 | 15分钟K线 |
| 15 | 15分钟 | 15分钟K线（另一种表示） |
| 30 | 30分钟 | 30分钟K线 |
| 60 | 60分钟 | 60分钟K线 |

**Python 枚举示例**:
```python
class KType:
    DAY = 1      # 日K
    WEEK = 2     # 周K
    MONTH = 3    # 月K
    QUARTER = 4  # 季K
    MIN_5 = 5    # 5分钟
    MIN_15 = 15  # 15分钟
    MIN_30 = 30  # 30分钟
    MIN_60 = 60  # 60分钟
```

## 2. 复权类型 (adjust_type)

用于 `get_market()` 函数，控制价格数据的复权方式。

| 值 | 类型 | 说明 | 适用场景 |
|---|------|------|----------|
| 0 | 不复权 | 原始价格数据 | 查看历史真实价格 |
| 1 | 前复权 | **默认推荐** | 技术分析、趋势判断 |
| 2 | 后复权 | 保持当前价格不变 | 计算当前市值、收益率 |

**说明**:
- **前复权**: 将历史价格向下调整，使当前价格保持不变。适合技术分析，因为价格序列连续。
- **后复权**: 将当前价格向上调整，使历史价格保持不变。适合计算长期收益率。

**Python 枚举示例**:
```python
class AdjustType:
    NONE = 0   # 不复权
    FRONT = 1  # 前复权（推荐）
    BACK = 2   # 后复权
```

## 3. 板块类型 (plate_type)

用于 `get_plate_east()` 函数，指定板块类型。

| 值 | 类型 | 说明 |
|---|------|------|
| 1 | 行业板块 | 按行业分类（如银行、房地产） |
| 2 | 地域板块 | 按地区分类（如上海、深圳） |
| 3 | 概念板块 | 按概念分类（如新能源汽车、人工智能） |

**Python 枚举示例**:
```python
class PlateType:
    INDUSTRY = 1  # 行业
    REGION = 2    # 地域
    CONCEPT = 3   # 概念
```

## 4. 天数类型 (days_type)

用于 `all_capital_flow_east()` 函数，指定资金流向统计天数。

| 值 | 说明 |
|---|------|
| 1 | 近1日资金流向 |
| 5 | 近5日资金流向 |
| 10 | 近10日资金流向 |

**Python 枚举示例**:
```python
class DaysType:
    DAY_1 = 1   # 1日
    DAY_5 = 5   # 5日
    DAY_10 = 10 # 10日
```

## 5. 概念/指数代码前缀

不同数据源的概念/指数代码格式不同。

| 数据源 | 前缀格式 | 示例 | 说明 |
|--------|----------|------|------|
| 同花顺概念 | 8开头 | 885556, 886041 | 同花顺自定义概念指数 |
| 同花顺指数 | 数字 | 000001, 399001 | 官方指数代码 |
| 东方财富概念 | BK开头 | BK0637, BK0897 | 东方财富概念板块 |
| 百度概念 | GN开头 | GN2102, GN2142 | 百度股市通概念 |

**Python 常量示例**:
```python
class IndexPrefix:
    # 同花顺
    THS_CONCEPT = '8'     # 同花顺概念（8开头）
    # 东方财富
    EAST_CONCEPT = 'BK'   # 东方财富概念
    # 百度
    BAIDU_CONCEPT = 'GN'  # 百度概念
```

## 6. 交易所类型 (exchange)

用于 `all_code()` 返回结果的交易所字段。

| 值 | 说明 | 全称 |
|---|------|------|
| SH | 上海证券交易所 | Shanghai Stock Exchange |
| SZ | 深圳证券交易所 | Shenzhen Stock Exchange |
| BJ | 北京证券交易所 | Beijing Stock Exchange |

**Python 常量示例**:
```python
class Exchange:
    SH = 'SH'  # 上交所
    SZ = 'SZ'  # 深交所
    BJ = 'BJ'  # 北交所
```

## 7. 股票代码规则

| 市场 | 代码范围 | 说明 |
|------|----------|------|
| 沪市主板 | 600xxx, 601xxx, 603xxx, 605xxx | 上海证券交易所主板 |
| 沪市科创板 | 688xxx | 科创板 |
| 深市主板 | 000xxx, 001xxx | 深圳证券交易所主板 |
| 深市中小板 | 002xxx | 中小板（已合并入主板） |
| 深市创业板 | 300xxx | 创业板 |
| 北交所 | 8xxxxx, 4xxxxx | 北京证券交易所 |

**代码验证函数**:
```python
def validate_stock_code(code: str) -> bool:
    """验证股票代码格式"""
    if not code or not code.isdigit():
        return False

    prefix = code[:3]
    valid_prefixes = [
        '000', '001', '002', '300',  # 深市
        '600', '601', '603', '605', '688',  # 沪市
        '8', '4'  # 北交所（8或4开头）
    ]
    return any(prefix.startswith(p[:3]) for p in valid_prefixes) or code[0] in '84'
```

## 8. 行情状态 (trade_status)

用于 `trade_calendar()` 返回结果。

| 值 | 说明 |
|---|------|
| 0 | 非交易日（周末、节假日） |
| 1 | 交易日 |

## 9. 分笔成交类型 (bs_type)

用于 `get_market_bar()` 返回结果。

| 值 | 说明 |
|---|------|
| B | 买入（主动买入） |
| S | 卖出（主动卖出） |

## 10. ETF/债券相关

### ETF 基金代码前缀
| 前缀 | 说明 |
|------|------|
| 5xx | 场内ETF基金 |
| 159xxx | 跨市场ETF |

### 可转债代码规则
| 代码范围 | 说明 |
|----------|------|
| 11xxxx | 上交所可转债 |
| 12xxxx | 深交所可转债 |

## 11. 完整常量类

```python
# coding:utf-8
"""Adata 常量定义"""

class KType:
    """K线类型"""
    DAY = 1
    WEEK = 2
    MONTH = 3
    QUARTER = 4
    MIN_5 = 5
    MIN_15 = 15
    MIN_30 = 30
    MIN_60 = 60


class AdjustType:
    """复权类型"""
    NONE = 0    # 不复权
    FRONT = 1   # 前复权（推荐用于技术分析）
    BACK = 2    # 后复权（推荐用于收益计算）


class PlateType:
    """板块类型"""
    INDUSTRY = 1  # 行业板块
    REGION = 2    # 地域板块
    CONCEPT = 3   # 概念板块


class DaysType:
    """资金流向天数类型"""
    DAY_1 = 1
    DAY_5 = 5
    DAY_10 = 10


class Exchange:
    """交易所类型"""
    SH = 'SH'  # 上海证券交易所
    SZ = 'SZ'  # 深圳证券交易所
    BJ = 'BJ'  # 北京证券交易所


class IndexPrefix:
    """指数/概念代码前缀"""
    THS_CONCEPT = '8'      # 同花顺概念（8开头）
    EAST_CONCEPT = 'BK'    # 东方财富概念
    BAIDU_CONCEPT = 'GN'   # 百度概念


class TradeStatus:
    """交易日历状态"""
    CLOSED = 0  # 非交易日
    OPEN = 1    # 交易日


class DealType:
    """分笔成交类型"""
    BUY = 'B'   # 买入
    SELL = 'S'  # 卖出


# 常用组合配置
class DefaultConfig:
    """默认配置"""
    K_TYPE = KType.DAY         # 默认日K
    ADJUST_TYPE = AdjustType.FRONT  # 默认前复权
    PLATE_TYPE = PlateType.CONCEPT  # 默认概念板块
    DAYS_TYPE = DaysType.DAY_5      # 默认5日资金流
```

## 12. 使用示例

```python
import adata
from .constants import KType, AdjustType, PlateType

# 日K线，前复权
df = adata.stock.market.get_market(
    stock_code='600519',
    start_date='2023-01-01',
    k_type=KType.DAY,          # 等同于 k_type=1
    adjust_type=AdjustType.FRONT  # 等同于 adjust_type=1
)

# 获取概念板块
df = adata.stock.info.get_plate_east(
    stock_code='600020',
    plate_type=PlateType.CONCEPT  # 等同于 plate_type=3
)
```
