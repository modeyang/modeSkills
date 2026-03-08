#!/usr/bin/env python3
"""
同花顺问财数据查询工具

功能：
- 自然语言查询股票数据
- 支持多种查询类型（股票、指数、基金等）
- 获取股票基本面、资金面、技术面数据
- 问句示例：
  - "网宿科技"
  - "昨日涨停"
  - "最近5日资金流入"
  - "市盈率小于20的股票"

前置要求：
    cd skills/pywencai-skill
    source .venv/bin/activate
    pip install -e .

使用：
    python3 wencai_tool.py query "网宿科技"
    python3 wencai_tool.py query "昨日涨幅大于5%"
    python3 wencai_tool.py query "最近5日资金流入"
"""

import os
import sys
import json
import pandas as pd
import pywencai
from datetime import datetime
from pathlib import Path

# 配置
OUTPUT_DIR = "output"
COOKIE_FILE = "cookie.txt"
os.makedirs(OUTPUT_DIR, exist_ok=True)


def get_cookie():
    """获取 cookie"""
    # 方式1: 环境变量
    cookie = os.environ.get("WENCAI_COOKIE", "")
    if cookie:
        return cookie
    
    # 方式2: cookie 文件
    if os.path.exists(COOKIE_FILE):
        with open(COOKIE_FILE, 'r') as f:
            return f.read().strip()
    
    return None


def save_cookie(cookie):
    """保存 cookie"""
    with open(COOKIE_FILE, 'w') as f:
        f.write(cookie)
    print(f"💾 Cookie 已保存到 {COOKIE_FILE}")


def query_stock(query, **kwargs):
    """查询股票"""
    cookie = get_cookie()
    if not cookie:
        print("❌ 需要 Cookie")
        print("请设置 WENCAI_COOKIE 环境变量或创建 cookie.txt 文件")
        print("\n获取方法:")
        print("1. 浏览器登录同花顺 (https://www.iwencai.com)")
        print("2. 打开开发者工具 (F12) → Network")
        print("3. 刷新页面，查找请求")
        print("4. 复制 Request Headers 中的 Cookie")
        return None
    
    print(f"📡 查询: {query}")
    
    try:
        df = pywencai.get(
            query=query,
            cookie=cookie,
            loop=False,
            **kwargs
        )
        return df
    except Exception as e:
        print(f"❌ 查询失败: {e}")
        return None


def _dict_to_serializable(d):
    """递归将 dict 中的 DataFrame 转为可序列化的格式"""
    if d is None:
        return None
    if isinstance(d, dict):
        return {k: _dict_to_serializable(v) for k, v in d.items()}
    elif hasattr(d, 'to_dict'):
        return d.to_dict('records') if hasattr(d, 'empty') and not d.empty else str(d)
    elif isinstance(d, list):
        return [_dict_to_serializable(x) for x in d]
    elif isinstance(d, str):
        return d
    else:
        return str(d)


def save_result(df, name):
    """保存结果"""
    if df is None:
        print("❌ 无数据")
        return
    
    # DataFrame
    if hasattr(df, 'empty') and not df.empty:
        # 保存为 CSV
        csv_file = f"{OUTPUT_DIR}/{name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        df.to_csv(csv_file, index=False, encoding='utf-8-sig')
        print(f"💾 CSV 已保存: {csv_file}")
        return csv_file
    
    # Dict (pywencai 返回格式)
    elif isinstance(df, dict):
        json_file = f"{OUTPUT_DIR}/{name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        result = {
            "query": name,
            "timestamp": datetime.now().isoformat(),
            "keys": list(df.keys()),
            "data": {}
        }
        for k, v in df.items():
            if hasattr(v, 'to_dict'):
                # DataFrame 转为 dict
                result["data"][k] = v.to_dict('records') if hasattr(v, 'empty') and not v.empty else str(v)
            elif isinstance(v, dict):
                # 嵌套 dict，递归处理
                result["data"][k] = _dict_to_serializable(v)
            elif isinstance(v, list):
                result["data"][k] = [str(x) for x in v]
            elif isinstance(v, str):
                result["data"][k] = v
            else:
                result["data"][k] = str(v)
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"💾 JSON 已保存: {json_file}")
        print(f"📊 包含 {len(df)} 个数据项")
        return json_file
    
    print("❌ 未知数据格式")
    return None


def print_df(df, title=""):
    """打印 DataFrame 或 Dict"""
    if title:
        print(f"\n{'='*60}")
        print(f"📊 {title}")
        print(f"{'='*60}")
    
    # None
    if df is None:
        print("❌ 无数据")
        return
    
    # DataFrame
    if hasattr(df, 'empty') and not df.empty:
        pd.set_option('display.max_columns', None)
        pd.set_option('display.width', None)
        pd.set_option('display.max_colwidth', 50)
        print(df.head(20).to_string())
        print(f"\n共 {len(df)} 条数据")
        return
    
    # Dict (pywencai 返回格式)
    if isinstance(df, dict):
        print(f"📦 返回 {len(df)} 个数据项:\n")
        for key in list(df.keys())[:10]:  # 只显示前10个
            value = df[key]
            if hasattr(value, 'shape'):
                print(f"  📈 {key}: DataFrame {value.shape}")
            elif isinstance(value, dict):
                print(f"  📦 {key}: dict ({len(value)}项)")
            elif isinstance(value, list):
                print(f"  📋 {key}: list ({len(value)}项)")
            elif isinstance(value, str):
                preview = value[:50] + "..." if len(value) > 50 else value
                print(f"  📝 {key}: {preview}")
            else:
                print(f"  • {key}: {type(value).__name__}")
        if len(df) > 10:
            print(f"  ... 还有 {len(df)-10} 项")
        return
    
    print("❌ 未知数据格式")


