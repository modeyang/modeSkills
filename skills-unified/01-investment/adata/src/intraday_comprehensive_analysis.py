#!/usr/bin/env python3
"""
A股分时盘面全景分析 - 基于30分钟维度的综合回顾
整合资金流向、板块强度、强势个股的时间线分析
"""

import adata
import pandas as pd
from datetime import datetime, timedelta
from typing import Dict, List, Tuple
import sys


class ComprehensiveIntradayAnalyzer:
    """综合分时盘面分析器"""

    def __init__(self):
        self.today = datetime.now().strftime('%Y-%m-%d')

        # A股交易时段（30分钟维度）
        self.trading_periods = [
            ('09:30', '10:00', '开盘集合竞价'),
            ('10:00', '10:30', '早盘进攻'),
            ('10:30', '11:00', '上午博弈'),
            ('11:00', '11:30', '午前收官'),
            ('13:00', '13:30', '午后开局'),
            ('13:30', '14:00', '午后延续'),
            ('14:00', '14:30', '尾盘前奏'),
            ('14:30', '15:00', '尾盘冲刺'),
        ]

        # 主要指数
        self.major_indices = {
            '000001': '上证指数',
            '399001': '深证成指',
            '399006': '创业板指',
            '000016': '上证50',
            '399300': '沪深300',
        }

        # 热门股票池（用于资金流向分析）
        self.hot_stocks_pool = [
            '600519', '000001', '000002', '600000', '600036',  # 权重股
            '300059', '002407', '002361', '000592', '600693',  # 热门股
            '688981', '301667', '603248', '301123', '002837',  # 新股/强势股
        ]

    def get_intraday_data(self, stock_code: str) -> pd.DataFrame:
        """获取分时数据"""
        try:
            df = adata.stock.market.get_market_min(stock_code=stock_code)
            if df is not None and not df.empty:
                df['trade_time'] = pd.to_datetime(df['trade_time'])
                df['time'] = df['trade_time'].dt.strftime('%H:%M')
                # 过滤交易时间
                df = df[(df['time'] >= '09:30') & (df['time'] <= '15:00')].copy()
                # 过滤午休时间
                df = df[(df['time'] < '11:31') | (df['time'] >= '13:00')].copy()
                df = df.sort_values('time').reset_index(drop=True)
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

    # ==================== 指数分时分析 ====================

    def index_timeline_analysis(self) -> Dict:
        """指数分时时间线分析"""
        print("\n" + "="*100)
        print(" " * 35 + "📊 一、主要指数分时时间线")
        print("="*100)

        results = {}

        for code, name in self.major_indices.items():
            df = self.get_intraday_data(code)
            if df.empty:
                continue

            print(f"\n【{name}】")
            print("-" * 100)
            print(f"{'时段':<12} {'开盘价':<10} {'收盘价':<10} {'涨跌':<10} {'涨跌幅':<10} {'振幅':<10} {'成交额(万)':<15} {'特征':<20}")
            print("-" * 100)

            period_results = []
            for start, end, period_name in self.trading_periods:
                period_data = self.analyze_period(df, start, end)
                if period_data:
                    # 判断时段特征
                    feature = self._get_period_feature(period_data)

                    print(f"{period_name:<12} {period_data['start_price']:>8.2f} {period_data['end_price']:>8.2f} "
                          f"{period_data['change']:>8.2f} {period_data['change_pct']:>8.2f}% "
                          f"{period_data['amplitude']:>8.2f}% {period_data['amount']/10000:>13.2f} {feature:<20}")

                    period_results.append({
                        '时段': period_name,
                        '涨跌幅(%)': period_data['change_pct'],
                        '成交额(万)': period_data['amount'] / 10000,
                        '特征': feature,
                    })

            results[name] = period_results

        return results

    def _get_period_feature(self, period_data: Dict) -> str:
        """判断时段特征"""
        change_pct = period_data['change_pct']
        amplitude = period_data['amplitude']
        amount = period_data['amount'] / 10000

        if change_pct > 0.3:
            return "强势拉升"
        elif change_pct > 0.1:
            return "震荡上行"
        elif change_pct < -0.3:
            return "明显回落"
        elif change_pct < -0.1:
            return "震荡下行"
        elif amplitude > 0.5:
            return "剧烈震荡"
        else:
            return "横盘整理"

    # ==================== 资金流向分析 ====================

    def capital_flow_timeline_analysis(self) -> Dict:
        """资金流向分时分析"""
        print("\n" + "="*100)
        print(" " * 38 + "💰 二、资金流向时间线")
        print("="*100)

        results = {}
        results['时段列表'] = [p[2] for p in self.trading_periods]

        # 获取热门股票资金流向
        print("\n分析热门股票资金流向...")
        stock_flows = []

        for code in self.hot_stocks_pool:
            df = self.get_intraday_data(code)
            if df.empty:
                continue

            period_changes = []
            for start, end, period_name in self.trading_periods:
                period_data = self.analyze_period(df, start, end)
                if period_data:
                    period_changes.append({
                        '股票代码': code,
                        '时段': period_name,
                        '涨跌幅(%)': period_data['change_pct'],
                        '成交额(万)': period_data['amount'] / 10000,
                    })

            stock_flows.extend(period_changes)

        if stock_flows:
            df_flows = pd.DataFrame(stock_flows)

            # 统计每个时段的资金情况
            print(f"\n{'时段':<12} {'平均涨跌幅':<12} {'总成交额(万)':<15} {'上涨股票数':<12} {'下跌股票数':<12} {'资金特征':<20}")
            print("-" * 100)

            for period_name in results['时段列表']:
                period_df = df_flows[df_flows['时段'] == period_name]
                if not period_df.empty:
                    avg_change = period_df['涨跌幅(%)'].mean()
                    total_amount = period_df['成交额(万)'].sum()
                    up_count = (period_df['涨跌幅(%)'] > 0).sum()
                    down_count = (period_df['涨跌幅(%)'] < 0).sum()

                    # 判断资金特征
                    if avg_change > 0.2:
                        flow_feature = "大幅流入"
                    elif avg_change > 0:
                        flow_feature = "温和流入"
                    elif avg_change < -0.2:
                        flow_feature = "大幅流出"
                    else:
                        flow_feature = "温和流出"

                    print(f"{period_name:<12} {avg_change:>10.2f}% {total_amount:>13.2f} {up_count:>10} {down_count:>10} {flow_feature:<20}")

                    results[period_name] = {
                        '平均涨跌幅': avg_change,
                        '总成交额(万)': total_amount,
                        '上涨股票数': int(up_count),
                        '下跌股票数': int(down_count),
                        '资金特征': flow_feature,
                    }

        return results

    # ==================== 板块强度分析 ====================

    def sector_strength_timeline_analysis(self) -> Dict:
        """板块强度分时分析"""
        print("\n" + "="*100)
        print(" " * 35 + "🔥 三、板块强度时间线")
        print("="*100)

        try:
            # 获取板块资金流向
            df = adata.stock.market.all_capital_flow_east()
            if df is None or df.empty:
                print("暂无板块数据")
                return {}

            # 按板块统计
            df_grouped = df.groupby(['index_code', 'index_name']).agg({
                'change_pct': 'first',
                'main_net_inflow': 'sum'
            }).reset_index()

            # 找出各时段最强板块
            top_sectors = df_grouped.sort_values('main_net_inflow', ascending=False).head(10)

            print(f"\n今日最强板块 TOP10 (基于主力资金净流入):")
            print("-" * 100)
            print(f"{'排名':<6} {'板块代码':<12} {'板块名称':<20} {'涨跌幅(%)':<12} {'主力净流入(万)':<18}")
            print("-" * 100)

            for idx, row in enumerate(top_sectors.itertuples(), 1):
                inflow_wan = row.main_net_inflow / 10000
                print(f"{idx:<6} {row.index_code:<12} {row.index_name:<20} {row.change_pct:>10.2f}% {inflow_wan:>16.2f}")

            # 分析最强板块成分股
            if not top_sectors.empty:
                top_sector = top_sectors.iloc[0]
                sector_name = top_sector['index_name']

                print(f"\n【{sector_name}】板块成分股表现:")
                print("-" * 100)

                sector_stocks = df[df['index_name'] == sector_name].copy()
                if not sector_stocks.empty:
                    # 获取成分股分时数据
                    top_stocks = sector_stocks.head(5)

                    stock_analysis = []
                    for _, stock in top_stocks.iterrows():
                        code = stock['stock_code']
                        name = stock['stock_name']

                        stock_df = self.get_intraday_data(code)
                        if not stock_df.empty:
                            start_price = stock_df.iloc[0]['price']
                            end_price = stock_df.iloc[-1]['price']
                            day_change = (end_price - start_price) / start_price * 100 if start_price > 0 else 0

                            stock_analysis.append({
                                '股票代码': code,
                                '股票名称': name,
                                '开盘价': start_price,
                                '收盘价': end_price,
                                '涨跌幅(%)': day_change,
                            })

                    if stock_analysis:
                        stock_df = pd.DataFrame(stock_analysis)
                        stock_df = stock_df.sort_values('涨跌幅(%)', ascending=False)

                        print(f"{'股票代码':<10} {'股票名称':<12} {'开盘价':<10} {'收盘价':<10} {'涨跌幅(%)':<12} {'表现':<15}")
                        print("-" * 100)

                        for _, row in stock_df.iterrows():
                            performance = "强势" if row['涨跌幅(%)'] > 2 else "活跃" if row['涨跌幅(%)'] > 0 else "低迷"
                            print(f"{row['股票代码']:<10} {row['股票名称']:<12} {row['开盘价']:>8.2f} "
                                  f"{row['收盘价']:>8.2f} {row['涨跌幅(%)']:>10.2f}% {performance:<15}")

            return {
                'top_sectors': top_sectors,
                'sector_name': top_sector['index_name'] if not top_sectors.empty else '',
            }

        except Exception as e:
            print(f"板块分析失败: {e}")
            return {}

    # ==================== 强势个股分析 ====================

    def hot_stocks_timeline_analysis(self) -> Dict:
        """强势个股分时分析"""
        print("\n" + "="*100)
        print(" " * 35 + "🎯 四、强势个股时间线")
        print("="*100)

        try:
            # 获取东方财富人气榜
            print("\n【东方财富人气榜 TOP20】")
            print("-" * 100)

            df = adata.sentiment.hot.pop_rank_100_east()
            if df is not None and not df.empty:
                top20 = df.head(20)[['rank', 'stock_code', 'short_name', 'price', 'change_pct']]
                top20.columns = ['排名', '股票代码', '股票名称', '现价', '涨跌幅(%)']

                print(f"{'排名':<6} {'股票代码':<10} {'股票名称':<12} {'现价':<10} {'涨跌幅(%)':<12} {'特征':<15}")
                print("-" * 100)

                for _, row in top20.iterrows():
                    feature = self._get_stock_feature(row['涨跌幅(%)'])
                    print(f"{row['排名']:<6} {row['股票代码']:<10} {row['股票名称']:<12} "
                          f"{row['现价']:>8.2f} {row['涨跌幅(%)']:>10.2f}% {feature:<15}")

                # 分析人气榜前5名的分时表现
                print("\n【人气榜 TOP5 分时表现】")
                print("-" * 100)

                top5_codes = top20.head(5)['股票代码'].tolist()

                for code in top5_codes:
                    df_min = self.get_intraday_data(code)
                    if df_min.empty:
                        continue

                    stock_name = top20[top20['股票代码'] == code]['股票名称'].values[0]

                    print(f"\n{stock_name} ({code}):")
                    print(f"  {'时段':<12} {'开盘价':<10} {'收盘价':<10} {'涨跌幅':<10} {'成交额(万)':<15} {'特征':<15}")
                    print("  " + "-" * 85)

                    for start, end, period_name in self.trading_periods:
                        period_data = self.analyze_period(df_min, start, end)
                        if period_data:
                            feature = self._get_period_feature(period_data)
                            print(f"  {period_name:<12} {period_data['start_price']:>8.2f} {period_data['end_price']:>8.2f} "
                                  f"{period_data['change_pct']:>8.2f}% {period_data['amount']/10000:>13.2f} {feature:<15}")

                return {'hot_stocks': top20}

        except Exception as e:
            print(f"强势个股分析失败: {e}")

        return {}

    def _get_stock_feature(self, change_pct: float) -> str:
        """判断个股特征"""
        if change_pct >= 10:
            return "涨停"
        elif change_pct >= 7:
            return "强势"
        elif change_pct >= 3:
            return "活跃"
        elif change_pct >= 0:
            return "微涨"
        elif change_pct >= -3:
            return "微跌"
        else:
            return "弱势"

    # ==================== 综合时间线分析 ====================

    def comprehensive_timeline_summary(self, index_results: Dict, capital_results: Dict,
                                       sector_results: Dict, hot_results: Dict) -> None:
        """综合时间线总结"""
        print("\n" + "="*100)
        print(" " * 30 + "📝 五、全天盘面综合时间线总结")
        print("="*100)

        print(f"\n{'时段':<12} {'指数表现':<30} {'资金流向':<20} {'市场特征':<35}")
        print("-" * 100)

        for period_name in self.trading_periods:
            period_name_str = period_name[2]

            # 综合指数表现
            index_features = []
            for index_name, periods in index_results.items():
                for p in periods:
                    if p['时段'] == period_name_str:
                        index_features.append(f"{index_name}:{p['涨跌幅(%)']:.2f}%")

            index_summary = ", ".join(index_features[:3])  # 只显示前3个指数

            # 资金流向特征
            capital_feature = capital_results.get(period_name_str, {}).get('资金特征', '无数据')

            # 综合市场特征
            market_features = []
            if index_features:
                avg_change = sum([float(f.split(':')[1].replace('%','')) for f in index_features]) / len(index_features)
                if avg_change > 0.2:
                    market_features.append("指数普涨")
                elif avg_change < -0.2:
                    market_features.append("指数承压")
                else:
                    market_features.append("指数分化")

            if capital_feature == "大幅流入":
                market_features.append("资金抢筹")
            elif capital_feature == "大幅流出":
                market_features.append("资金撤离")

            market_summary = ", ".join(market_features) if market_features else "震荡整理"

            print(f"{period_name_str:<12} {index_summary:<30} {capital_feature:<20} {market_summary:<35}")

    # ==================== 主函数 ====================

    def run_analysis(self):
        """运行完整分析"""
        print("\n" + "🎯"*50)
        print(" " * 20 + "A股分时盘面全景分析报告")
        print(" " * 15 + f"分析日期: {datetime.now().strftime('%Y-%m-%d')}")
        print(" " * 15 + f"生成时间: {datetime.now().strftime('%H:%M:%S')}")
        print("🎯"*50)

        # 1. 指数分时分析
        index_results = self.index_timeline_analysis()

        # 2. 资金流向分析
        capital_results = self.capital_flow_timeline_analysis()

        # 3. 板块强度分析
        sector_results = self.sector_strength_timeline_analysis()

        # 4. 强势个股分析
        hot_results = self.hot_stocks_timeline_analysis()

        # 5. 综合时间线总结
        self.comprehensive_timeline_summary(index_results, capital_results, sector_results, hot_results)

        print("\n" + "="*100)
        print("✅ 分时盘面全景分析完成!")
        print("="*100)


def main():
    """主函数"""
    analyzer = ComprehensiveIntradayAnalyzer()
    analyzer.run_analysis()


if __name__ == '__main__':
    main()
