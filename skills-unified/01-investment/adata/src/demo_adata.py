# coding:utf-8
"""
Adata 演示脚本

本脚本演示 adata 库的各种功能，包括：
- 股票基础信息查询
- 行情数据获取
- 概念板块分析
- 资金流向分析
- 舆情数据查询
- 实用工具使用

运行方式:
    python skills/adata/src/demo_adata.py
"""

import adata
import pandas as pd
import time
import logging
from pathlib import Path
from typing import Optional
import sys

# 添加父目录到路径以支持相对导入
sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    from data_tools import AdataTools, Config, Presets
    TOOLS_AVAILABLE = True
except ImportError:
    TOOLS_AVAILABLE = False
    print("警告: data_tools 模块不可用，将使用原始 API")

# ============ 日志配置 ============
logging.basicConfig(
    level=logging.INFO,
    format='[%(levelname)s] %(message)s'
)
logger = logging.getLogger(__name__)


# ============ 工具函数 ============
def print_section(title: str):
    """打印分隔标题"""
    print(f"\n{'=' * 50}")
    print(f"  {title}")
    print(f"{'=' * 50}")


def print_summary(df: pd.DataFrame, name: str = "数据"):
    """打印数据摘要"""
    if df is None or df.empty:
        print(f"⚠️  {name}: 无数据")
        return

    print(f"📊 {name}:")
    print(f"   - 行数: {len(df)}")
    print(f"   - 列数: {len(df.columns)}")
    print(f"   - 列名: {', '.join(df.columns.tolist()[:5])}{'...' if len(df.columns) > 5 else ''}")
    print(f"   - 时间范围: {df.iloc[0].name if hasattr(df.iloc[0], 'name') else 'N/A'} ~ {df.iloc[-1].name if hasattr(df.iloc[-1], 'name') else 'N/A'}")


def save_data(df: pd.DataFrame, filename: str, output_dir: Optional[Path] = None):
    """
    保存数据到文件

    Args:
        df: 要保存的数据
        filename: 文件名
        output_dir: 输出目录，默认为 ./output
    """
    if df is None or df.empty:
        print(f"⚠️  数据为空，跳过保存: {filename}")
        return

    output_dir = output_dir or Path("./output")
    output_dir.mkdir(parents=True, exist_ok=True)

    filepath = output_dir / filename

    try:
        if filename.endswith('.csv'):
            df.to_csv(filepath, index=False, encoding='utf-8-sig')
        elif filename.endswith('.parquet'):
            df.to_parquet(filepath, index=False)
        elif filename.endswith('.xlsx'):
            df.to_excel(filepath, index=False, engine='openpyxl')
        else:
            df.to_csv(filepath.with_suffix('.csv'), index=False, encoding='utf-8-sig')

        print(f"💾 已保存: {filepath}")
    except Exception as e:
        print(f"❌ 保存失败 {filename}: {e}")


# ============ 演示函数 ============

def demo_1_stock_list():
    """演示1: 获取股票列表"""
    print_section("1. 股票列表查询")

    try:
        print("正在获取所有A股代码...")
        df = adata.stock.info.all_code()

        print(f"✅ 获取成功！共 {len(df)} 只股票")
        print(f"\n交易所分布:")
        print(df['exchange'].value_counts())

        print(f"\n前5只股票:")
        print(df.head())

        # 保存结果
        save_data(df, "stock_list.csv")

        return df
    except Exception as e:
        logger.error(f"获取股票列表失败: {e}")
        return pd.DataFrame()


def demo_2_stock_info(stock_code: str = "000001"):
    """演示2: 获取个股详细信息"""
    print_section(f"2. 个股详细信息 ({stock_code})")

    try:
        # 基本信息
        print("📌 获取股本信息...")
        shares = adata.stock.info.get_stock_shares(stock_code=stock_code, is_history=False)
        if not shares.empty:
            print(shares)

        # 行业信息
        print("\n🏭 获取申万行业...")
        industry = adata.stock.info.get_industry_sw(stock_code=stock_code)
        if not industry.empty:
            print(industry)

        # 概念信息
        print("\n💡 获取概念板块（东财）...")
        concepts = adata.stock.info.get_concept_east(stock_code=stock_code)
        if not concepts.empty:
            print(f"所属概念数量: {len(concepts)}")
            print(concepts.head(5))

        return {
            'shares': shares,
            'industry': industry,
            'concepts': concepts
        }
    except Exception as e:
        logger.error(f"获取个股信息失败: {e}")
        return {}


