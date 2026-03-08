#!/usr/bin/env python3
"""
A 股分时盘面分析 - 基于30分钟维度的全景回顾
从开盘到收盘的时间线分析
"""

import adata
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Tuple
import sys


class IntradayTimelineAnalyzer:
    """分时盘面分析器"""

    def __init__(self):
        self.today = datetime.now().strftime('%Y-%m-%d')

        # A股交易时段
        self.trading_periods = [
            ('09:30', '10:00', '开盘阶段'),
            ('10:00', '10:30', '上午前段'),
            ('10:30', '11:00', '上午中段'),
            ('11:00', '11:30', '上午尾段'),
            ('13:00', '13:30', '下午开盘'),
            ('13:30', '14:00', '下午前段'),
            ('14:00', '14:30', '下午中段'),
            ('14:30', '15:00', '收盘阶段'),
        ]

        # 主要指数
        self.major_indices = {
            '000001': '上证指数',
            '399001': '深证成指',
            '399006': '创业板指',
            '000016': '上证50',
            '399300': '沪深300',
        }

    def get_intraday_data(self, stock_code: str) -> pd.DataFrame:
        """获取分时数据"""
        try:
            df = adata.stock.market.get_market_min(stock_code=stock_code)
            if df is not None and not df.empty:
                df['trade_time'] = pd.to_datetime(df['trade_time'])
                df['time'] = df['trade_time'].dt.strftime('%H:%M')
                df = df[df['time'] >= '09:30'].copy()
                # 过滤掉午休时间 11:30-13:00
                df = df[(df['time'] < '11:31') | (df['time'] >= '13:00')].copy()
                return df
        except Exception as e:
            print(f"获取 {stock_code} 分时数据失败: {e}")
        return pd.DataFrame()

    def analyze_period(self, df: pd.DataFrame, start_time: str, end_time: str) -> Dict:
        """分析特定时间段的数据"""
        if df.empty:
            return {}

        period_df = df[(df['time'] >= start_time) & (df['time'] < end_time)]
        if period_df.empty:
            return {}

        start_price = period_df.iloc[0]['price']
        end_price = period_df.iloc[-1]['price']
        high_price = period_df['price'].max()
        low_price = period_df['price'].min()
        total_volume = period_df['volume'].sum()
        total_amount = period_df['amount'].sum()

        return {
            'start_price': start_price,
            'end_price': end_price,
            'change': end_price - start_price,
            'change_pct': (end_price - start_price) / start_price * 100 if start_price > 0 else 0,
            'high': high_price,
            'low': low_price,
            'amplitude': (high_price - low_price) / start_price * 100 if start_price > 0 else 0,
            'volume': total_volume,
            'amount': total_amount,
        }

    def index_timeline_analysis(self) -> pd.DataFrame:
        """指数分时时间线分析"""
        print("\n" + "="*80)
        print(" " * 25 + "📊 主要指数分时时间线分析")
        print("="*80)

        results = []

        for code, name in self.major_indices.items():
            df = self.get_intraday_data(code)
            if df.empty:
                continue

            print(f"\n【{name}】")
            print("-" * 80)
            print(f"{'时段':<12} {'开盘价':<10} {'收盘价':<10} {'涨跌':<10} {'涨跌幅':<10} {'振幅':<10} {'成交额(万)':<15}")
            print("-" * 80)

            for start, end, period_name in self.trading_periods:
                period_data = self.analyze_period(df, start, end)
                if period_data:
                    print(f"{period_name:<12} {period_data['start_price']:>8.2f} {period_data['end_price']:>8.2f} "
                          f"{period_data['change']:>8.2f} {period_data['change_pct']:>8.2f}% "
                          f"{period_data['amplitude']:>8.2f}% {period_data['amount']/10000:>13.2f}")

                    results.append({
                        '指数': name,
                        '时段': period_name,
                        '开盘价': period_data['start_price'],
                        '收盘价': period_data['end_price'],
                        '涨跌': period_data['change'],
                        '涨跌幅(%)': period_data['change_pct'],
                        '振幅(%)': period_data['amplitude'],
                        '成交额(万)': period_data['amount'] / 10000,
                    })

        return pd.DataFrame(results)

    def get_period_ranking(self, results_df: pd.DataFrame, period_name: str) -> pd.DataFrame:
        """获取指定时段的指数排名"""
        if results_df.empty:
            return pd.DataFrame()

        period_df = results_df[results_df['时段'] == period_name].copy()
        if period_df.empty:
            return pd.DataFrame()

        period_df = period_df.sort_values('涨跌幅(%)', ascending=False)
        return period_df[['指数', '涨跌幅(%)', '振幅(%)', '成交额(万)']]

    def analyze_trading_pattern(self, results_df: pd.DataFrame) -> Dict:
        """分析交易模式"""
        print("\n" + "="*80)
        print(" " * 30 + "🔍 交易模式分析")
        print("="*80)

        if results_df.empty:
            return {}

        analysis = {}

        for index_name in self.major_indices.values():
            index_df = results_df[results_df['指数'] == index_name]
            if index_df.empty:
                continue

            # 早盘分析 (09:30-10:00)
            morning_open = index_df[index_df['时段'] == '开盘阶段']
            # 尾盘分析 (14:30-15:00)
            close_period = index_df[index_df['时段'] == '收盘阶段']
            # 全天累计
            total_change = index_df['涨跌'].sum()

            analysis[index_name] = {
                '开盘表现': morning_open['涨跌幅(%)'].values[0] if not morning_open.empty else 0,
                '收盘表现': close_period['涨跌幅(%)'].values[0] if not close_period.empty else 0,
                '全天涨跌': total_change,
                '最大涨幅时段': index_df.loc[index_df['涨跌幅(%)'].idxmax(), '时段'] if not index_df.empty else '',
                '最大跌幅时段': index_df.loc[index_df['涨跌幅(%)'].idxmin(), '时段'] if not index_df.empty else '',
            }

            print(f"\n【{index_name}】")
            print(f"  开盘表现: {analysis[index_name]['开盘表现']:.2f}%")
            print(f"  收盘表现: {analysis[index_name]['收盘表现']:.2f}%")
            print(f"  全天累计: {analysis[index_name]['全天涨跌']:.2f} 点")
            print(f"  最强时段: {analysis[index_name]['最大涨幅时段']}")
            print(f"  最弱时段: {analysis[index_name]['最大跌幅时段']}")

        return analysis

    def get_key_time_points(self, index_code: str = '000001') -> pd.DataFrame:
        """获取关键时点数据"""
        print("\n" + "="*80)
        print(" " * 30 + "⏰ 关键时点数据 (上证指数)")
        print("="*80)

        df = self.get_intraday_data(index_code)
        if df.empty:
            return pd.DataFrame()

        # 关键时点
        key_points = ['09:30', '10:00', '10:30', '11:00', '11:30', '13:00', '13:30', '14:00', '14:30', '15:00']
        key_df = df[df['time'].isin(key_points)].copy()

        print(f"\n{'时点':<10} {'价格':<10} {'涨跌':<10} {'涨跌幅':<10} {'成交量(手)':<15} {'成交额(万)':<15}")
        print("-" * 80)
        for _, row in key_df.iterrows():
            print(f"{row['time']:<10} {row['price']:>8.2f} {row['change']:>8.2f} {row['change_pct']:>8.2f}% "
                  f"{row['volume']:>13.0f} {row['amount']/10000:>13.2f}")

        return key_df

    def compare_morning_afternoon(self) -> pd.DataFrame:
        """对比上午和下午表现"""
        print("\n" + "="*80)
        print(" " * 30 + "📈 上午 vs 下午对比分析")
        print("="*80)

        comparison = []

        for code, name in self.major_indices.items():
            df = self.get_intraday_data(code)
            if df.empty:
                continue

            # 上午 (09:30-11:30)
            morning_df = df[(df['time'] >= '09:30') & (df['time'] < '11:31')]
            # 下午 (13:00-15:00)
            afternoon_df = df[(df['time'] >= '13:00') & (df['time'] <= '15:00')]

            if morning_df.empty or afternoon_df.empty:
                continue

            morning_start = morning_df.iloc[0]['price']
            morning_end = morning_df.iloc[-1]['price']
            afternoon_start = afternoon_df.iloc[0]['price']
            afternoon_end = afternoon_df.iloc[-1]['price']

            morning_change = (morning_end - morning_start) / morning_start * 100 if morning_start > 0 else 0
            afternoon_change = (afternoon_end - afternoon_start) / afternoon_start * 100 if afternoon_start > 0 else 0

            morning_amount = morning_df['amount'].sum() / 10000
            afternoon_amount = afternoon_df['amount'].sum() / 10000

            comparison.append({
                '指数': name,
                '上午涨跌幅(%)': morning_change,
                '下午涨跌幅(%)': afternoon_change,
                '上午成交额(万)': morning_amount,
                '下午成交额(万)': afternoon_amount,
                '下午/上午成交比': afternoon_amount / morning_amount if morning_amount > 0 else 0,
            })

        comparison_df = pd.DataFrame(comparison)
        if not comparison_df.empty:
            print(f"\n{'指数':<10} {'上午涨跌':<12} {'下午涨跌':<12} {'上午成交':<15} {'下午成交':<15} {'成交比':<10}")
            print("-" * 80)
            for _, row in comparison_df.iterrows():
                print(f"{row['指数']:<10} {row['上午涨跌幅(%)']:>10.2f}% {row['下午涨跌幅(%)']:>10.2f}% "
                      f"{row['上午成交额(万)']:>13.2f} {row['下午成交额(万)']:>13.2f} {row['下午/上午成交比']:>8.2f}")

        return comparison_df

    def find_turning_points(self, index_code: str = '000001') -> pd.DataFrame:
        """发现指数转折点"""
        print("\n" + "="*80)
        print(" " * 30 + "🔄 关键转折点分析 (上证指数)")
        print("="*80)

        df = self.get_intraday_data(index_code)
        if df.empty:
            return pd.DataFrame()

        # 计算5分钟滚动变化
        df = df.sort_values('trade_time').copy()
        df['price_change_5min'] = df['price'].pct_change(periods=5) * 100

        # 找出最大变化点
        max_rise = df.loc[df['price_change_5min'].idxmax()]
        max_fall = df.loc[df['price_change_5min'].idxmin()]

        print(f"\n最大拉升点:")
        print(f"  时点: {max_rise['time']}")
        print(f"  价格: {max_rise['price']:.2f}")
        print(f"  5分钟涨幅: {max_rise['price_change_5min']:.2f}%")

        print(f"\n最大回落点:")
        print(f"  时点: {max_fall['time']}")
        print(f"  价格: {max_fall['price']:.2f}")
        print(f"  5分钟跌幅: {max_fall['price_change_5min']:.2f}%")

        # 找出最高点和最低点
        max_price = df.loc[df['price'].idxmax()]
        min_price = df.loc[df['price'].idxmin()]

        print(f"\n全天最高点:")
        print(f"  时点: {max_price['time']}")
        print(f"  价格: {max_price['price']:.2f}")

        print(f"\n全天最低点:")
        print(f"  时点: {min_price['time']}")
        print(f"  价格: {min_price['price']:.2f}")

        return pd.DataFrame([max_rise, max_fall, max_price, min_price])

    def sector_timeline_analysis(self, sector_name: str = '固态电池') -> pd.DataFrame:
        """板块分时分析"""
        print("\n" + "="*80)
        print(f" " * 25 + f"🔥 {sector_name} 板块分时分析")
        print("="*80)

        try:
            # 获取板块成分股
            df = adata.stock.market.all_capital_flow_east()
            if df is None or df.empty:
                return pd.DataFrame()

            sector_stocks = df[df['index_name'] == sector_name].copy()
            if sector_stocks.empty:
                print(f"未找到 {sector_name} 板块数据")
                return pd.DataFrame()

            # 取前5只股票分析
            top_stocks = sector_stocks.head(5)
            print(f"\n分析成分股: {', '.join(top_stocks['stock_name'].tolist())}")

            results = []
            for _, stock in top_stocks.iterrows():
                code = stock['stock_code']
                name = stock['stock_name']
                df_min = self.get_intraday_data(code)
                if df_min.empty:
                    continue

                # 全天表现
                start_price = df_min.iloc[0]['price']
                end_price = df_min.iloc[-1]['price']
                day_change = (end_price - start_price) / start_price * 100 if start_price > 0 else 0

                results.append({
                    '股票代码': code,
                    '股票名称': name,
                    '开盘价': start_price,
                    '收盘价': end_price,
                    '涨跌幅(%)': day_change,
                })

            if results:
                result_df = pd.DataFrame(results)
                result_df = result_df.sort_values('涨跌幅(%)', ascending=False)
                print(f"\n{'股票代码':<10} {'股票名称':<12} {'开盘价':<10} {'收盘价':<10} {'涨跌幅(%)':<10}")
                print("-" * 60)
                for _, row in result_df.iterrows():
                    print(f"{row['股票代码']:<10} {row['股票名称']:<12} {row['开盘价']:>8.2f} "
                          f"{row['收盘价']:>8.2f} {row['涨跌幅(%)']:>8.2f}%")
                return result_df

        except Exception as e:
            print(f"板块分析失败: {e}")

        return pd.DataFrame()


def main():
    """主函数"""
    print("\n" + "🎯"*40)
    print(" " * 20 + "A 股分时盘面时间线分析")
    print(" " * 15 + f"分析时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("🎯"*40)

    analyzer = IntradayTimelineAnalyzer()

    # 1. 指数分时时间线分析
    results_df = analyzer.index_timeline_analysis()

    # 2. 交易模式分析
    analyzer.analyze_trading_pattern(results_df)

    # 3. 关键时点数据
    analyzer.get_key_time_points('000001')

    # 4. 上午 vs 下午对比
    analyzer.compare_morning_afternoon()

    # 5. 关键转折点分析
    analyzer.find_turning_points('000001')

    # 6. 最强板块分时分析
    analyzer.sector_timeline_analysis('固态电池')

    print("\n" + "="*80)
    print("✅ 分时时间线分析完成!")
    print("="*80)


if __name__ == '__main__':
    main()
