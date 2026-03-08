#!/usr/bin/env python3
"""
雪球数据抓取工具 - 轻量级实现

功能：
- 实时行情
- K线数据
- 财务指标
- 资金流向
- 机构评级

使用：
    export XUEQIU_TOKEN="xq_a_token=xxx;u=xxx"
    python3 xueqiu_light.py quote SZ000001
"""

import os
import sys
import json
import requests
from datetime import datetime
from pathlib import Path

# 配置
OUTPUT_DIR = "output"
BASE_URL = "https://xueqiu.com"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://xueqiu.com/",
}


def get_cookies():
    """获取 cookie"""
    cookie_str = os.environ.get("XUEQIU_COOKIE", "")
    if not cookie_str:
        # 尝试从 XUEQIU_TOKEN 构造
        token = os.environ.get("XUEQIU_TOKEN", "")
        if token:
            cookie_str = token.replace(";", ";")
    return cookie_str


def make_request(url, params=None):
    """发送请求"""
    cookies = get_cookies()
    response = requests.get(
        url,
        params=params,
        headers=HEADERS,
        cookies=cookies if cookies else None,
        timeout=30
    )
    return response


def fetch_quote(symbol):
    """获取实时行情"""
    url = f"{BASE_URL}/v5/stock/quote.json"
    params = {"code": symbol}
    
    print(f"📡 获取行情: {symbol}")
    response = make_request(url, params)
    
    if response.status_code == 403:
        return {"error": "需要登录，请设置 XUEQIU_COOKIE"}
    
    return {
        "symbol": symbol,
        "type": "quote",
        "data": response.json(),
        "timestamp": datetime.now().isoformat()
    }


def fetch_quote_detail(symbol):
    """获取行情详情"""
    url = f"{BASE_URL}/v5/stock/quote_detail.json"
    params = {"symbol": symbol}
    
    print(f"📡 获取行情详情: {symbol}")
    response = make_request(url, params)
    
    return {
        "symbol": symbol,
        "type": "quote_detail",
        "data": response.json(),
        "timestamp": datetime.now().isoformat()
    }


def fetch_kline(symbol, period="day", count=284):
    """获取K线数据"""
    url = f"{BASE_URL}/v5/stock/chart/kline.json"
    params = {
        "symbol": symbol,
        "begin": int(datetime.now().timestamp() * 1000),
        "period": period,
        "type": "before",
        "count": -count,
        "indicator": "kline,pe,pb,ps,pcf,market_capital,agt,ggt,balance"
    }
    
    print(f"📡 获取K线: {symbol} {period} x {count}")
    response = make_request(url, params)
    
    return {
        "symbol": symbol,
        "type": "kline",
        "period": period,
        "count": count,
        "data": response.json(),
        "timestamp": datetime.now().isoformat()
    }


def fetch_earningforecast(symbol):
    """获取业绩预告"""
    url = f"{BASE_URL}/v5/stock/earningforecast.json"
    params = {"symbol": symbol}
    
    print(f"📡 获取业绩预告: {symbol}")
    response = make_request(url, params)
    
    return {
        "symbol": symbol,
        "type": "earningforecast",
        "data": response.json(),
        "timestamp": datetime.now().isoformat()
    }


def fetch_report(symbol):
    """获取机构评级"""
    url = f"{BASE_URL}/v5/stock/report.json"
    params = {"symbol": symbol}
    
    print(f"📡 获取机构评级: {symbol}")
    response = make_request(url, params)
    
    return {
        "symbol": symbol,
        "type": "report",
        "data": response.json(),
        "timestamp": datetime.now().isoformat()
    }


def fetch_capital_flow(symbol):
    """获取资金流向"""
    url = f"{BASE_URL}/v5/stock/capital_flow.json"
    params = {"symbol": symbol}
    
    print(f"📡 获取资金流向: {symbol}")
    response = make_request(url, params)
    
    return {
        "symbol": symbol,
        "type": "capital_flow",
        "data": response.json(),
        "timestamp": datetime.now().isoformat()
    }


def fetch_capital_history(symbol):
    """获取资金流向历史"""
    url = f"{BASE_URL}/v5/stock/capital_history.json"
    params = {"symbol": symbol}
    
    print(f"📡 获取资金流向历史: {symbol}")
    response = make_request(url, params)
    
    return {
        "symbol": symbol,
        "type": "capital_history",
        "data": response.json(),
        "timestamp": datetime.now().isoformat()
    }


