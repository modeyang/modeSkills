# jvQuant API 参考文档

## 1. 安装与配置
```bash
pip install jvquant
```
Python 版本要求: >= 3

## 2. WebSocket 行情接口
用于获取实时行情数据。

### 初始化
```python
import jvQuant
ws = jvQuant.websocket_client
wsclient = ws.Construct(
    market="ab",        # ab: 沪深, us: 美股, hk: 港股
    token="YOUR_TOKEN",
    log_level=logging.INFO,
    log_handle=your_log_func,
    data_handle=your_raw_data_func,
    ab_lv1_handle=your_lv1_func,
    ab_lv2_handle=your_lv2_func,
    ab_lv10_handle=your_lv10_func
)
```

### 订阅方法
- `wsclient.add_lv1(["code1", "code2"])`: 订阅 Level 1 基础行情
- `wsclient.add_lv2(["code1", "code2"])`: 订阅 Level 2 行情
- `wsclient.add_lv10(["code1", "code2"])`: 订阅十档行情

### 代码示例格式
- 股票: `600519` (沪), `000001` (深)
- 指数: `i000001` (上证指数)

## 3. SQL 在线数据库接口
用于查询历史数据和静态信息。

### 初始化
```python
import jvQuant
sql = jvQuant.sql_client
client = sql.Construct(token, log_level)
```

### 常用方法
| 方法名 | 描述 | 参数示例 |
|--------|------|----------|
| `bond()` | 获取所有可转债信息 | 无 |
| `industry()` | 获取申万行业分类 | 无 |
| `level_queue(code)` | Level2 千档盘口 | `"600519"` |
| `order_book(code, offset)` | Level2 逐笔委托 | `"000001", 0` (0为最新) |
| `minute(code, date, type)` | 历史分时数据 | `"600519", '2016-06-21', 2` |
| `kline(code, type, adjust, period, ?)` | K线数据 | `"600519", "stock", "前复权", "week", 2` |
| `download_history(year)` | 下载指定年份历史数据 | `"2024"` |
| `query(sql, page, sort, type)` | 智能语义查询 | `"市值大于20亿", 1, 0, "QRR"` |

### 语义查询示例
支持自然语言组合查询，例如：
> "主板,非ST,价格,近5日涨幅,市盈率，市值大于20亿小于100亿，量比，营业额，利润率，利润，行业，股东人数，IPO时间"

## 4. 服务器分配接口
通过 HTTP GET 请求获取最新的服务器地址。

URL 模板: `http://jvQuant.com/query/server?market=<market>&type=<type>&token=<Token>`

- **market**: `ab` (沪深), `us` (美股), `hk` (港股)
- **type**: `websocket` (行情), `trade` (交易)