# 预设查询模板
QUERIES = {
    # 基础查询
    "quote": "网宿科技",
    "quote_detail": "网宿科技的基本面数据",
    
    # 资金流向
    "capital_inflow": "最近5日主力资金流入",
    "capital_flow": "今日资金流向",
    "hu_sheng": "沪深资金流入排行",
    
    # 技术分析
    "limit_up": "昨日涨停的股票",
    "limit_down": "昨日跌停的股票",
    "high_volume": "今日成交量突增的股票",
    "ma20": "股价站上20日均线的股票",
    "macd_goldencross": "MACD金叉的股票",
    "rsi_oversold": "RSI超卖的股票",
    
    # 基本面筛选
    "pe_low": "市盈率小于20的股票",
    "pe_high": "市盈率大于100的股票",
    "pb_low": "市净率小于2的股票",
    "roe_high": "ROE大于15%的股票",
    "growth": "净利润同比增长的股票",
    
    # 行业板块
    "industry": "CDN概念股票",
    "concept": "边缘计算概念股票",
    
    # 龙虎榜
    "lhb": "今日龙虎榜股票",
    "lhb_buy": "龙虎榜净买入的股票",
    
    # 复牌
    "fuspan": "今日复牌股票",
    
    # 科创板
    "kcb": "科创板股票",
    
    # 北向资金
    "northbound": "北向资金流入股票",
}


def main():
    if len(sys.argv) < 2:
        print("""
❌ 请指定查询

用法: python3 wencai_tool.py <命令> [参数]

预设查询:
  python3 wencai_tool.py quote <股票名>        # 基本行情
  python3 wencai_tool.py capital              # 资金流向
  python3 wencai_tool.py limit_up            # 涨停股票
  python3 wencai_tool.py pe_low              # 低PE股票
  python3 wencai_tool.py growth              # 增长股票
  python3 wencai_tool.py industry <概念>      # 概念板块
  python3 wencai_tool.py lhb                # 龙虎榜

自定义查询:
  python3 wencai_tool.py query "网宿科技的资金流向"
  python3 wencai_tool.py query "昨日涨幅大于5%的股票"

环境变量:
  export WENCAI_COOKIE="xxx"  # 设置 Cookie

Cookie 文件:
  创建 cookie.txt 文件，包含同花顺 Cookie
""")
        print("\n预设查询列表:")
        for name, query in QUERIES.items():
            print(f"  {name:20s} # {query}")
        sys.exit(1)
    
    command = sys.argv[1]
    
    # 获取 Cookie
    cookie = get_cookie()
    if not cookie and command != "cookie":
        print("⚠️ 未找到 Cookie，请先设置:")
        print("  1. export WENCAI_COOKIE='...'")
        print("  2. 或创建 cookie.txt 文件")
        print("\n获取方法: https://github.com/zsrl/pywencai")
        print()
    
    if command == "cookie":
        # 设置 Cookie
        if len(sys.argv) > 2:
            cookie_input = sys.argv[2]
            save_cookie(cookie_input)
        else:
            print("用法: python3 wencai_tool.py cookie <cookie>")
        sys.exit(0)
    
    elif command == "query":
        # 自定义查询
        if len(sys.argv) < 3:
            print("❌ 请输入查询语句")
            sys.exit(1)
        query = sys.argv[2]
        df = query_stock(query)
        print_df(df, query)
        save_result(df, "query")
    
    elif command == "quote":
        # 股票行情
        if len(sys.argv) > 2:
            stock = sys.argv[2]
        else:
            print("用法: python3 wencai_tool.py quote <股票名或代码>")
            sys.exit(1)
        df = query_stock(f"{stock} 的基本面的数据")
        print_df(df, stock)
        save_result(df, f"quote_{stock}")
    
    elif command == "capital":
        # 资金流向
        df = query_stock("今日资金流向排行")
        print_df(df, "资金流向")
        save_result(df, "capital_flow")
    
    elif command == "limit_up":
        # 涨停
        df = query_stock("昨日涨停的股票")
        print_df(df, "涨停股票")
        save_result(df, "limit_up")
    
    elif command == "limit_down":
        # 跌停
        df = query_stock("昨日跌停的股票")
        print_df(df, "跌停股票")
        save_result(df, "limit_down")
    
    elif command == "pe_low":
        # 低PE
        df = query_stock("市盈率小于20的股票")
        print_df(df, "低PE股票")
        save_result(df, "pe_low")
    
    elif command == "growth":
        # 增长
        df = query_stock("净利润同比增长的股票")
        print_df(df, "增长股票")
        save_result(df, "growth")
    
    elif command == "industry":
        # 概念板块
        if len(sys.argv) > 2:
            concept = sys.argv[2]
        else:
            print("用法: python3 wencai_tool.py industry <概念名>")
            sys.exit(1)
        df = query_stock(f"{concept}概念股票")
        print_df(df, f"{concept}概念")
        save_result(df, f"concept_{concept}")
    
    elif command == "lhb":
        # 龙虎榜
        df = query_stock("今日龙虎榜股票")
        print_df(df, "龙虎榜")
        save_result(df, "lhb")
    
    elif command == "list":
        # 列出所有预设查询
        print("\n预设查询列表:")
        for name, query in QUERIES.items():
            print(f"  {name:20s} # {query}")
    
    else:
        # 尝试作为预设查询
        if command in QUERIES:
            query = QUERIES[command]
            df = query_stock(query)
            print_df(df, command)
            save_result(df, command)
        else:
            print(f"❌ 未知命令: {command}")
            print("使用 'list' 查看预设查询列表")


if __name__ == "__main__":
    main()
