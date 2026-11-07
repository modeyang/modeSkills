# coding:utf-8
"""
龙虎榜数据分析脚本

功能:
- 获取指定日期的龙虎榜数据
- 分析龙虎榜股票的特征
- 统计上榜原因、营业部席位等信息
"""

import adata
import pandas as pd
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, List
import sys

# 添加父目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    from data_tools import AdataTools, Config, Presets
    TOOLS_AVAILABLE = True
except ImportError:
    TOOLS_AVAILABLE = False


def get_latest_trading_date() -> str:
    """
    获取最近的交易日日期

    如果是周末或节假日，会往前推到最近的交易日
    """
    today = datetime.now()
    date_str = today.strftime('%Y-%m-%d')

    # 先尝试获取今天的交易日历
    try:
        calendar = adata.stock.info.trade_calendar(year=today.year)
        today_cal = calendar[calendar['trade_date'] == date_str]

        if not today_cal.empty and today_cal.iloc[0]['trade_status'] == 1:
            return date_str

        # 今天不是交易日，往前找最近的交易日
        recent_trades = calendar[calendar['trade_status'] == 1].tail(10)
        return recent_trades.iloc[-1]['trade_date']
    except:
        # 如果获取失败，直接返回今天日期
        return date_str


def get_long_hu_bang_list(report_date: str) -> pd.DataFrame:
    """
    获取指定日期的龙虎榜列表

    Args:
        report_date: 报告日期，格式 YYYY-MM-DD

    Returns:
        龙虎榜数据DataFrame
    """
    print(f"📊 获取 {report_date} 龙虎榜数据...")

    try:
        df = adata.sentiment.hot.list_a_list_daily(report_date=report_date)

        if df.empty:
            print(f"⚠️  {report_date} 无龙虎榜数据")
            return pd.DataFrame()

        print(f"✅ 共 {len(df)} 只股票上榜")
        return df

    except Exception as e:
        print(f"❌ 获取失败: {e}")
        return pd.DataFrame()


def analyze_by_reason(df: pd.DataFrame) -> Dict:
    """按上榜原因分析"""
    if df.empty or 'reason' not in df.columns:
        return {}

    reason_stats = df['reason'].value_counts()

    print(f"\n📈 上榜原因统计:")
    print("-" * 50)

    for reason, count in reason_stats.items():
        percentage = count / len(df) * 100
        bar = "█" * int(percentage / 2)
        print(f"{reason:<20} {count:>3}只 ({percentage:>5.1f}%) {bar}")

    return reason_stats.to_dict()


def analyze_by_market(df: pd.DataFrame) -> Dict:
    """按市场分析"""
    if df.empty or 'stock_code' not in df.columns:
        return {}

    # 判断市场
    def get_market(code):
        if code.startswith('6'):
            return '沪市'
        elif code.startswith(('0', '3')):
            return '深市'
        elif code.startswith('8'):
            return '北交所'
        else:
            return '其他'

    df['market'] = df['stock_code'].apply(get_market)
    market_stats = df['market'].value_counts()

    print(f"\n🏢 市场分布:")
    print("-" * 50)

    for market, count in market_stats.items():
        percentage = count / len(df) * 100
        print(f"{market:<10} {count:>3}只 ({percentage:>5.1f}%)")

    return market_stats.to_dict()


