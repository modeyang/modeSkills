# jvQuant API 参考

> 备用数据源 API 文档

## 基础信息

- **Base URL**: `https://api.jvquant.com`
- **认证**: Bearer Token
- **文档**: https://jvquant.com/docs

## 认证方式

```python
headers = {"Authorization": f"Bearer {YOUR_TOKEN}"}
```

## API 端点

### 1. 获取大盘概览

```
GET /api/market/overview
```

**响应示例**:
```json
{
  "total_stocks": 5000,
  "up": 2850,
  "down": 1950,
  "flat": 200,
  "limit_up": 45,
  "limit_down": 12,
  "total_amount": 4580000000
}
```

### 2. 获取板块数据

```
GET /api/market/sectors
```

**响应示例**:
```json
{
  "sectors": [
    {
      "name": "半导体",
      "code": "BK0917",
      "pct_chg": 3.2,
      "amount": 520000000
    }
  ]
}
```

### 3. 获取个股行情

```
GET /api/quote/{stock_code}
```

**参数**:
- `stock_code`: 股票代码 (如：600519)

**响应示例**:
```json
{
  "code": "600519",
  "name": "贵州茅台",
  "price": 178.50,
  "pct_chg": 1.2,
  "volume": 125000,
  "amount": 22312500,
  "open": 177.00,
  "pre_close": 176.38
}
```

## 错误码

| 状态码 | 说明 |
|--------|------|
| 200 | 成功 |
| 400 | 请求参数错误 |
| 401 | Token 无效或过期 |
| 403 | 权限不足 |
| 404 | 资源不存在 |
| 429 | 请求频率超限 |
| 500 | 服务器错误 |

## 限流说明

- 普通用户：60 次/分钟
- VIP 用户：300 次/分钟

## Python 调用示例

```python
import requests

TOKEN = "your_token_here"
BASE_URL = "https://api.jvquant.com"

headers = {"Authorization": f"Bearer {TOKEN}"}

# 获取大盘概览
response = requests.get(f"{BASE_URL}/api/market/overview", headers=headers)
data = response.json()

# 获取板块数据
response = requests.get(f"{BASE_URL}/api/market/sectors", headers=headers)
sectors = response.json()

# 获取个股行情
stock_code = "600519"
response = requests.get(f"{BASE_URL}/api/quote/{stock_code}", headers=headers)
quote = response.json()
```

## 注意事项

1. **Token 安全**: 不要将 Token 提交到代码仓库
2. **错误处理**: 建议添加重试机制
3. **数据缓存**: 竞价数据变化快，缓存时间不宜过长
4. **备用方案**: 建议同时配置 adata 作为主要数据源
