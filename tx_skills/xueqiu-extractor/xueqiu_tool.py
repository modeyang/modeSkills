#!/usr/bin/env python3
"""
雪球数据抓取工具 - pysnowball 完整版

功能：
- 实时行情
- 行情详情
- K线数据
- 业绩指标
- 财务报表
- 资金流向
- 机构评级
- 十大股东

前置要求：
    uv venv && source .venv/bin/activate && uv pip install git+https://github.com/uname-yang/pysnowball.git

使用：
    source .venv/bin/activate
    export XUEQIU_COOKIE="xq_is_login=1;u=xxx;xq_a_token=xxx"
    python3 xueqiu_tool.py quote SZ000001
"""

import os
import sys
import json
import pysnowball as ball
from datetime import datetime
from pathlib import Path

# 配置
OUTPUT_DIR = "output"
os.makedirs(OUTPUT_DIR, exist_ok=True)


def set_token():
    """设置雪球 token"""
    cookie = os.environ.get("XUEQIU_COOKIE", "")
    if cookie:
        ball.set_token(cookie)
        return True
    else:
        print("❌ 请设置 XUEQIU_COOKIE 环境变量")
        print("   export XUEQIU_COOKIE='xq_is_login=1;u=xxx;xq_a_token=xxx'")
        return False


def parse_timestamp(ts):
    """解析时间戳"""
    if ts:
        return datetime.fromtimestamp(ts / 1000).strftime('%Y-%m-%d %H:%M')
    return ""


def cmd_quote(symbol):
    """实时行情"""
    data = ball.quotec(symbol)
    if not data or 'data' not in data:
        print(f"❌ 获取失败: {data}")
        return

    item = data['data'][0]
    result = {
        "symbol": symbol,
        "type": "quote",
        "data": {
            "name": item.get('name'),
            "current": item.get('current'),
            "percent": item.get('percent'),
            "chg": item.get('chg'),
            "open": item.get('open'),
            "high": item.get('high'),
            "low": item.get('low'),
            "volume": item.get('volume'),
            "amount": item.get('amount'),
            "market_capital": item.get('market_capital'),
            "turnover_rate": item.get('turnover_rate'),
            "timestamp": parse_timestamp(item.get('timestamp'))
        }
    }

    print(f"\n📊 {result['data']['name']} ({symbol})")
    print("=" * 40)
    print(f"  当前价: {result['data']['current']}")
    print(f"  涨跌幅: {result['data']['percent']}%")
    print(f"  涨跌: {result['data']['chg']}")
    print(f"  开盘: {result['data']['open']}")
    print(f"  最高: {result['data']['high']}")
    print(f"  最低: {result['data']['low']}")
    print(f"  成交量: {result['data']['volume']}")
    print(f"  成交额: {result['data']['amount']/1e8:.2f} 亿")
    print(f"  市值: {result['data']['market_capital']/1e8:.2f} 亿")
    print(f"  换手率: {result['data']['turnover_rate']}%")
    print(f"  时间: {result['data']['timestamp']}")

    save_result(result)


def cmd_detail(symbol):
    """行情详情"""
    data = ball.quote_detail(symbol)
    if not data or 'quote' not in data.get('data', {}):
        print(f"❌ 获取失败: {data}")
        return

    q = data['data']['quote']
    result = {
        "symbol": symbol,
        "type": "detail",
        "data": {
            "name": q.get('name'),
            "current": q.get('current'),
            "percent": q.get('percent'),
            "pe_ttm": q.get('pe_ttm'),
            "pe_lyr": q.get('pe_lyr'),
            "pb": q.get('pb'),
            "market_capital": q.get('market_capital'),
            "float_market_capital": q.get('float_market_capital'),
            "eps": q.get('eps'),
            "dividend_yield": q.get('dividend_yield'),
            "turnover_rate": q.get('turnover_rate'),
            "volume_ratio": q.get('volume_ratio'),
            "timestamp": parse_timestamp(q.get('timestamp'))
        }
    }

    print(f"\n📊 {result['data']['name']} ({symbol}) 详情")
    print("=" * 40)
    print(f"  当前价: {result['data']['current']}")
    print(f"  涨跌幅: {result['data']['percent']}%")
    print(f"  市盈率(TTM): {result['data']['pe_ttm']}")
    print(f"  市盈率(LYR): {result['data']['pe_lyr']}")
    print(f"  市净率: {result['data']['pb']}")
    print(f"  每股收益: {result['data']['eps']}")
    print(f"  股息率: {result['data']['dividend_yield']}%")
    print(f"  换手率: {result['data']['turnover_rate']}%")
    print(f"  量比: {result['data']['volume_ratio']}")
    print(f"  市值: {result['data']['market_capital']/1e8:.2f} 亿")
    print(f"  流通市值: {result['data']['float_market_capital']/1e8:.2f} 亿")

    save_result(result)


