# coding:utf-8
import pandas as pd
from xtquant import xtdata

def demo_basic_info():
    """展示基础信息获取"""
    print("\n=== 基础信息演示 ===")
    
    # 1. 获取板块成分股
    sector = "沪深300"
    stock_list = xtdata.get_stock_list_in_sector(sector)
    print(f"板块 [{sector}] 包含 {len(stock_list)} 只股票，前5只: {stock_list[:5]}")
    
    # 2. 获取个股详情
    code = "000001.SZ"
    detail = xtdata.get_instrument_detail(code)
    if detail:
        print(f"股票 [{code}] 详情: 名称={detail['InstrumentName']}, 上市日={detail['OpenDate']}")
    
    # 3. 获取交易日历
    xtdata.download_holiday_data() # 确保有数据
    calendar = xtdata.get_trading_calendar("SH", start_time="20240101", end_time="20240110")
    print(f"2024年初上海市场交易日: {calendar}")

def demo_market_data():
    """展示行情数据获取"""
    print("\n=== 行情数据演示 ===")
    
    code = "600519.SH" # 贵州茅台
    
    # 1. 下载数据 (必须先下载才能获取历史数据)
    print(f"正在下载 {code} 日线数据...")
    xtdata.download_history_data(code, period='1d', start_time='20230101', end_time='20231231')
    
    # 2. 获取日线数据
    print(f"获取 {code} 日线数据...")
    data = xtdata.get_market_data_ex(
        field_list=[], 
        stock_list=[code], 
        period='1d', 
        start_time='20230101', 
        end_time='20231231',
        dividend_type='front' # 前复权
    )
    
    if code in data:
        df = data[code]
        print(f"获取成功，数据形状: {df.shape}")
        print(df.head())
        
        # 计算简单的均线
        df['MA5'] = df['close'].rolling(window=5).mean()
        print("\n计算MA5后最后5行:")
        print(df[['close', 'MA5']].tail())

def main():
    try:
        demo_basic_info()
        demo_market_data()
    except Exception as e:
        print(f"发生错误: {e}")

if __name__ == "__main__":
    main()
