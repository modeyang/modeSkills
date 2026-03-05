# Xueqiu Extractor Skill

雪球股票数据抓取工具，基于 pysnowball 开源库。

## 功能概览

| 分类 | 功能 | 状态 | 命令 |
|------|------|------|------|
| **行情数据** | 实时行情 | ✅ 已完成 | `quote` |
| | 行情详情 | ✅ 已完成 | `detail` |
| | 实时分笔 | ✅ 已完成 | `pankou` |
| **K线数据** | K线 | ✅ 已完成 | `kline` |
| **财务数据** | 业绩指标 | ✅ 已完成 | `indicator` |
| | 利润表 | ✅ 已完成 | `income` |
| | 资产负债表 | ✅ 已完成 | `balance` |
| | 现金流量表 | ✅ 已完成 | `cash_flow` |
| | 业绩预告 | ✅ 已完成 | `forecast` |
| **资金流向** | 资金流向 | ✅ 已完成 | `capital` |
| | 资金流向历史 | ✅ 已完成 | `capital_history` |
| | 资金成交分布 | ✅ 已完成 | `capital_assort` |
| **机构数据** | 机构评级 | ✅ 已完成 | `report` |
| | 十大股东 | ✅ 已完成 | `holders` |
| | 股东人数 | ✅ 已完成 | `holders` |
| | 机构持仓变化 | ✅ 已完成 | `org_change` |
| **投资数据** | 自选列表 | ✅ 已完成 | `watchlist` |
| | 自选详情 | ✅ 已完成 | `watch_stock` |
| | 组合净值 | ✅ 已完成 | `nav` |
| | 组合持仓 | ✅ 已完成 | `rebalancing` |
| | 行业对比 | ✅ 已完成 | `compare` |
| **其他数据** | 股票搜索 | ✅ 已完成 | `search` |
| | 指数信息 | ✅ 已完成 | `index_info` |
| | 指数权重 | ✅ 已完成 | `index_weight` |
| | 指数收益 | ✅ 已完成 | `index_perf` |
| | 融资融券 | ✅ 已完成 | `margin` |
| | 大宗交易 | ✅ 已完成 | `blocktrans` |
| | 分红融资 | ✅ 已完成 | `bonus` |
| | 主营业务 | ✅ 已完成 | `business` |
| | 可转债 | ✅ 已完成 | `bond` |
| | 港股通 | ✅ 已完成 | `northbound` |

## 已支持命令

### 基础行情
```bash
# 实时行情
python3 xueqiu_tool.py quote SZ000001

# 行情详情（含PE/PB等）
python3 xueqiu_tool.py detail SH600519

# 实时分笔（盘口数据）
python3 xueqiu_tool.py pankou SZ000001
```

### K线数据
```bash
# 日K
python3 xueqiu_tool.py kline SZ000001 day 30

# 周K/月K
python3 xueqiu_tool.py kline SZ000001 week 50
python3 xueqiu_tool.py kline SZ000001 month 24

# 分钟K
python3 xueqiu_tool.py kline SZ000001 60m 100
python3 xueqiu_tool.py kline SZ000001 30m 200
```

### 财务报表
```bash
# 业绩指标
python3 xueqiu_tool.py indicator SZ000001

# 利润表
python3 xueqiu_tool.py income SZ000001

# 资产负债表
python3 xueqiu_tool.py balance SZ000001

# 现金流量表
python3 xueqiu_tool.py cashflow SZ000001

# 业绩预告
python3 xueqiu_tool.py forecast SZ000001
```

### 资金流向
```bash
# 资金流向（每分钟）
python3 xueqiu_tool.py capital SZ000001

# 资金流向历史（每日）
python3 xueqiu_tool.py capital_history SZ000001

# 资金成交分布
python3 xueqiu_tool.py capital_assort SZ000001
```

### 机构数据
```bash
# 机构评级
python3 xueqiu_tool.py report SH600519

# 十大股东
python3 xueqiu_tool.py top_holders SZ000001

# 股东人数变化
python3 xueqiu_tool.py holders SZ000001

# 机构持仓变化
python3 xueqiu_tool.py org_change SZ000001
```

### 投资组合
```bash
# 自选列表
python3 xueqiu_tool.py watchlist

# 自选详情
python3 xueqiu_tool.py watch_stock <list_id>

# 组合净值
python3 xueqiu_tool.py nav ZH2567925

# 组合持仓
python3 xueqiu_tool.py rebalancing ZH2567925
```