def cmd_kline(symbol, period="day", count=30):
    """K线数据"""
    data = ball.kline(symbol, period, count)

    if not data or 'data' not in data:
        print(f"❌ 获取失败: {data}")
        return

    chart_data = data['data']
    columns = chart_data.get('column', [])
    items = chart_data.get('item', [])

    result = {
        "symbol": symbol,
        "type": "kline",
        "period": period,
        "columns": columns,
        "data": items[:count],
        "timestamp": datetime.now().isoformat()
    }

    print(f"\n📊 {symbol} K线 ({period})")
    print("=" * 60)

    # 使用列名映射
    col_map = {col: i for i, col in enumerate(columns)}

    for i, row in enumerate(items[:count]):
        ts = datetime.fromtimestamp(row[col_map['timestamp']] / 1000).strftime('%Y-%m-%d')
        open_p = row[col_map['open']]
        close = row[col_map['close']]
        high = row[col_map['high']]
        low = row[col_map['low']]
        volume = row[col_map['volume']]
        pct = row[col_map['percent']]
        print(f"  {ts}: 开盘={open_p}, 收盘={close}, 涨跌={pct:+.2f}%, 量={volume}")

    save_result(result)


def cmd_indicator(symbol, is_annals=1, count=5):
    """业绩指标"""
    data = ball.indicator(symbol, is_annals=is_annals, count=count)

    if not data or 'data' not in data:
        print(f"❌ 获取失败: {data}")
        return

    info = data['data']
    result = {
        "symbol": symbol,
        "type": "indicator",
        "quote_name": info.get('quote_name'),
        "data": info.get('list', []),
        "timestamp": datetime.now().isoformat()
    }

    print(f"\n📊 {result['quote_name']} ({symbol}) 业绩指标")
    print("=" * 60)

    for item in result['data']:
        report = item.get('report_name', '')
        avg_roe = item.get('avg_roe', [0])[0]
        eps = item.get('basic_eps', [0])[0]
        np_ps = item.get('np_per_share', [0])[0]
        print(f"  {report}: ROE={avg_roe}%, EPS={eps}, 每股净资产={np_ps}")

    save_result(result)


def cmd_income(symbol, is_annals=1, count=5):
    """利润表"""
    data = ball.income(symbol, is_annals=is_annals, count=count)

    if not data or 'data' not in data:
        print(f"❌ 获取失败: {data}")
        return

    info = data['data']
    result = {
        "symbol": symbol,
        "type": "income",
        "quote_name": info.get('quote_name'),
        "data": info.get('list', []),
        "timestamp": datetime.now().isoformat()
    }

    print(f"\n📊 {result['quote_name']} ({symbol}) 利润表")
    print("=" * 60)

    for item in result['data']:
        report = item.get('report_name', '')
        revenue = item.get('total_revenue', [0])[0] / 1e8
        profit = item.get('net_profit', [0])[0] / 1e8
        print(f"  {report}: 营收={revenue:.2f}亿, 净利润={profit:.2f}亿")

    save_result(result)


def cmd_capital(symbol):
    """资金流向"""
    data = ball.capital_flow(symbol)

    if not data or 'data' not in data:
        print(f"❌ 获取失败: {data}")
        return

    items = data['data'].get('items', [])[-10:]
    result = {
        "symbol": symbol,
        "type": "capital_flow",
        "data": items,
        "timestamp": datetime.now().isoformat()
    }

    print(f"\n📊 {symbol} 资金流向 (最近10条)")
    print("=" * 60)

    for item in items:
        ts = datetime.fromtimestamp(item.get('timestamp') / 1000).strftime('%m-%d %H:%M')
        amount = item.get('amount', 0) / 1e4
        print(f"  {ts}: {'流入' if amount > 0 else '流出'}{abs(amount):.0f} 万")

    save_result(result)


def cmd_report(symbol):
    """机构评级"""
    data = ball.report(symbol)

    if not data or 'list' not in data:
        print(f"❌ 获取失败: {data}")
        return

    items = data['list'][:10]
    result = {
        "symbol": symbol,
        "type": "report",
        "data": items,
        "timestamp": datetime.now().isoformat()
    }

    print(f"\n📊 {symbol} 机构评级")
    print("=" * 60)

    for item in items:
        title = item.get('title', '')[:30]
        comp = item.get('rpt_comp', '')
        rating = item.get('rating_desc', '')
        date = datetime.fromtimestamp(item.get('pub_date') / 1000).strftime('%Y-%m-%d') if item.get('pub_date') else ''
        print(f"  [{rating}] {comp}: {title} ({date})")

    save_result(result)