def fetch_margin(symbol):
    """获取融资融券"""
    url = f"{BASE_URL}/v5/stock/margin.json"
    params = {"symbol": symbol}
    
    print(f"📡 获取融资融券: {symbol}")
    response = make_request(url, params)
    
    return {
        "symbol": symbol,
        "type": "margin",
        "data": response.json(),
        "timestamp": datetime.now().isoformat()
    }


def fetch_top_holders(symbol):
    """获取十大股东"""
    url = f"{BASE_URL}/v5/stock/top_holders.json"
    params = {"symbol": symbol}
    
    print(f"📡 获取十大股东: {symbol}")
    response = make_request(url, params)
    
    return {
        "symbol": symbol,
        "type": "top_holders",
        "data": response.json(),
        "timestamp": datetime.now().isoformat()
    }


def fetch_main_indicator(symbol):
    """获取主要指标"""
    url = f"{BASE_URL}/v5/stock/main_indicator.json"
    params = {"symbol": symbol}
    
    print(f"📡 获取主要指标: {symbol}")
    response = make_request(url, params)
    
    return {
        "symbol": symbol,
        "type": "main_indicator",
        "data": response.json(),
        "timestamp": datetime.now().isoformat()
    }


def fetch_industry_compare(symbol):
    """获取行业对比"""
    url = f"{BASE_URL}/v5/stock/industry_compare.json"
    params = {"symbol": symbol}
    
    print(f"📡 获取行业对比: {symbol}")
    response = make_request(url, params)
    
    return {
        "symbol": symbol,
        "type": "industry_compare",
        "data": response.json(),
        "timestamp": datetime.now().isoformat()
    }


def suggest_stock(keyword):
    """搜索股票"""
    url = f"{BASE_URL}/v5/stock/suggest.json"
    params = {"q": keyword}
    
    print(f"📡 搜索: {keyword}")
    response = make_request(url, params)
    
    return {
        "keyword": keyword,
        "type": "suggest",
        "data": response.json(),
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
        print("  python xueqiu_light.py quote <股票代码>")
        print("  python xueqiu_light.py detail <股票代码>")
        print("  python xueqiu_light.py kline <股票代码> [周期] [数量]")
        print("  python xueqiu_light.py forecast <股票代码>")
        print("  python xueqiu_light.py report <股票代码>")
        print("  python xueqiu_light.py capital <股票代码>")
        print("  python xueqiu_light.py margin <股票代码>")
        print("  python xueqiu_light.py holders <股票代码>")
        print("  python xueqiu_light.py indicator <股票代码>")
        print("  python xueqiu_light.py compare <股票代码>")
        print("  python xueqiu_light.py search <关键词>")
        print("")
        print("示例:")
        print("  python xueqiu_light.py quote SZ000001")
        print("  python xueqiu_light.py kline SZ000001 day 100")
        print("  python xueqiu_light.py search 茅台")
        print("")
        print("环境变量:")
        print("  XUEQIU_COOKIE - 雪球 cookie (必需)")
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
        count = int(sys.argv[4]) if len(sys.argv) > 4 else 284
        result = fetch_kline(symbol, period, count)
    elif command == "forecast":
        result = fetch_earningforecast(symbol)
    elif command == "report":
        result = fetch_report(symbol)
    elif command == "capital":
        result = fetch_capital_flow(symbol)
    elif command == "capital_history":
        result = fetch_capital_history(symbol)
    elif command == "margin":
        result = fetch_margin(symbol)
    elif command == "holders":
        result = fetch_top_holders(symbol)
    elif command == "indicator":
        result = fetch_main_indicator(symbol)
    elif command == "compare":
        result = fetch_industry_compare(symbol)
    elif command == "search":
        result = suggest_stock(symbol)
    else:
        print(f"未知命令: {command}")
        sys.exit(1)

    if result:
        # 打印结果
        print(json.dumps(result, ensure_ascii=False, indent=2)[:3000])
        if len(json.dumps(result, ensure_ascii=False)) > 3000:
            print("... (内容已截断)")

        # 保存
        filename = save_result(result)
        print(f"\n💾 结果已保存: {filename}")


if __name__ == "__main__":
    main()
