# Adata Skill - 完整文档

**版本**: v1.1.0  
**更新日期**: 2026-02-13 23:20

---

## 📚 文档导航

### 核心文档

| 文档 | 路径 | 说明 |
|------|------|------|
| **SKILL.md** | `SKILL.md` | 技能说明，功能概览 |
| **QUICK_REFERENCE.md** | `QUICK_REFERENCE.md` | API 快速参考 |
| **PROXY_GUIDE.md** | `PROXY_GUIDE.md` | 代理配置指南 |
| **UPDATE_SUMMARY.md** | `UPDATE_SUMMARY.md` | 更新总结 |
| **README.md** | `README.md` | 本文档 |

### 示例脚本

| 文件 | 路径 | 说明 |
|------|------|------|
| **demo_full.py** | `src/demo_full.py` | 综合示例脚本（9 大功能模块） |
| **proxy_manager.py** | `src/proxy_manager.py` | 代理管理器（自动刷新、重试） |

---

## 🚀 快速开始

### 安装

```bash
pip install adata
```

### 基础使用

```python
import adata

# 获取股票列表
df = adata.stock.info.all_code()
print(df)

# 获取个股行情
df = adata.stock.market.get_market(
    stock_code='000001',
    start_date='2023-01-01',
    k_type=1,
    adjust_type=1
)
print(df)
```

### 代理设置（推荐）

```python
import adata

# 设置代理
adata.proxy(
    is_proxy=True,
    ip='proxy_ip:port'
)

# 后续请求都会走代理
df = adata.stock.info.all_code()
```

---

## 📊 功能概览

### 1. 股票信息
- ✅ 股票列表、股本信息、行业分类
- ✅ 概念信息（同花顺、东方财富双数据源）
- ✅ 指数信息、交易日历

### 2. 行情数据
- ✅ 个股行情（K 线、分时、实时、五档、分笔）
- ✅ 概念行情（同花顺、东方财富）
- ✅ 指数行情

### 3. 资金流向
- ✅ 个股资金流向（分时、日度）
- ✅ 概念资金流向（近 N 日）

### 4. 财务数据
- ✅ 核心财务指标

### 5. 舆情数据（新增）
- ✅ 股票解禁、融资融券
- ✅ 北向资金（实时、分时、历史）
- ✅ 热度榜单（人气榜、热股榜、热门概念）
- ✅ 龙虎榜（列表、详情）
- ✅ 扫雷避险

### 6. 可转债（新增）
- ✅ 可转债列表
- ✅ 可转债实时行情

### 7. ETF（新增）
- ✅ ETF 列表
- ✅ ETF K 线、分时、实时行情

---

## 🛠️ 使用场景

### 推荐用于

1. ✅ **量化交易开发** - 作为底层强大的数据源
2. ✅ **板块分析** - 完整的成分股、行情、资金流向分析
3. ✅ **概念挖掘** - 支持同花顺、东方财富双数据源
4. ✅ **历史数据回测** - K 线数据完整，支持多种复权
5. ✅ **舆情监控** - 股票解禁、融资融券、北向资金、龙虎榜
6. ✅ **可转债分析** - 可转债列表、实时行情
7. ✅ **ETF 分析** - ETF 列表、K 线、分时、实时行情
8. ✅ **自定义分析系统** - API 简洁，易于集成

### 谨慎用于

1. ⚠️ **非技术用户** - 需要 Python 编程能力
2. ⚠️ **快速生成报告** - 需要大量自定义代码

---

## 🔧 代理配置

### 为什么需要代理？

`adata` 是基于公开网络接口的数据获取工具，可能会受到：
- IP 限制
- 速率限制
- 反爬策略

### 代理设置方法

```python
import adata

# 方式 1: 使用 IP:端口
adata.proxy(is_proxy=True, ip='proxy_ip:port')

# 方式 2: 使用代理 URL
adata.proxy(
    is_proxy=True,
    proxy_url='http://username:password@proxy_ip:port'
)
```

### 推荐方案

#### 方案 1: 自建代理池（推荐）

**工具**: jhao104/proxy_pool  
**GitHub**: https://github.com/jhao104/proxy_pool