def analyze_price_change(df: pd.DataFrame) -> Dict:
    """分析涨跌分布"""
    if df.empty or 'change_cpt' not in df.columns:
        return {}

    # 涨跌分类
    def classify_change(pct):
        if pd.isna(pct):
            return '未知'
        elif pct > 0:
            if pct >= 10:
                return '涨停(≥10%)'
            elif pct >= 7:
                return '大涨(7-10%)'
            elif pct >= 3:
                return '上涨(3-7%)'
            else:
                return '微涨(0-3%)'
        elif pct < 0:
            if pct <= -10:
                return '跌停(≤-10%)'
            elif pct <= -7:
                return '大跌(-7~-10%)'
            elif pct <= -3:
                return '下跌(-3~-7%)'
            else:
                return '微跌(0~-3%)'
        else:
            return '平盘'

    df['change_category'] = df['change_cpt'].apply(classify_change)

    # 按涨跌幅排序
    order = ['涨停(≥10%)', '大涨(7-10%)', '上涨(3-7%)', '微涨(0-3%)',
             '平盘', '微跌(0~-3%)', '下跌(-3~-7%)', '大跌(-7~-10%)', '跌停(≤-10%)', '未知']
    df['change_category'] = pd.Categorical(df['change_category'], categories=order, ordered=True)

    change_stats = df['change_category'].value_counts().sort_index()

    print(f"\n📊 涨跌分布:")
    print("-" * 50)

    for category, count in change_stats.items():
        if count > 0:
            percentage = count / len(df) * 100
            bar = "█" * int(percentage / 3)
            print(f"{category:<15} {count:>3}只 ({percentage:>5.1f}%) {bar}")

    return change_stats.to_dict()


