# pywencai-skill

同花顺问财数据查询工具，基于 [pywencai](https://github.com/zsrl/pywencai) 开源库。

## 功能概览

| 分类 | 功能 | 说明 |
|------|------|------|
| **基础查询** | 股票行情 | 通过自然语言查询股票基本数据 |
| **资金面** | 资金流向 | 查询主力资金、北向资金流入流出 |
| **技术面** | 技术选股 | 涨停、MACD金叉、RSI超卖等 |
| **基本面** | 财务筛选 | 低PE、低PB、高ROE等 |
| **概念板块** | 概念选股 | 查询概念板块成分股 |
| **龙虎榜** | 龙虎榜数据 | 每日龙虎榜股票 |

## 安装

```bash
cd skills/pywencai-skill

# 创建虚拟环境
uv venv
source .venv/bin/activate

# 安装依赖
uv pip install -e .

# 或使用 pip
pip install -e .
```

## Cookie 配置

**必需步骤** - 同花顺需要登录才能查询数据：

1. 浏览器登录同花顺 (https://www.iwencai.com)
2. 打开开发者工具 (F12) → Network
3. 刷新页面
4. 查找任意请求，复制 Request Headers 中的 Cookie
5. 保存 Cookie：

```bash
# 方式1: 环境变量
export WENCAI_COOKIE="your_cookie_here"

# 方式2: 保存到文件
echo "your_cookie_here" > cookie.txt
```

## 使用方法

### 预设查询

```bash
source .venv/bin/activate

# 基本行情
python3 wencai_tool.py quote 网宿科技
python3 wencai_tool.py quote SZ300017

# 资金流向
python3 wencai_tool.py capital              # 今日资金流向
python3 wencai_tool.py northbound           # 北向资金

# 技术选股
python3 wencai_tool.py limit_up            # 昨日涨停
python3 wencai_tool.py limit_down          # 昨日跌停
python3 wencai_tool.py macd_goldencross   # MACD金叉
python3 wencai_tool.py rsi_oversold       # RSI超卖

# 基本面筛选
python3 wencai_tool.py pe_low              # 市盈率<20
python3 wencai_tool.py pe_high             # 市盈率>100
python3 wencai_tool.py pb_low              # 市净率<2
python3 wencai_tool.py roe_high           # ROE>15%

# 概念板块
python3 wencai_tool.py industry CDN       # CDN概念
python3 wencai_tool.py industry 边缘计算   # 边缘计算概念

# 龙虎榜
python3 wencai_tool.py lhb                # 今日龙虎榜
python3 wencai_tool.py lhb_buy            # 龙虎榜净买入
```

### 自定义查询

```bash
# 自然语言查询
python3 wencai_tool.py query "网宿科技的资金流向"
python3 wencai_tool.py query "最近5日主力资金流入"
python3 wencai_tool.py query "股价站上年线的股票"
python3 wencai_tool.py query "成交量放大的股票"
python3 wencai_tool.py query "突破新高的股票"
```

### 列出所有预设查询

```bash
python3 wencai_tool.py list
```

## 输出格式

查询结果会自动保存到 `output/` 目录：

- **CSV 文件** - 便于 Excel 打开
- **JSON 文件** - 便于程序处理

```bash
# 示例输出
$ python3 wencai_tool.py quote 网宿科技

📊 网宿科技
============================================================
    序号      股票代码    股票名称   涨跌幅   主力净流入...
0   1     SZ300017    网宿科技   1.81%   ...
...
共 1 条数据

💾 CSV 已保存: output/quote_网宿科技_20260213_223000.csv
💾 JSON 已保存: output/quote_网宿科技_20260213_223000.json
```

## 常见查询示例

### 资金面

| 查询 | 命令 |
|------|------|
| 今日资金流向 | `capital` |
| 北向资金流入 | `northbound` |
| 主力资金流入 | `query "最近5日主力资金流入"` |
| 资金流出 | `query "今日资金流出"` |

### 技术面

| 查询 | 命令 |
|------|------|
| 涨停股票 | `limit_up` |
| 跌停股票 | `limit_down` |
| MACD金叉 | `macd_goldencross` |
| RSI超卖 | `rsi_oversold` |
| 站上均线 | `query "股价站上20日均线"` |
| 突破新高 | `query "创60日新高的股票"` |

### 基本面

| 查询 | 命令 |
|------|------|
| 低PE | `pe_low` |
| 低PB | `pb_low` |
| 高ROE | `roe_high` |
| 业绩增长 | `growth` |

### 龙虎榜

| 查询 | 命令 |
|------|------|
| 今日龙虎榜 | `lhb` |
| 净买入 | `lhb_buy` |

## 与网宿科技调研结合

```bash
# 1. 查询网宿科技基本面
python3 wencai_tool.py quote 网宿科技

# 2. 查询同概念股票
python3 wencai_tool.py industry 边缘计算

# 3. 查询资金流向
python3 wencai_tool.py query "网宿科技 资金流向"

# 4. 技术分析
python3 wencai_tool.py query "网宿科技 MACD"
```

## 文件结构

```
pywencai-skill/
├── SKILL.md              # 本文档
├── wencai_tool.py        # 主工具
├── README.md             # 快速开始
├── cookie.txt           # Cookie 文件（需创建）
└── output/              # 输出目录
    └── *_YYYYMMDD_*.csv
    └── *_YYYYMMDD_*.json
```

## 注意事项

1. **Cookie 有效期** - Cookie 会过期，需要定期更新
2. **请求频率** - 问财有频率限制，建议低频使用
3. **数据准确性** - 仅供参考，不构成投资建议
4. **合规使用** - 遵守同花顺使用条款

## 相关链接

- **pywencai**: https://github.com/zsrl/pywencai
- **同花顺**: https://www.iwencai.com
- **Cookie 获取**: https://github.com/zsrl/pywencai#cookie