def demo_3_market_data(stock_code: str = "600519"):
    """演示3: 获取行情数据"""
    print_section(f"3. 行情数据获取 ({stock_code})")

    results = {}

    try:
        # 日K线
        print("📈 获取日K线（前复权）...")
        df = adata.stock.market.get_market(
            stock_code=stock_code,
            start_date='2023-01-01',
            k_type=1,           # 日K
            adjust_type=1       # 前复权
        )

        if not df.empty:
            print_summary(df, "日K线")
            print(f"\n最新3条数据:")
            print(df.tail(3)[['trade_date', 'open', 'close', 'volume']])
            results['daily'] = df

            # 保存
            save_data(df, f"market_{stock_code}_daily.csv")

        # 分时行情
        print("\n⏰ 获取分时行情...")
        df_min = adata.stock.market.get_market_min(stock_code=stock_code)
        if not df_min.empty:
            print_summary(df_min, "分时行情")
            results['min'] = df_min

    except Exception as e:
        logger.error(f"获取行情数据失败: {e}")

    return results


def demo_4_realtime_quotes(codes: list = None):
    """演示4: 获取实时行情"""
    print_section("4. 实时行情查询")

    if codes is None:
        codes = ['600519', '000001', '000002', '600000']

    try:
        print(f"正在获取 {len(codes)} 只股票的实时行情...")
        df = adata.stock.market.list_market_current(stock_codes=codes)

        if not df.empty:
            print(f"✅ 获取成功！")
            print(df)

            # 分析
            print(f"\n涨跌分布:")
            up_count = (df['change_pct'] > 0).sum()
            down_count = (df['change_pct'] < 0).sum()
            print(f"  上涨: {up_count}, 下跌: {down_count}, 平盘: {len(df) - up_count - down_count}")

            return df
        else:
            print("⚠️  无实时行情数据")
            return pd.DataFrame()

    except Exception as e:
        logger.error(f"获取实时行情失败: {e}")
        return pd.DataFrame()


def demo_5_concept_analysis():
    """演示5: 概念板块分析"""
    print_section("5. 概念板块分析")

    try:
        # 获取所有概念
        print("📋 获取所有东方财富概念...")
        all_concepts = adata.stock.info.all_concept_code_east()
        print(f"✅ 共 {len(all_concepts)} 个概念板块")

        # 获取某个概念的成分股
        concept_code = "BK0637"  # 新能源汽车
        print(f"\n🔍 获取概念 {concept_code} 的成分股...")

        stocks = adata.stock.info.concept_constituent_east(concept_code=concept_code)
        if not stocks.empty:
            print(f"✅ 共 {len(stocks)} 只成分股")
            print(stocks.head(10))

            # 获取成分股实时行情
            print(f"\n📊 获取成分股实时行情（前10只）...")
            code_list = stocks['stock_code'].head(10).tolist()

            quotes = adata.stock.market.list_market_current(stock_codes=code_list)
            if not quotes.empty:
                print(f"{'股票代码':<10} {'股票名称':<10} {'现价':>10} {'涨跌幅':>10}")
                print("-" * 50)
                for _, row in quotes.iterrows():
                    print(f"{row['stock_code']:<10} {row['short_name']:<10} {row['price']:>10.2f} {row['change_pct']:>10.2f}%")

            # 保存成分股列表
            save_data(stocks, f"concept_{concept_code}_stocks.csv")

        return {
            'all_concepts': all_concepts,
            'stocks': stocks
        }

    except Exception as e:
        logger.error(f"概念分析失败: {e}")
        return {}


def demo_6_capital_flow(stock_code: str = "000001"):
    """演示6: 资金流向分析"""
    print_section(f"6. 资金流向分析 ({stock_code})")

    try:
        print("💰 获取个股资金流向（近30日）...")
        df = adata.stock.market.get_capital_flow(
            stock_code=stock_code,
            start_date='2024-01-01'
        )

        if not df.empty:
            print_summary(df, "资金流向")

            # 统计分析
            print(f"\n资金流向统计:")
            total_main = df['main_net_inflow'].sum()
            total_max = df['max_net_inflow'].sum()
            total_lg = df['lg_net_inflow'].sum()

            print(f"  主力净流入: {total_main/1e8:.2f} 亿元")
            print(f"  特大单净流入: {total_max/1e8:.2f} 亿元")
            print(f"  大单净流入: {total_lg/1e8:.2f} 亿元")

            # 最近5天
            print(f"\n最近5天资金流向:")
            recent = df.tail(5)[['trade_date', 'main_net_inflow', 'max_net_inflow']]
            print(recent.to_string(index=False))

            # 保存
            save_data(df, f"capital_flow_{stock_code}.csv")

            return df
        else:
            print("⚠️  无资金流向数据")
            return pd.DataFrame()

    except Exception as e:
        logger.error(f"获取资金流向失败: {e}")
        return pd.DataFrame()


