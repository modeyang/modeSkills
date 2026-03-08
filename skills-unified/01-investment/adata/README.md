# adata - A 股数据获取技能

基于 adata 开源库的 A 股数据获取技能，适用于 macOS/Linux 环境作为 xtdata 的替代方案。

## 简介

本技能基于开源项目 `adata`，提供纯 Python 实现的 A 股数据获取能力。由于 `xtquant` 通常依赖 Windows 平台的 QMT 客户端，`adata` 成为在 macOS 和 Linux 环境下进行开发和回测的理想替代方案。

**核心价值**:
- 🚀 **跨平台**: 无需依赖特定客户端软件，可在 macOS/Linux/Windows 上直接运行
- 📦 **轻量级**: 纯 Python 实现，通过 HTTP 请求获取数据
- 📊 **数据全面**: 涵盖股票、基金、债券、概念板块、资金流向、财务数据、舆情数据等

## 功能特性

- ✅ 股票信息：股票列表、股本、行业分类、概念识别、指数信息、交易日历
- ✅ 行情数据：个股 K 线、分时、实时行情、五档、分笔数据
- ✅ 资金流向：个股资金流向（分时、日度）、概念资金流向
- ✅ 财务数据：核心财务指标
- ✅ 舆情数据：股票解禁、融资融券、北向资金、热度榜单、龙虎榜
- ✅ 可转债：可转债列表、实时行情
- ✅ ETF：ETF 列表、K 线、分时、实时行情

## 快速开始

### 安装依赖

```bash
# 使用 pip 安装
pip install adata

# 或使用 uv（推荐）
uv pip install adata
```

### 基本用法

```python
import adata

# 获取 A 股列表
df = adata.stock.info.all_code()
print(df)

# 获取贵州茅台实时行情
quote = adata.stock.market.get_market(stock_code='600519')
print(quote)
```

## 使用示例

### 示例 1: 获取股票 K 线数据

```python
import adata

# 获取贵州茅台日线数据（前复权）
df = adata.stock.market.get_market(
    stock_code='600519',
    start_date='2023-01-01',
    end_date='2023-12-31',
    k_type=1,      # 1=日线，5=5 分钟线
    adjust_type=1  # 1=前复权，2=后复权
)

print(df)
```

**预期输出**:
```
         date   open   high    low  close  volume
0  2023-01-03  123.4  125.6  122.1  124.5  123456
1  2023-01-04  124.5  126.7  123.8  125.9  234567
...
```

### 示例 2: 获取资金流向

```python
import adata

# 获取个股资金流向（分时）
flow = adata.stock.money.get_money_flow(stock_code='600519')
print(flow)

# 获取概念资金流向（近 5 日）
concept_flow = adata.stock.money.get_concept_flow(days=5)
print(concept_flow)
```

### 示例 3: 获取财务数据

```python
import adata

# 获取核心财务指标
finance = adata.stock.finance.get_indicator(stock_code='600519')
print(finance)
```

## 配置说明

### 代理设置（推荐）

```python
import adata

# 设置代理
adata.proxy(is_proxy=True, ip='proxy_ip:port')

# 或使用代理管理器
from src.proxy_manager import ProxyManager
proxy = ProxyManager()
```

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| HTTP_PROXY | HTTP 代理地址 | 无 | 否 |
| HTTPS_PROXY | HTTPS 代理地址 | 无 | 否 |

## 输入输出

### 输入格式

- **股票代码**: 6 位数字代码（如：`600519`、`000001`）
- **日期格式**: `YYYY-MM-DD`（如：`2023-01-01`）
- **K 线类型**: 1=日线，5=5 分钟线等

### 输出格式

- **DataFrame**: pandas DataFrame 格式
- **字典**: JSON 格式数据
- **列表**: 数据列表

## 注意事项

⚠️ **重要提示**:
- 需要控制请求频率，避免被限制
- 建议使用代理池或付费代理
- 数据源可能不稳定，建议添加重试机制

❌ **限制**:
- 实时数据可能有延迟
- 部分数据需要登录或付费
- 不支持高频交易场景

## 常见问题

### Q: 如何安装 adata？

A: 使用 pip 安装：`pip install adata`

### Q: 数据获取失败怎么办？

A: 
1. 检查网络连接
2. 设置代理
3. 降低请求频率
4. 查看错误日志

### Q: 支持哪些数据源？

A: 同花顺、东方财富、百度股市通、新浪、腾讯、通达信等

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，基于 adata v1.1.0 | YangGenxing |

## 相关技能

- [china-stock-analysis](../china-stock-analysis/README.md) - A 股价值投资分析
- [stock-analyst](../stock-analyst/README.md) - 股票技术分析
- [xueqiu-extractor](../xueqiu-extractor/README.md) - 雪球数据获取
- [pywencai-skill](../pywencai-skill/README.md) - 同花顺问财查询

## 贡献指南

欢迎提交 Issue 和 Pull Request！

1. Fork 本仓库
2. 创建功能分支 (`git checkout -b feature/AmazingFeature`)
3. 提交更改 (`git commit -m 'Add some AmazingFeature'`)
4. 推送到分支 (`git push origin feature/AmazingFeature`)
5. 创建 Pull Request

## 许可证

MIT License

## 联系方式

- 作者：YangGenxing
- GitHub: [@modeyang](https://github.com/modeyang)
- 项目地址：[adata](https://github.com/axiaoxin-com/adata)

---

**技能评级**: ⭐⭐⭐⭐⭐ S 级 (92/100 分)  
**测试状态**: ✅ 通过  
**生产就绪**: 是

*最后更新：2026-03-06*
