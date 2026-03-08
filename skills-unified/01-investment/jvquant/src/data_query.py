import jvQuant
import logging
import sys
from .config import get_token, LOG_LEVEL_STR

# 配置日志
logging.basicConfig(level=getattr(logging, LOG_LEVEL_STR), format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def query_basic_info(client):
    """基础信息查询示例"""
    logger.info("正在查询可转债基本信息...")
    resp = client.bond()
    print(f"可转债信息: {resp}")

    logger.info("正在查询申万行业分类...")
    resp = client.industry()
    print(f"行业分类: {resp}")

def query_order_book(client, code="600519"):
    """盘口与委托队列查询示例"""
    logger.info(f"查询 {code} Level2 千档盘口...")
    resp = client.level_queue(code)
    print(f"千档盘口: {resp}")

    logger.info(f"查询 {code} 逐笔委托队列 (最新)...")
    resp = client.order_book(code, 0)
    print(f"最新委托队列: {resp}")

def query_history(client, code="600519", date="2023-01-01"):
    """历史分时与K线查询示例"""
    logger.info(f"查询 {code} 在 {date} 的分时数据...")
    # 注意：minute 接口参数定义可能随版本变化，此处参考文档
    resp = client.minute(code, date, 2)
    print(f"分时数据: {resp}")

    logger.info(f"查询 {code} K线数据 (日K, 不复权)...")
    # code, type(stock/index), adjust(不复权/前复权/后复权), period(day/week/month), ?
    resp = client.kline(code, "stock", "不复权", "day", 2)
    print(f"K线数据: {resp}")

def semantic_search(client, query_str):
    """智能语义查询示例"""
    logger.info(f"执行语义查询: {query_str}")
    # query_str, page, sort_type, format?
    # 文档示例: client.query("...", 1, 0, "INDUSTRY")
    try:
        resp = client.query(query_str, 1, 0, "QRR")
        print(f"查询结果: {resp}")
    except Exception as e:
        logger.error(f"语义查询失败: {e}")

def main():
    try:
        token = get_token()
    except ValueError as e:
        logger.error(e)
        sys.exit(1)

    log_level = getattr(logging, LOG_LEVEL_STR)
    
    try:
        sql = jvQuant.sql_client
        client = sql.Construct(token, log_level)
        
        # 运行示例
        print("--- 基础信息查询 ---")
        query_basic_info(client)
        
        print("\n--- 盘口查询 ---")
        query_order_book(client)
        
        print("\n--- 历史数据查询 ---")
        query_history(client)
        
        print("\n--- 语义查询 ---")
        semantic_search(client, "市值大于2000亿，市盈率小于20")

    except Exception as e:
        logger.error(f"发生错误: {e}")

if __name__ == "__main__":
    main()