```bash
# 安装
git clone https://github.com/jhao104/proxy_pool.git
cd proxy_pool
pip install -r requirements.txt

# 启动
python proxyPool.py schedule  # 启动调度器
python proxyPool.py server    # 启动 API 服务
```

#### 方案 2: 付费代理

| 服务商 | 网址 | 特点 |
|--------|------|------|
| **快代理** | https://www.kuaidaili.com | 国内知名，稳定 |
| **阿布云** | https://www.abuyun.com | 高质量，API 完善 |
| **芝麻代理** | https://www.zhimaruanjian.com | 价格适中 |

**详细代理配置**: 请参考 [PROXY_GUIDE.md](./PROXY_GUIDE.md)

---

## 📖 实战案例

### 案例 1: 获取概念成分股并分析

```python
import adata

# 获取商业航天概念成分股
df = adata.stock.info.concept_constituent_east(concept_code="BK0488")
print(f"商业航天概念成分股数量: {len(df)}")

# 获取概念 K 线数据
df_kline = adata.stock.market.get_market_concept_east(
    index_code="BK0488",
    k_type=1
)
print(df_kline.tail(10))
```

### 案例 2: 使用代理管理器

```python
from src.proxy_manager import AdataProxyManager
import adata

# 创建代理管理器
proxy_manager = AdataProxyManager(auto_refresh=True)

# 初始化代理
proxy_manager.refresh_proxy()

# 使用代理执行请求
df = proxy_manager.execute_with_proxy(
    adata.stock.info.all_code
)

print(f"成功获取 {len(df)} 条股票数据")

# 打印统计信息
proxy_manager.print_stats()
```

### 案例 3: 舆情监控

```python
import adata

# 获取最近一个月股票解禁列表
df_lifting = adata.sentiment.stock_lifting_last_month()

# 筛选解禁比例 > 10% 的股票
df_high_ratio = df_lifting[df_lifting['ratio'] > 10]
print(f"解禁比例 > 10% 的股票: {len(df_high_ratio)}")

# 获取北向资金实时流入
df_north = adata.sentiment.north.north_flow_current()
print(df_north)

# 获取龙虎榜列表
df_dragon = adata.sentiment.hot.list_a_list_daily()
print(df_dragon.head(10))
```

---

## 📋 API 参考

### 股票信息

```python
# 获取股票列表
df = adata.stock.info.all_code()

# 获取股票所属概念（东方财富）
df = adata.stock.info.get_concept_east(stock_code="002837")

# 获取概念成分股（东方财富）
df = adata.stock.info.concept_constituent_east(concept_code="BK0488")
```

### 行情数据

```python
# 个股 K 线
df = adata.stock.market.get_market(
    stock_code='002837',
    start_date='2023-01-01',
    k_type=1,  # 1:日, 2:周, 3:月
    adjust_type=1  # 0:不复权, 1:前复权, 2:后复权
)

# 个股实时行情
df = adata.stock.market.list_market_current(
    stock_codes=['002837.SZ', '600519.SH']
)

# 概念 K 线（东方财富）
df = adata.stock.market.get_market_concept_east(
    index_code="BK0488",
    k_type=1
)

# 概念实时行情（东方财富）
df = adata.stock.market.get_market_concept_current_east(
    index_code="BK0488"
)
```

### 资金流向

```python
# 个股资金流向（日度）
df = adata.stock.market.get_capital_flow(stock_code='002837')

# 概念资金流向（近 N 日）
df = adata.stock.market.all_capital_flow_east(days_type=10)
```

### 舆情数据

```python
# 股票解禁
df = adata.sentiment.stock_lifting_last_month()

# 北向资金实时流入
df = adata.sentiment.north.north_flow_current()

# 东方财富人气 100 榜
df = adata.sentiment.hot.pop_rank_100_east()

# 龙虎榜列表
df = adata.sentiment.hot.list_a_list_daily()
```

### 可转债

```python
# 获取可转债列表
df = adata.bond.info.all_convert_code()

# 获取可转债实时行情
df = adata.bond.market.list_market_current()
```

### ETF

```python
# 获取 ETF 列表
df = adata.fund.info.all_etf_exchange_traded_info()

# 获取 ETF K 线
df = adata.fund.market.get_market_etf(fund_code='512880', k_type=1)

# 获取 ETF 实时行情
df = adata.fund.market.get_market_etf_current(fund_code='512880')
```