def cmd_top_holders(symbol, circula=1):
    """十大股东"""
    data = ball.top_holders(symbol, circula=circula)

    if not data or 'data' not in data:
        print(f"❌ 获取失败: {data}")
        return

    items = data['data'].get('items', [])[:10]
    result = {
        "symbol": symbol,
        "type": "top_holders",
        "data": items,
        "timestamp": datetime.now().isoformat()
    }

    print(f"\n📊 {symbol} 十大股东")
    print("=" * 60)

    for i, item in enumerate(items, 1):
        name = item.get('holder_name', '')[:20]
        ratio = item.get('held_ratio', 0)
        num = item.get('held_num', 0) / 1e6
        chg = item.get('chg', 0)
        print(f"  {i:2d}. {name}: 持股{ratio}%, {num:.2f}万股, 增减{chg}%")

    save_result(result)


def cmd_watchlist():
    """自选列表"""
    data = ball.watch_list()

    if not data or 'data' not in data:
        print(f"❌ 获取失败: {data}")
        return

    stocks = data['data'].get('stocks', [])
    result = {
        "type": "watchlist",
        "data": stocks,
        "timestamp": datetime.now().isoformat()
    }

    print(f"\n📊 自选股票列表")
    print("=" * 60)

    for cat in stocks:
        name = cat.get('name', '')
        count = cat.get('symbol_count', 0)
        print(f"  {name}: {count}只")

    save_result(result)


def cmd_search(keyword):
    """搜索股票"""
    data = ball.suggest_stock(keyword)

    if not data or 'data' not in data:
        print(f"❌ 获取失败: {data}")
        return

    items = data['data']
    result = {
        "keyword": keyword,
        "type": "search",
        "data": items,
        "timestamp": datetime.now().isoformat()
    }

    print(f"\n📊 搜索: {keyword}")
    print("=" * 60)

    for item in items[:10]:
        code = item.get('code', '')
        name = item.get('query', '')
        print(f"  {code}: {name}")

    save_result(result)


def save_result(result):
    """保存结果"""
    symbol = result.get('symbol', 'unknown')
    data_type = result.get('type', 'unknown')
    filename = f"{OUTPUT_DIR}/{symbol}_{data_type}.json"

    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"\n💾 结果已保存: {filename}")


def main():
    if len(sys.argv) < 2:
        print("""
❌ 请指定命令

用法: python3 xueqiu_tool.py <命令> <参数>

行情命令:
  quote <股票代码>       - 实时行情
  detail <股票代码>       - 行情详情
  kline <股票代码> [周期] [数量]  - K线数据
    周期: day(日K), week(周K), month(月K), 60m, 30m, 1m
    数量: 默认30

财务命令:
  indicator <股票代码>   - 业绩指标
  income <股票代码>      - 利润表
  capital <股票代码>     - 资金流向

其他命令:
  report <股票代码>      - 机构评级
  holders <股票代码>      - 十大股东
  watchlist             - 自选列表
  search <关键词>        - 搜索股票

示例:
  python3 xueqiu_tool.py quote SZ000001
  python3 xueqiu_tool.py detail SH600519
  python3 xueqiu_tool.py kline SZ000001 day 30
  python3 xueqiu_tool.py report SH600519
  python3 xueqiu_tool.py search 茅台

环境变量:
  export XUEQIU_COOKIE='xq_is_login=1;u=xxx;xq_a_token=xxx'
""")
        sys.exit(1)

    # 设置 token
    if not set_token():
        sys.exit(1)

    command = sys.argv[1]
    symbol = sys.argv[2] if len(sys.argv) > 2 else ""

    if command == "quote":
        cmd_quote(symbol)
    elif command == "detail":
        cmd_detail(symbol)
    elif command == "kline":
        period = sys.argv[3] if len(sys.argv) > 3 else "day"
        count = int(sys.argv[4]) if len(sys.argv) > 4 else 30
        cmd_kline(symbol, period, count)
    elif command == "indicator":
        cmd_indicator(symbol)
    elif command == "income":
        cmd_income(symbol)
    elif command == "capital":
        cmd_capital(symbol)
    elif command == "report":
        cmd_report(symbol)
    elif command == "holders":
        cmd_top_holders(symbol)
    elif command == "watchlist":
        cmd_watchlist()
    elif command == "search":
        cmd_search(symbol)
    else:
        print(f"❌ 未知命令: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
