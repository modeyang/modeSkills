# coding:utf-8
from xtquant import xtdata
import time

def download_sector_history(sector_name, period='1d', start_time='20230101', end_time=''):
    """
    下载指定板块所有股票的历史数据
    """
    print(f"正在获取板块 [{sector_name}] 成分股...")
    xtdata.download_sector_data() # 确保板块数据最新
    stock_list = xtdata.get_stock_list_in_sector(sector_name)
    
    if not stock_list:
        print(f"板块 [{sector_name}] 为空或不存在")
        return

    print(f"共 {len(stock_list)} 只股票，开始下载 {period} 数据...")
    print(f"时间范围: {start_time} - {end_time or '至今'}")

    # 批量下载
    # 注意：download_history_data 可以接受单个代码，循环调用
    # 也可以在某些版本支持列表（需参考具体文档，保守起见这里用循环，实际应用可测试列表）
    # 根据经验 xtdata.download_history_data 第一参数通常是 stock_code
    
    total = len(stock_list)
    for i, code in enumerate(stock_list):
        xtdata.download_history_data(code, period=period, start_time=start_time, end_time=end_time)
        if (i + 1) % 10 == 0:
            print(f"进度: {i + 1}/{total}")
            
    print("下载完成！")

if __name__ == "__main__":
    # 示例：下载上证50日线数据
    download_sector_history("上证50", period='1d', start_time='20240101')