def get_top_stocks(df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """获取成交金额最高的N只股票"""
    if df.empty or 'amount' not in df.columns:
        return pd.DataFrame()

    # 使用总成交金额 amount
    top_df = df.nlargest(n, 'amount')[['stock_code', 'short_name', 'amount', 'change_cpt', 'a_net_amount', 'reason']]

    print(f"\n💰 成交金额 TOP{n}:")
    print("-" * 90)
    print(f"{'股票代码':<10} {'股票名称':<12} {'总成交(万)':>15} {'龙虎榜净买(万)':>15} {'涨跌幅':>10} {'上榜原因'}")
    print("-" * 90)

    for _, row in top_df.iterrows():
        print(f"{row['stock_code']:<10} {row['short_name']:<12} {row['amount']:>15.2f} {row['a_net_amount']:>15.2f} {row['change_cpt']:>10.2f}% {row['reason'][:30]}")

    return top_df


def analyze_buyer_sellers(df: pd.DataFrame, stock_code: str, report_date: str) -> Dict:
    """分析单只股票的买卖席位"""
    print(f"\n🔍 分析 {stock_code} 席位详情...")

    try:
        detail = adata.sentiment.hot.get_a_list_info(
            stock_code=stock_code,
            report_date=report_date
        )

        if detail.empty:
            print(f"⚠️  未获取到 {stock_code} 的席位详情")
            return {}

        # 分析买卖席位
        if 'buy_amount' in detail.columns:
            # 买入席位
            top_buyers = detail.nlargest(5, 'buy_amount')[['branch_name', 'buy_amount']] if 'branch_name' in detail.columns else pd.DataFrame()

            print(f"\n📈 买入席位 TOP5:")
            if not top_buyers.empty:
                for _, row in top_buyers.iterrows():
                    print(f"  {row['branch_name']:<30} {row['buy_amount']:>15.2f}万")

        if 'sell_amount' in detail.columns:
            # 卖出席位
            top_sellers = detail.nlargest(5, 'sell_amount')[['branch_name', 'sell_amount']] if 'branch_name' in detail.columns else pd.DataFrame()

            print(f"\n📉 卖出席位 TOP5:")
            if not top_sellers.empty:
                for _, row in top_sellers.iterrows():
                    print(f"  {row['branch_name']:<30} {row['sell_amount']:>15.2f}万")

        return detail.to_dict('records')

    except Exception as e:
        print(f"❌ 获取席位详情失败: {e}")
        return {}


def save_results(df: pd.DataFrame, report_date: str, output_dir: str = "./output"):
    """保存分析结果"""
    if df.empty:
        return

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    filename = f"long_hu_bang_{report_date}.csv"
    filepath = output_path / filename

    df.to_csv(filepath, index=False, encoding='utf-8-sig')
    print(f"\n💾 数据已保存到: {filepath}")


def analyze_long_hu_bang(report_date: Optional[str] = None, save: bool = True):
    """
    主分析函数

    Args:
        report_date: 报告日期，格式 YYYY-MM-DD。None 则使用最新交易日
        save: 是否保存结果
    """
    print("=" * 60)
    print("📊 龙虎榜数据分析".center(50))
    print("=" * 60)

    # 获取日期
    if report_date is None:
        report_date = get_latest_trading_date()

    print(f"📅 日期: {report_date}\n")

    # 获取龙虎榜数据
    df = get_long_hu_bang_list(report_date)

    if df.empty:
        print("⚠️  无数据，分析结束")
        return

    # 显示列名
    print(f"\n📋 数据字段: {', '.join(df.columns.tolist())}")

    # 基本信息
    print(f"\n📊 基本统计:")
    print(f"  上榜股票数: {len(df)}")
    if 'amount' in df.columns:
        total_amount = df['amount'].sum()
        print(f"  总成交金额: {total_amount/10000:.2f} 亿元")
    if 'a_net_amount' in df.columns:
        total_net = df['a_net_amount'].sum()
        print(f"  龙虎榜净买入: {total_net/10000:.2f} 亿元")
    if 'change_cpt' in df.columns:
        avg_change = df['change_cpt'].mean()
        print(f"  平均涨跌幅: {avg_change:.2f}%")

    # 各种分析
    analyze_by_reason(df)
    analyze_by_market(df)
    analyze_price_change(df)

    # TOP 股票
    get_top_stocks(df, n=10)

    # 选择性分析席位
    if not df.empty and 'stock_code' in df.columns:
        # 分析成交金额最大的股票的席位
        if 'amount' in df.columns:
            top_stock = df.nlargest(1, 'amount').iloc[0]
            analyze_buyer_sellers(df, top_stock['stock_code'], report_date)

    # 保存结果
    if save:
        save_results(df, report_date)

    print("\n" + "=" * 60)
    print("✅ 分析完成!".center(50))
    print("=" * 60)


def analyze_trending_stocks(days: int = 5):
    """
    分析近期频繁上榜的股票

    Args:
        days: 分析天数
    """
    print(f"\n🔥 分析近 {days} 天频繁上榜的股票...")

    stock_counts = {}
    stock_names = {}
    today = datetime.now()

    for i in range(days):
        date = today - pd.Timedelta(days=i)
        date_str = date.strftime('%Y-%m-%d')

        try:
            df = adata.sentiment.hot.list_a_list_daily(report_date=date_str)

            if not df.empty and 'stock_code' in df.columns:
                for _, row in df.iterrows():
                    code = row['stock_code']
                    name = row.get('short_name', '')
                    stock_counts[code] = stock_counts.get(code, 0) + 1
                    stock_names[code] = name

        except:
            continue

    if stock_counts:
        # 排序
        sorted_stocks = sorted(stock_counts.items(), key=lambda x: x[1], reverse=True)

        print(f"\n📈 近 {days} 天频繁上榜 TOP10:")
        print("-" * 45)
        print(f"{'股票代码':<10} {'股票名称':<12} {'上榜次数':>10}")
        print("-" * 45)

        for code, count in sorted_stocks[:10]:
            name = stock_names.get(code, '')
            print(f"{code:<10} {name:<12} {count:>10}次")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="龙虎榜数据分析工具")
    parser.add_argument('-d', '--date', help='指定日期 (YYYY-MM-DD)，默认为最新交易日')
    parser.add_argument('--no-save', action='store_true', help='不保存结果文件')
    parser.add_argument('-t', '--trending', type=int, metavar='DAYS', help='分析近N天频繁上榜的股票')

    args = parser.parse_args()

    if args.trending:
        analyze_trending_stocks(args.trending)
    else:
        analyze_long_hu_bang(
            report_date=args.date,
            save=not args.no_save
        )