def demo_7_north_capital():
    """演示7: 北向资金分析"""
    print_section("7. 北向资金分析")

    try:
        print("🌊 获取北向资金历史流向...")
        df = adata.sentiment.north.north_flow(start_date='2024-01-01')

        if not df.empty:
            print_summary(df, "北向资金")

            # 统计分析
            print(f"\n北向资金统计:")
            total_net = df['net_tgt'].sum()
            total_buy = df['buy_tgt'].sum()
            total_sell = df['sell_tgt'].sum()

            print(f"  累计净买入: {total_net/1e8:.2f} 亿元")
            print(f"  累计买入: {total_buy/1e8:.2f} 亿元")
            print(f"  累计卖出: {total_sell/1e8:.2f} 亿元")

            # 沪深对比
            print(f"\n沪深港通对比:")
            sh_net = df['net_hgt'].sum()
            sz_net = df['net_sgt'].sum()
            total = abs(sh_net) + abs(sz_net)
            print(f"  沪港通占比: {abs(sh_net)/total*100:.1f}%")
            print(f"  深港通占比: {abs(sz_net)/total*100:.1f}%")

            # 最近5天
            print(f"\n最近5天流向:")
            recent = df.tail(5)[['trade_date', 'net_hgt', 'net_sgt', 'net_tgt']]
            print(recent.to_string(index=False))

            # 保存
            save_data(df, "north_capital_flow.csv")

            return df
        else:
            print("⚠️  无北向资金数据")
            return pd.DataFrame()

    except Exception as e:
        logger.error(f"获取北向资金失败: {e}")
        return pd.DataFrame()


def demo_8_financial_data(stock_code: str = "300033"):
    """演示8: 财务数据查询"""
    print_section(f"8. 财务数据查询 ({stock_code})")

    try:
        print("📊 获取核心财务指标...")
        df = adata.stock.finance.get_core_index(stock_code=stock_code)

        if not df.empty:
            print_summary(df, "财务数据")

            # 最新报告期数据
            print(f"\n最新报告期数据:")
            latest = df.iloc[0]
            print(f"  报告期: {latest['report_date']}")
            print(f"  基本每股收益: {latest.get('basic_eps', 'N/A')}")
            print(f"  净资产收益率: {latest.get('roe_wtd', 'N/A')}")
            print(f"  毛利率: {latest.get('gross_margin', 'N/A')}%")
            print(f"  资产负债率: {latest.get('asset_liab_ratio', 'N/A')}%")

            # 保存
            save_data(df, f"finance_{stock_code}.csv")

            return df
        else:
            print("⚠️  无财务数据")
            return pd.DataFrame()

    except Exception as e:
        logger.error(f"获取财务数据失败: {e}")
        return pd.DataFrame()


def demo_9_hot_stocks():
    """演示9: 热门股票查询"""
    print_section("9. 热门股票查询")

    try:
        # 东方财富人气榜
        print("🔥 东方财富人气榜 TOP10...")
        df_east = adata.sentiment.hot.pop_rank_100_east()
        if not df_east.empty:
            print(df_east.head(10))
            save_data(df_east, "hot_stocks_east.csv")

        # 同花顺热股
        print("\n🔥 同花顺热股 TOP10...")
        df_ths = adata.sentiment.hot.hot_rank_100_ths()
        if not df_ths.empty:
            print(df_ths.head(10))
            save_data(df_ths, "hot_stocks_ths.csv")

        return {
            'east': df_east,
            'ths': df_ths
        }

    except Exception as e:
        logger.error(f"获取热门股票失败: {e}")
        return {}


