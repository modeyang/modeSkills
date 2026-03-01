# A-Share Market Data MCP Server

A股行情数据 MCP 服务器 - 提供实时行情、K线数据、技术指标和资金流向分析。

## 功能特性 (Features)

### 6个核心工具 (6 Core Tools)

| 工具 | 描述 |
|------|------|
| `get_realtime_quote` | 实时股票行情查询 |
| `get_kline_data` | 历史K线数据 (日/周/月线) |
| `get_tech_indicator` | 技术指标计算 (MA/MACD/RSI/KDJ) |
| `batch_query_quotes` | 批量查询实时行情 (最多50只) |
| `get_fund_flow` | 个股资金流向分析 |
| `get_industry_flow` | 行业资金流向排名 |

### 数据源 (Data Sources)

- **主要数据源**: AKShare (免费, 无需token)
- **备选数据源**: 选股宝 API (已集成)
- **专业用户**: 支持 Tushare (需要token)

### 传输协议 (Transports)

- **Stdio**: MCP协议标准传输 (默认)
- **HTTP/SSE**: 对外HTTP服务接口

---

## 安装 (Installation)

### 1. 安装依赖 (使用 uv)

```bash
cd ~/.claude/servers/a-share-market-data
uv sync
```

**注意**: `uv sync` 会自动从 `pyproject.toml` 读取依赖并安装。

**备选方案 (使用 pip)**:
```bash
pip install -r requirements.txt
```

### 2. 配置环境变量 (可选)

```bash
cp .env.example .env
# 编辑 .env 文件配置参数
```

### 3. 配置 MCP 服务器 (使用 uv run)

在 `~/.claude/mcp.json` 中已配置:

```json
{
  "mcpServers": {
    "a-share-market-data": {
      "command": "/opt/homebrew/bin/uv",
      "args": ["run", "--directory", "/Users/yanggenxing/.claude/servers/a-share-market-data", "python", "server.py"],
      "env": {
        "MCP_TRANSPORT": "stdio"
      }
    }
  }
}
```

**运行服务器** (使用 uv):
```bash
cd ~/.claude/servers/a-share-market-data
uv run server.py
```

---

## 使用示例 (Usage Examples)

### 1. 实时行情查询

```python
# 获取平安银行实时行情
get_realtime_quote(stock_code="000001")

# 返回JSON格式
get_realtime_quote(stock_code="600000", response_format="json")
```

**返回数据**:
```json
{
  "stock_code": "000001",
  "stock_name": "平安银行",
  "current_price": 12.45,
  "change": 0.23,
  "change_percent": 1.88,
  "volume": 12345678,
  "amount": 154321000.00,
  "high": 12.58,
  "low": 12.30,
  "timestamp": "2025-01-03 15:00:00"
}
```

### 2. K线数据查询

```python
# 获取日K线数据 (默认250个交易日)
get_kline_data(stock_code="000001", period="daily")

# 获取周线数据
get_kline_data(stock_code="600000", period="weekly")

# 指定日期范围
get_kline_data(
    stock_code="000001",
    start_date="20240101",
    end_date="20241231",
    limit=100
)
```

### 3. 技术指标分析

```python
# MACD指标
get_tech_indicator(stock_code="000001", indicator="macd")

# 20日移动平均线
get_tech_indicator(stock_code="600000", indicator="ma", period=20)

# RSI指标
get_tech_indicator(stock_code="000001", indicator="rsi", period=14)
```

### 4. 批量行情查询

```python
# 批量查询多只股票
batch_query_quotes(stock_codes=["000001", "600000", "000002"])

# 只返回特定字段
batch_query_quotes(
    stock_codes=["000001", "600000"],
    fields=["code", "name", "price", "change", "change_pct"]
)
```

### 5. 资金流向分析

```python
# 个股资金流向 (最近5天)
get_fund_flow(stock_code="000001")

# 最近20天资金流向
get_fund_flow(stock_code="600000", days=20)
```

### 6. 行业资金流向

```python
# 全部行业资金流向排名
get_industry_flow(market="all", limit=30)

# 上海市场行业排名
get_industry_flow(market="sh", limit=20)
```

---

## HTTP 服务 (HTTP Service)

### 启动 HTTP 服务器 (使用 uv run)

```bash
# 设置环境变量
export MCP_TRANSPORT=http
export MCP_HTTP_PORT=8000

# 启动服务器 (使用 uv)
uv run server.py
```