### 其他
```bash
# 股票搜索
python3 xueqiu_tool.py search 茅台

# 行业对比
python3 xueqiu_tool.py compare SZ000001

# 融资融券
python3 xueqiu_tool.py margin SZ000001

# 大宗交易
python3 xueqiu_tool.py blocktrans SZ000001

# 分红融资
python3 xueqiu_tool.py bonus SZ000001

# 主营业务
python3 xueqiu_tool.py business SZ000001

# 可转债
python3 xueqiu_tool.py bond
```

## 使用方法

### 1. 环境设置
```bash
cd /root/clawd/skills/xueqiu-extractor

# 激活虚拟环境
source .venv/bin/activate

# 加载 Cookie 配置（推荐）
source .env

# 或手动设置
export XUEQIU_COOKIE="xq_is_login=1;u=xxx;xq_a_token=xxx"
```

### 2. Cookie 配置

Cookie 已保存在 `.env` 文件中。如需更新：

1. 用浏览器登录雪球 (https://xueqiu.com)
2. 打开开发者工具 (F12) → Network
3. 刷新页面，查找任意请求
4. 复制 Request Headers 中的完整 `Cookie`
5. 更新 `.env` 文件

> **注意**: Cookie 会定期过期，如遇到 403 错误，请重新获取并更新

## 待补充功能

### 高优先级

| 功能 | 描述 | 复杂度 |
|------|------|--------|
| **雪球帖子抓取** | 抓取用户帖子内容（如 https://xueqiu.com/7818268934/376127482） | 中 |
| **评论抓取** | 获取帖子的评论和回复 | 中 |
| **大V观点跟踪** | 跟踪特定用户的发言 | 中 |
| **组合对比** | 组合净值走势对比 | 低 |
| **技术指标** | MACD/RSI/KDJ 等技术指标计算 | 中 |
| **数据导出** | 导出为 CSV/Excel 格式 | 低 |

### 中优先级

| 功能 | 描述 | 复杂度 |
|------|------|--------|
| **基金数据** | 基金详情、净值、持仓 | 低 |
| **指数数据** | 指数详情、权重、收益 | 低 |
| **港股通数据** | 北向/南向持股数据 | 低 |
| **可转债数据** | 可转债信息、定价分析 | 中 |
| **数据缓存** | 减少重复请求，支持离线查看 | 中 |

### 低优先级

| 功能 | 描述 | 复杂度 |
|------|------|--------|
| **自动刷新Token** | 检测 Token 过期并自动刷新 | 高 |
| **请求限流** | 控制请求频率，避免封禁 | 低 |
| **多账户支持** | 支持多个雪球账号 | 中 |
| **数据可视化** | 生成 K 线图、走势图 | 高 |
| **Webhook 通知** | 价格报警、异动通知 | 中 |

## 文件结构

```
xueqiu-extractor/
├── SKILL.md              # 本文档
├── README.md             # 快速开始
├── xueqiu_tool.py        # 主工具（完整版）
├── xueqiu_data.py        # pysnowball 封装版
├── xueqiu_light.py       # 轻量版（无依赖）
├── xueqiu_browser.py     # 浏览器自动化版（待完善）
├── xueqiu.py             # 基础 HTTP 版
├── output/               # 数据输出目录
└── .venv/               # 虚拟环境
```

## 集成建议

### 集成到投资工作流

```bash
# 1. 获取股票行情
python3 xueqiu_tool.py detail SH600519 > data/quote.json

# 2. 获取财务数据
python3 xueqiu_tool.py indicator SH600519 > data/indicator.json

# 3. 生成分析报告
python3 analyze.py data/quote.json data/indicator.json
```

### 结合其他数据源

| 数据源 | 用途 | 集成方式 |
|--------|------|----------|
| akshare | 财务数据补充 | Python 脚本 |
| eastmoney | 研报信息 | API |
| 公众号/抖音 | 舆情分析 | 现有工作流 |

## 注意事项

1. **Token 有效期** - 雪球 Token 可能会过期，需要定期更新
2. **请求频率** - 建议控制请求频率，避免触发反爬
3. **数据准确性** - 仅供参考，不构成投资建议
4. **合规使用** - 遵守雪球使用条款

## 相关链接

- **pysnowball**: https://github.com/uname-yang/pysnowball
- **雪球 API 文档**: 雪球网页端
- **获取 Token**: https://blog.crackcreed.com/diy-xue-qiu-app-shu-ju-api/
