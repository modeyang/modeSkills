#!/usr/bin/env python3
"""
雪球数据抓取工具 - 使用 pysnowball 库

功能：
- 实时行情
- K线数据
- 财务指标
- 资金流向
- 机构评级
- 组合持仓

前置要求：
    pip install pysnowball

使用：
    export XUEQIU_TOKEN="xq_a_token=xxx;u=xxx"
    python3 xueqiu_data.py status SZ000001
    python3 xueqiu_data.py kline SZ000001
    python3 xueqiu_data.py financial SZ000001
"""

import os
import sys
import json
import pysnowball as ball
from datetime import datetime
from pathlib import Path

# 配置
OUTPUT_DIR = "output"

# 从环境变量获取 token
def get_token():
    """从环境变量获取雪球 token"""
    token = os.environ.get("XUEQIU_TOKEN", "")
    if not token:
        # 尝试从 XUEQIU_COOKIE 提取
        cookie = os.environ.get("XUEQIU_COOKIE", "")
        if cookie:
            # 提取 xq_a_token 和 u
            import re
            a_token = re.search(r'xq_a_token=([^;]+)', cookie)
            u = re.search(r'u=([^;]+)', cookie)
            if a_token and u:
                token = f"xq_a_token={a_token.group(1)};u={u.group(1)}"
    return token


def set_ball_token():
    """设置雪球 token"""
    token = get_token()
    if token:
        ball.set_token(token)
        print(f"✅ Token 已设置")
        return True
    else:
        print("❌ 未找到 token，请设置 XUEQIU_TOKEN 或 XUEQIU_COOKIE")
        return False