### HTTP 接口

| 端点 | 方法 | 描述 |
|------|------|------|
| `/health` | GET | 健康检查 |
| `/sse` | GET | SSE 连接端点 |
| `/tools/{tool_name}` | POST | 调用工具 |

### 健康检查

```bash
curl http://localhost:8000/health
```

**响应**:
```json
{
  "status": "healthy",
  "server": "a_share_market_data_mcp",
  "version": "1.0.0"
}
```

### MCP 配置 (HTTP 模式)

```json
{
  "mcpServers": {
    "a-share-market-data": {
      "type": "http",
      "url": "http://localhost:8000/sse"
    }
  }
}
```

---

## 配置说明 (Configuration)

### 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `PRIMARY_DATA_SOURCE` | `akshare` | 主要数据源 (akshare/tushare) |
| `TUSHARE_TOKEN` | - | Tushare API token |
| `API_TIMEOUT` | `30` | API 超时时间 (秒) |
| `ENABLE_CACHE` | `true` | 启用缓存 |
| `CACHE_TTL_REALTIME` | `60` | 实时数据缓存时间 (秒) |
| `CACHE_TTL_HISTORICAL` | `3600` | 历史数据缓存时间 (秒) |
| `MCP_TRANSPORT` | `stdio` | 传输协议 (stdio/http) |
| `MCP_HTTP_PORT` | `8000` | HTTP 服务端口 |
| `ENABLE_CORS` | `true` | 启用 CORS |
| `RATE_LIMIT_ENABLED` | `true` | 启用速率限制 |
| `CHARACTER_LIMIT` | `25000` | 响应字符限制 |

### K线周期参数

| 值 | 说明 |
|----|------|
| `daily` | 日线 |
| `weekly` | 周线 |
| `monthly` | 月线 |

### 复权类型参数

| 值 | 说明 |
|----|------|
| `qfq` | 前复权 (默认) |
| `hfq` | 后复权 |
| `none` | 不复权 |

### 技术指标类型

| 指标 | 说明 |
|------|------|
| `ma` | 移动平均线 |
| `macd` | MACD 指标 |
| `rsi` | RSI 相对强弱指标 |
| `kdj` | KDJ 随机指标 |
| `boll` | 布林带 |
| `cci` | CCI 顺势指标 |
| `atr` | ATR 真实波幅 |
| `volume_ma` | 量均线 |

---

## 测试 (Testing)

```bash
# 运行所有测试 (使用 uv run)
uv run pytest tests/ -v --asyncio-mode=auto

# 测试特定工具
uv run pytest tests/test_realtime_quote.py -v

# 测试覆盖率
uv run pytest --cov=. tests/
```

---

## 故障排除 (Troubleshooting)

### 问题: 股票代码未找到

**错误信息**: `Stock code 'XXXXXX' not found`

**解决方案**:
1. 确认股票代码为6位数字
2. 尝试添加交易所前缀: `sz000001` 或 `sh600000`
3. 检查股票是否正常交易

### 问题: API 请求超时

**错误信息**: `Request timed out`

**解决方案**:
1. 检查网络连接
2. 增加 `API_TIMEOUT` 配置值
3. 稍后重试

### 问题: 数据截断

**错误信息**: `Response truncated...`

**解决方案**:
1. 使用 `limit` 参数减少返回数据量
2. 使用 `start_date` 和 `end_date` 缩小日期范围
3. 使用 `response_format="json"` 获取更紧凑的格式

### 问题: K线数据不足

**错误信息**: `Insufficient price data to calculate indicator`

**解决方案**:
1. 检查股票是否有足够交易历史
2. 尝试使用更短的 `period` 参数
3. 更换其他股票代码

---

## 数据来源 (Data Sources)

### AKShare

- **文档**: https://akshare.akfamily.xyz/
- **更新频率**: 实时/每日
- **数据覆盖**: 全部A股

### 选股宝 API

- **端点**: https://flash-api.xuangubao.cn/api/pool/detail?pool_name=limit_up
- **数据类型**: 涨停板数据

---

## 许可证 (License)

MIT License

---

## 相关文档 (Related Documentation)

- [MCP 官方文档](https://modelcontextprotocol.io/)
- [AKShare 文档](https://akshare.akfamily.xyz/)
- [FastMCP 指南](~/.claude/skills/mcp-builder/)
- [QuantStock 项目](/Obsidian Vault/AIForFinance/QuantStock/)