def demo_10_tools_usage():
    """演示10: 使用工具类"""
    if not TOOLS_AVAILABLE:
        print("\n⚠️  工具类不可用，跳过此演示")
        return

    print_section("10. 工具类使用演示")

    try:
        # 使用快速配置
        print("🚀 使用快速配置...")
        tools = AdataTools(config=Presets.fast())

        # 获取股票信息（带缓存）
        print("\n📋 获取股票信息（带缓存）...")
        info = tools.get_stock_info('600519')
        print(f"  行业: {info.get('industry', 'N/A')}")

        # 缓存管理
        print("\n💾 缓存信息:")
        cache_info = tools.cache_manager.get_cache_info()
        print(f"  缓存目录: {cache_info['cache_dir']}")
        print(f"  缓存文件数: {cache_info['total_files']}")
        print(f"  缓存大小: {cache_info['total_size_mb']} MB")

        # 批量下载演示
        print("\n📥 批量下载演示（前3只股票）...")
        codes = ['600519', '000001', '000002']
        market_data = tools.batch_download_market(
            stock_codes=codes,
            start_date='2024-01-01'
        )

        print(f"  成功下载: {len(market_data)} 只股票")

    except Exception as e:
        logger.error(f"工具类演示失败: {e}")


def demo_11_index_data():
    """演示11: 指数数据"""
    print_section("11. 指数数据查询")

    try:
        # 获取指数列表
        print("📊 获取所有指数...")
        all_indexes = adata.stock.info.all_index_code()
        print(f"✅ 共 {len(all_indexes)} 个指数")

        # 获取上证指数行情
        print("\n📈 获取上证指数行情...")
        df = adata.stock.market.get_market_index(
            index_code='000001',  # 上证指数
            start_date='2024-01-01'
        )

        if not df.empty:
            print_summary(df, "上证指数")
            print(f"\n最新5个交易日:")
            print(df.tail(5)[['trade_date', 'close', 'volume']])
            save_data(df, "index_000001.csv")

        return df

    except Exception as e:
        logger.error(f"获取指数数据失败: {e}")
        return pd.DataFrame()


# ============ 主函数 ============
def main(demo: Optional[str] = None):
    """
    主函数

    Args:
        demo: 要运行的演示编号，如 '1', '2', 'all'。不指定则运行全部演示
    """
    print("""
╔════════════════════════════════════════════════════════════╗
║           Adata 库功能演示脚本                          ║
║   跨平台A股数据获取工具 (macOS/Linux/Windows)          ║
╚════════════════════════════════════════════════════════════╝
    """)

    start_time = time.time()

    # 演示映射
    demos = {
        '1': ('股票列表查询', demo_1_stock_list),
        '2': ('个股详细信息', lambda: demo_2_stock_info('000001')),
        '3': ('行情数据获取', lambda: demo_3_market_data('600519')),
        '4': ('实时行情查询', lambda: demo_4_realtime_quotes(['600519', '000001'])),
        '5': ('概念板块分析', demo_5_concept_analysis),
        '6': ('资金流向分析', lambda: demo_6_capital_flow('000001')),
        '7': ('北向资金分析', demo_7_north_capital),
        '8': ('财务数据查询', lambda: demo_8_financial_data('300033')),
        '9': ('热门股票查询', demo_9_hot_stocks),
        '10': ('工具类使用', demo_10_tools_usage),
        '11': ('指数数据查询', demo_11_index_data),
    }

    if demo == 'all' or demo is None:
        # 运行所有演示
        for num, (name, func) in demos.items():
            try:
                func()
                time.sleep(0.5)  # 控制请求频率
            except KeyboardInterrupt:
                print("\n\n⚠️  用户中断")
                break
            except Exception as e:
                logger.error(f"演示 {num} 失败: {e}")
    elif demo in demos:
        # 运行指定演示
        name, func = demos[demo]
        print(f"运行演示 {demo}: {name}")
        func()
    else:
        print(f"⚠️  未知的演示编号: {demo}")
        print(f"可用的演示: {', '.join(demos.keys())}")

    # 统计
    elapsed = time.time() - start_time
    print(f"\n✅ 演示完成！耗时: {elapsed:.2f} 秒")
    print(f"💾 数据已保存到 ./output/ 目录")


if __name__ == "__main__":
    import sys

    # 检查依赖
    try:
        import adata
        print(f"✅ adata 库已安装 (版本: {adata.__version__ if hasattr(adata, '__version__') else 'unknown'})")
    except ImportError:
        print("❌ 请先安装 adata: pip install adata")
        sys.exit(1)

    # 解析命令行参数
    demo = sys.argv[1] if len(sys.argv) > 1 else None

    # 运行演示
    try:
        main(demo)
    except KeyboardInterrupt:
        print("\n\n👋 再见！")
    except Exception as e:
        logger.error(f"程序异常: {e}")
        sys.exit(1)