def fetch_quote(symbol):
    """获取实时行情"""
    print(f"📡 获取行情: {symbol}")
    data = ball.quotec(symbol)
    return {
        "symbol": symbol,
        "type": "quote",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_quote_detail(symbol):
    """获取行情详情"""
    print(f"📡 获取行情详情: {symbol}")
    data = ball.quote_detail(symbol)
    return {
        "symbol": symbol,
        "type": "quote_detail",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_kline(symbol, period="day", count=100):
    """获取K线数据"""
    print(f"📡 获取K线: {symbol} {period} x {count}")
    data = ball.kline(symbol, period, count)
    return {
        "symbol": symbol,
        "type": "kline",
        "period": period,
        "count": count,
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_indicator(symbol, is_annals=1, count=5):
    """获取业绩指标"""
    print(f"📡 获取业绩指标: {symbol}")
    data = ball.indicator(symbol, is_annals=is_annals, count=count)
    return {
        "symbol": symbol,
        "type": "indicator",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_income(symbol, is_annals=1, count=5):
    """获取利润表"""
    print(f"📡 获取利润表: {symbol}")
    data = ball.income(symbol, is_annals=is_annals, count=count)
    return {
        "symbol": symbol,
        "type": "income",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_balance(symbol, is_annals=1, count=5):
    """获取资产负债表"""
    print(f"📡 获取资产负债表: {symbol}")
    data = ball.balance(symbol, is_annals=is_annals, count=count)
    return {
        "symbol": symbol,
        "type": "balance",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_cash_flow(symbol, is_annals=1, count=5):
    """获取现金流量表"""
    print(f"📡 获取现金流量表: {symbol}")
    data = ball.cash_flow(symbol, is_annals=is_annals, count=count)
    return {
        "symbol": symbol,
        "type": "cash_flow",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_report(symbol):
    """获取机构评级"""
    print(f"📡 获取机构评级: {symbol}")
    data = ball.report(symbol)
    return {
        "symbol": symbol,
        "type": "report",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_capital_flow(symbol):
    """获取资金流向"""
    print(f"📡 获取资金流向: {symbol}")
    data = ball.capital_flow(symbol)
    return {
        "symbol": symbol,
        "type": "capital_flow",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_capital_history(symbol):
    """获取资金流向历史"""
    print(f"📡 获取资金流向历史: {symbol}")
    data = ball.capital_history(symbol)
    return {
        "symbol": symbol,
        "type": "capital_history",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_capital_assort(symbol):
    """获取资金成交分布"""
    print(f"📡 获取资金成交分布: {symbol}")
    data = ball.capital_assort(symbol)
    return {
        "symbol": symbol,
        "type": "capital_assort",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_top_holders(symbol):
    """获取十大股东"""
    print(f"📡 获取十大股东: {symbol}")
    data = ball.top_holders(symbol)
    return {
        "symbol": symbol,
        "type": "top_holders",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_holders(symbol):
    """获取股东人数"""
    print(f"📡 获取股东人数: {symbol}")
    data = ball.holders(symbol)
    return {
        "symbol": symbol,
        "type": "holders",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_watch_list():
    """获取自选列表"""
    print(f"📡 获取自选列表")
    data = ball.watch_list()
    return {
        "type": "watch_list",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def fetch_nav_daily(symbol):
    """获取组合净值"""
    print(f"📡 获取组合净值: {symbol}")
    data = ball.nav_daily(symbol)
    return {
        "symbol": symbol,
        "type": "nav_daily",
        "data": data,
        "timestamp": datetime.now().isoformat()
    }


def save_result(result, output_dir=OUTPUT_DIR):
    """保存结果"""
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    symbol = result.get("symbol", "unknown")
    data_type = result.get("type", "unknown")
    filename = f"{output_dir}/{symbol}_{data_type}.json"

    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    return filename


def main():
    if len(sys.argv) < 2:
        print("用法:")
        print("  python xueqiu_data.py quote <股票代码>")
        print("  python xueqiu_data.py detail <股票代码>")
        print("  python xueqiu_data.py kline <股票代码> [周期] [数量]")
        print("  python xueqiu_data.py indicator <股票代码>")
        print("  python xueqiu_data.py income <股票代码>")
        print("  python xueqiu_data.py balance <股票代码>")
        print("  python xueqiu_data.py cashflow <股票代码>")
        print("  python xueqiu_data.py report <股票代码>")
        print("  python xueqiu_data.py capital <股票代码>")
        print("  python xueqiu_data.py holders <股票代码>")
        print("  python xueqiu_data.py watchlist")
        print("")
        print("示例:")
        print("  python xueqiu_data.py quote SZ000001")
        print("  python xueqiu_data.py kline SZ000001 day 100")
        print("  python xueqiu_data.py indicator SZ000001")
        print("")
        print("环境变量:")
        print("  XUEQIU_TOKEN - 雪球 token (xq_a_token=xxx;u=xxx)")
        print("  XUEQIU_COOKIE - 完整 cookie (自动提取)")
        sys.exit(1)

    # 设置 token
    if not set_ball_token():
        sys.exit(1)

    command = sys.argv[1]
    symbol = sys.argv[2] if len(sys.argv) > 2 else ""

    result = None

    if command == "quote":
        result = fetch_quote(symbol)
    elif command == "detail":
        result = fetch_quote_detail(symbol)
    elif command == "kline":
        period = sys.argv[3] if len(sys.argv) > 3 else "day"
        count = int(sys.argv[4]) if len(sys.argv) > 4 else 100
        result = fetch_kline(symbol, period, count)
    elif command == "indicator":
        result = fetch_indicator(symbol)
    elif command == "income":
        result = fetch_income(symbol)
    elif command == "balance":
        result = fetch_balance(symbol)
    elif command == "cashflow":
        result = fetch_cash_flow(symbol)
    elif command == "report":
        result = fetch_report(symbol)
    elif command == "capital":
        result = fetch_capital_flow(symbol)
    elif command == "capital_history":
        result = fetch_capital_history(symbol)
    elif command == "capital_assort":
        result = fetch_capital_assort(symbol)
    elif command == "top_holders":
        result = fetch_top_holders(symbol)
    elif command == "holders":
        result = fetch_holders(symbol)
    elif command == "watchlist":
        result = fetch_watch_list()
    else:
        print(f"未知命令: {command}")
        sys.exit(1)

    if result:
        # 打印结果（截断）
        print(json.dumps(result, ensure_ascii=False, indent=2)[:3000])
        if len(json.dumps(result, ensure_ascii=False)) > 3000:
            print("... (内容已截断)")

        # 保存
        filename = save_result(result)
        print(f"\n💾 结果已保存: {filename}")


if __name__ == "__main__":
    main()