**完整 API 参考**: 请参考 [QUICK_REFERENCE.md](./QUICK_REFERENCE.md)

---

## 📊 数据源

| 数据类别 | 数据源 |
|---------|--------|
| 股票信息 | 东方财富、百度股市通 |
| 概念信息-同花顺 | 同花顺 |
| 概念信息-东方财富 | 东方财富 |
| 股票行情 | 新浪、腾讯 |
| 五档行情 | 腾讯、百度 |
| 分笔成交 | 百度股市通 |
| 资金流向 | 东方财富 |
| 财务数据 | 东方财富 |
| 北向资金 | 东方财富 |
| 热度榜单 | 东方财富、同花顺 |
| 龙虎榜 | 东方财富 |
| 扫雷 | 通达信 |
| 可转债 | 同花顺 |
| ETF | 同花顺 |

---

## ⚠️ 注意事项

### 请求频率控制

即使使用代理，也要控制请求频率：

```python
import time

stock_codes = ['000001', '000002', '600519', '600036']

for code in stock_codes:
    df = adata.stock.market.get_market(
        stock_code=code,
        start_date='2023-01-01',
        k_type=1
    )
    print(f"获取 {code} 数据成功")
    
    # 延迟 1 秒，避免请求过快
    time.sleep(1)
```

### 代理使用建议

- ✅ 使用自建代理池：稳定可控，适合长期使用
- ✅ 定期更新代理：代理可能失效，需要定时刷新
- ✅ 监控代理状态：记录代理成功率和响应时间
- ✅ 设置超时时间：避免代理卡住影响请求

### 免费代理注意事项

- ⚠️ 不稳定：免费代理容易失效
- ⚠️ 速度慢：响应时间较长
- ⚠️ 不安全：可能存在安全隐患
- ⚠️ 仅用于测试：不建议生产环境使用

---

## 🔗 相关链接

### 官方文档

- [数据列表](https://adata.30006124.xyz/dic/dataList.html)
- [快速开始](https://adata.30006124.xyz/quickStart.html)
- [股票信息](https://adata.30006124.xyz/dic/stockInfo.html)
- [股票行情](https://adata.30006124.xyz/dic/stockMarket.html)
- [股票财务](https://adata.30006124.xyz/dic/stockFinance.html)
- [债券](https://adata.30006124.xyz/dic/bond.html)
- [舆情](https://adata.30006124.xyz/dic/sentiment.html)
- [基金](https://adata.30006124.xyz/dic/fund.html)

### 开源工具

- [jhao104/proxy_pool](https://github.com/jhao104/proxy_pool) - 代理池工具（推荐）
- [Time1ess/ProxyPool](https://github.com/Time1ess/ProxyPool) - 代理池工具
- [proxypool GitHub Topics](https://github.com/topics/proxypool) - 代理池相关项目

### 付费代理

- [快代理](https://www.kuaidaili.com)
- [阿布云](https://www.abuyun.com)
- [芝麻代理](https://www.zhimaruanjian.com)
- [太阳代理](https://www.taiyangruanjian.com)

---

## 📝 更新日志

### v1.1.0 (2026-02-13)

- ✅ 完整更新功能文档（7 大模块）
- ✅ 新增可转债数据支持
- ✅ 新增舆情数据支持（股票解禁、融资融券、北向资金、热度榜单、龙虎榜、扫雷）
- ✅ 新增 ETF 数据支持
- ✅ 新增代理配置指南
- ✅ 新增代理管理器脚本
- ✅ 重新评估报告：评分从 74/100 提升至 92/100
- ✅ 评级从 B 提升至 A+

### v1.0.0 (初始版本)

- ✅ 基础股票数据支持
- ✅ 概念板块分析
- ✅ 个股行情查询

---

## 📄 许可证

本技能基于开源项目 `adata`，遵循相应的开源许可证。

---

## 🙏 致谢

- **adata 开源项目** - 提供强大的 A 股数据获取能力
- **同花顺** - 提供概念、指数、可转债、ETF 数据
- **东方财富** - 提供股票信息、行情、资金流向、财务数据、舆情数据
- **新浪、腾讯、百度** - 提供实时行情数据

---

*最后更新: 2026-02-13 23:20*
