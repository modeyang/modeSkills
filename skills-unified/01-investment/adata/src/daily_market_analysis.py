#!/usr/bin/env python3
"""
A 股盘面分析工具 - 基于资金流向、板块强度、强势个股的综合分析
支持当日分时盘面回顾
"""

import adata
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Tuple
import sys


class MarketAnalyzer:
    """市场分析器"""

    def __init__(self):
        self.today = datetime.now().strftime('%Y-%m-%d')

    def get_index_performance(self) -> pd.DataFrame:
        """获取主要指数表现"""
        print("\n" + "="*60)
        print("📊 主要指数表现")
        print("="*60)

        # 主要指数代码
        major_indices = {
            '000001': ('上证指数', '000001'),
            '399001': ('深证成指', '399001'),
            '399006': ('创业板指', '399006'),
            '399300': ('沪深300', '399300'),
            '000016': ('上证50', '000016'),
            '399905': ('中证500', '399905'),
        }

        df_list = []
        for code, (name, idx_code) in major_indices.items():
            try:
                # 获取当日实时行情
                df = adata.stock.market.get_market_index(
                    index_code=idx_code,
                    start_date=(datetime.now() - timedelta(days=5)).strftime('%Y-%m-%d')
                )
                if df is not None and not df.empty:
                    latest = df.iloc[-1]
                    row = pd.DataFrame([{
                        '指数名称': name,
                        '点位': latest['close'],
                        '涨跌幅(%)': latest['change_pct'],
                        '成交额(万)': latest['amount'] / 10000,
                        '成交量(手)': latest['volume']
                    }])
                    df_list.append(row)
            except Exception as e:
                print(f"获取 {name} 数据失败: {e}")

        if df_list:
            result = pd.concat(df_list, ignore_index=True)
            result = result.sort_values('涨跌幅(%)', ascending=False)
            print(result.to_string(index=False))
            return result
        return pd.DataFrame()

    def get_sector_strength(self, top_n: int = 15) -> pd.DataFrame:
        """获取板块强度排名"""
        print("\n" + "="*60)
        print("🔥 概念板块强度 TOP{}".format(top_n))
        print("="*60)

        try:
            # 获取所有概念板块的资金流向
            df = adata.stock.market.all_capital_flow_east()
            if df is not None and not df.empty:
                # 按主力净流入排序
                df_grouped = df.groupby(['index_code', 'index_name']).agg({
                    'change_pct': 'first',
                    'main_net_inflow': 'sum'
                }).reset_index()
                df_grouped = df_grouped.sort_values('main_net_inflow', ascending=False).head(top_n)
                df_grouped.columns = ['板块代码', '板块名称', '涨跌幅(%)', '主力净流入(万)']
                print(df_grouped.to_string(index=False))
                return df_grouped
        except Exception as e:
            print(f"获取板块强度失败: {e}")

        return pd.DataFrame()

    def get_hot_stocks(self) -> pd.DataFrame:
        """获取热门股票"""
        print("\n" + "="*60)
        print("🎯 东方财富人气榜 TOP20")
        print("="*60)

        try:
            df = adata.sentiment.hot.pop_rank_100_east()
            if df is not None and not df.empty:
                result = df.head(20)[['rank', 'stock_code', 'short_name', 'price', 'change_pct']]
                result.columns = ['排名', '股票代码', '股票名称', '现价', '涨跌幅(%)']
                print(result.to_string(index=False))
                return result
        except Exception as e:
            print(f"获取人气榜失败: {e}")

        return pd.DataFrame()

    def get_capital_flow_analysis(self) -> pd.DataFrame:
        """市场整体资金流向分析"""
        print("\n" + "="*60)
        print("💰 市场资金流向分析")
        print("="*60)

        try:
            # 获取概念板块资金流向
            df = adata.stock.market.all_capital_flow_east()
            if df is not None and not df.empty:
                # 统计整体情况
                df_grouped = df.groupby(['index_code', 'index_name']).agg({
                    'main_net_inflow': 'sum'
                }).reset_index()

                inflow_count = (df_grouped['main_net_inflow'] > 0).sum()
                outflow_count = (df_grouped['main_net_inflow'] < 0).sum()

                total_inflow = df_grouped[df_grouped['main_net_inflow'] > 0]['main_net_inflow'].sum()
                total_outflow = abs(df_grouped[df_grouped['main_net_inflow'] < 0]['main_net_inflow'].sum())

                print(f"净流入板块数: {inflow_count}")
                print(f"净流出板块数: {outflow_count}")
                print(f"整体净流入: {total_inflow - total_outflow:.2f} 万元")

                # 显示TOP5流入/流出
                print("\n资金流入 TOP5:")
                top_in = df_grouped.sort_values('main_net_inflow', ascending=False).head(5)
                top_in.columns = ['板块代码', '板块名称', '主力净流入(万)']
                print(top_in.to_string(index=False))

                print("\n资金流出 TOP5:")
                top_out = df_grouped.sort_values('main_net_inflow', ascending=True).head(5)
                top_out.columns = ['板块代码', '板块名称', '主力净流入(万)']
                print(top_out.to_string(index=False))

                return df_grouped
        except Exception as e:
            print(f"获取资金流向分析失败: {e}")

        return pd.DataFrame()

    def get_long_hu_bang(self) -> pd.DataFrame:
        """获取龙虎榜数据"""
        print("\n" + "="*60)
        print("🏆 龙虎榜数据")
        print("="*60)

        try:
            df = adata.sentiment.hot.list_a_list_daily()
            if df is not None and not df.empty:
                # 按上榜次数排序
                stock_counts = df.groupby(['stock_code', 'short_name']).size().reset_index(name='上榜次数')
                stock_counts = stock_counts.sort_values('上榜次数', ascending=False).head(15)
                print(stock_counts.to_string(index=False))
                return stock_counts
        except Exception as e:
            print(f"获取龙虎榜失败: {e}")

        return pd.DataFrame()

    def get_sector_stocks_analysis(self, sector_name: str = None, top_n: int = 10) -> pd.DataFrame:
        """获取板块个股分析"""
        print("\n" + "="*60)
        if sector_name:
            print(f"🔍 {sector_name} 板块个股分析 TOP{top_n}")
        else:
            # 获取最强板块的个股
            sector_df = self.get_sector_strength(top_n=1)
            if not sector_df.empty:
                sector_name = sector_df.iloc[0]['板块名称']
                print(f"🔍 最强板块 [{sector_name}] 个股分析 TOP{top_n}")
            else:
                return pd.DataFrame()

        print("="*60)

        try:
            # 获取板块成分股
            df = adata.stock.market.all_capital_flow_east()
            if df is not None and not df.empty:
                # 筛选指定板块
                sector_stocks = df[df['index_name'] == sector_name].copy()
                if not sector_stocks.empty:
                    sector_stocks = sector_stocks.sort_values('main_net_inflow', ascending=False).head(top_n)
                    result = sector_stocks[['stock_code', 'stock_name', 'main_net_inflow', 'max_net_inflow', 'lg_net_inflow']]
                    result.columns = ['股票代码', '股票名称', '主力净流入(万)', '超大单净流入(万)', '大单净流入(万)']
                    print(result.to_string(index=False))
                    return result
        except Exception as e:
            print(f"获取板块个股分析失败: {e}")

        return pd.DataFrame()

    def get_index_intraday(self, index_code: str = '000001') -> pd.DataFrame:
        """获取指数分时数据"""
        print("\n" + "="*60)
        index_names = {
            '000001': '上证指数',
            '399001': '深证成指',
            '399006': '创业板指'
        }
        name = index_names.get(index_code, '指数')
        print(f"⏰ {name} 分时数据")
        print("="*60)

        try:
            df = adata.stock.market.get_market_index(
                index_code=index_code,
                start_date=(datetime.now() - timedelta(days=3)).strftime('%Y-%m-%d')
            )
            if df is not None and not df.empty:
                print("\n最近3个交易日表现:")
                df_display = df.tail(3)[['trade_date', 'close', 'change_pct', 'volume', 'amount']]
                df_display.columns = ['日期', '收盘点位', '涨跌幅(%)', '成交量', '成交额']
                print(df_display.to_string(index=False))
                return df
        except Exception as e:
            print(f"获取分时数据失败: {e}")

        return pd.DataFrame()

    def generate_summary(self) -> str:
        """生成盘面总结"""
        print("\n" + "="*60)
        print("📝 盘面总结")
        print("="*60)

        summary = []
        summary.append(f"分析时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        # 获取指数表现
        index_df = self.get_index_performance()
        if not index_df.empty:
            top_idx = index_df.iloc[0]
            bottom_idx = index_df.iloc[-1]
            summary.append(f"\n最强指数: {top_idx['指数名称']} ({top_idx['涨跌幅(%)']:.2f}%)")
            summary.append(f"最弱指数: {bottom_idx['指数名称']} ({bottom_idx['涨跌幅(%)']:.2f}%)")

        # 获取板块强度
        sector_df = self.get_sector_strength(top_n=5)
        if not sector_df.empty:
            summary.append(f"\n最强板块: {sector_df.iloc[0]['板块名称']} (主力净流入: {sector_df.iloc[0]['主力净流入(万)']:.2f}万元)")

        # 获取资金流向
        self.get_capital_flow_analysis()

        # 获取龙虎榜
        self.get_long_hu_bang()

        return "\n".join(summary)


def main():
    """主函数"""
    print("\n" + "🎯"*30)
    print(" " * 15 + "A 股盘面分析报告")
    print(" " * 12 + f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("🎯"*30)

    analyzer = MarketAnalyzer()

    # 1. 指数表现
    analyzer.get_index_performance()

    # 2. 板块强度
    analyzer.get_sector_strength(top_n=15)

    # 3. 热门股票
    analyzer.get_hot_stocks()

    # 4. 资金流向
    analyzer.get_capital_flow_analysis()

    # 5. 龙虎榜
    analyzer.get_long_hu_bang()

    # 6. 最强板块个股分析
    analyzer.get_sector_stocks_analysis(top_n=10)

    # 7. 指数分时数据
    analyzer.get_index_intraday('000001')

    # 8. 总结
    print("\n" + "="*60)
    print("✅ 分析完成!")
    print("="*60)


if __name__ == '__main__':
    main()
