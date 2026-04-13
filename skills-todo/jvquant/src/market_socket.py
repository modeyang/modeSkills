import jvQuant
import logging
import sys
import time
from .config import get_token, LOG_LEVEL_STR

# 配置日志
logging.basicConfig(level=getattr(logging, LOG_LEVEL_STR), format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def log_handle(log: str):
    """自定义日志处理函数"""
    logger.info(f"[SDK Log] {log}")

def data_handle(data: str):
    """自定义原始行情处理函数"""
    logger.debug(f"[Raw Data] {data}")

def ab_lv1_handle(lv1: jvQuant.websocket_client.parse.AbLv1):
    """自定义Level1行情处理函数"""
    print(f"[Level 1] {lv1.get_map()}")

def ab_lv2_handle(lv2: jvQuant.websocket_client.parse.AbLv2):
    """自定义Level2行情处理函数"""
    print(f"[Level 2] {lv2.get_map()}")

def ab_lv10_handle(lv10: jvQuant.websocket_client.parse.AbLv10):
    """自定义十档行情处理函数"""
    print(f"[Level 10] {lv10.get_map()}")

def main():
    try:
        token = get_token()
    except ValueError as e:
        logger.error(e)
        sys.exit(1)

    market = "ab" # 沪深市场: ab, 美股: us, 港股: hk
    log_level = getattr(logging, LOG_LEVEL_STR)

    logger.info(f"Starting WebSocket client for market: {market}")

    try:
        ws = jvQuant.websocket_client
        
        # 注册回调
        wsclient = ws.Construct(
            market=market,
            token=token,
            log_level=log_level,
            log_handle=log_handle,
            data_handle=data_handle,
            ab_lv1_handle=ab_lv1_handle,
            ab_lv2_handle=ab_lv2_handle,
            ab_lv10_handle=ab_lv10_handle
        )

        # 示例订阅代码
        # 600519: 贵州茅台 (SH)
        # 000001: 平安银行 (SZ)
        # i000001: 上证指数
        codes = ["600519", "000001", "i000001"]
        
        logger.info(f"Subscribing to Level 1 for: {codes}")
        wsclient.add_lv1(codes)
        
        logger.info(f"Subscribing to Level 2 for: {codes}")
        wsclient.add_lv2(codes)
        
        logger.info(f"Subscribing to Level 10 for: {codes}")
        wsclient.add_lv10(codes)

        logger.info("Listening for data... (Press Ctrl+C to stop)")
        
        # 保持运行
        wsclient.thread_join()

    except KeyboardInterrupt:
        logger.info("Stopping client...")
    except Exception as e:
        logger.error(f"An error occurred: {e}")

if __name__ == "__main__":
    main()
