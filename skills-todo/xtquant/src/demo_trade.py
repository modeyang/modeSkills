# coding:utf-8
import time
import random
from xtquant.xttrader import XtQuantTrader, XtQuantTraderCallback
from xtquant.xttype import StockAccount
from xtquant import xtconstant
import config

class MyCallback(XtQuantTraderCallback):
    def on_disconnected(self):
        print(">> 连接断开")

    def on_stock_order(self, order):
        print(f">> 委托回报: {order.stock_code} {order.order_status} {order.order_sysid}")

    def on_stock_trade(self, trade):
        print(f">> 成交回报: {trade.stock_code} 价格:{trade.traded_price} 数量:{trade.traded_volume}")

    def on_order_error(self, order_error):
        print(f">> 委托错误: {order_error.error_msg}")

    def on_cancel_error(self, cancel_error):
        print(f">> 撤单错误: {cancel_error.error_msg}")

def main():
    print("正在初始化 XtQuantTrader...")
    # 创建 API 实例
    xt_trader = XtQuantTrader(config.USERDATA_PATH, config.SESSION_ID)
    
    # 创建账号对象
    if config.ACCOUNT_TYPE == 'CREDIT':
        acc = StockAccount(config.ACCOUNT_ID, xtconstant.CREDIT_ACCOUNT)
    elif config.ACCOUNT_TYPE == 'FUTURE':
        acc = StockAccount(config.ACCOUNT_ID, xtconstant.FUTURE_ACCOUNT)
    else:
        acc = StockAccount(config.ACCOUNT_ID)

    # 注册回调
    callback = MyCallback()
    xt_trader.register_callback(callback)

    # 启动交易线程
    xt_trader.start()

    # 建立连接
    connect_res = xt_trader.connect()
    if connect_res != 0:
        print("连接失败，请检查 MiniQMT 是否启动且路径配置正确。")
        return
    print("连接成功。")

    # 订阅账号
    sub_res = xt_trader.subscribe(acc)
    if sub_res != 0:
        print("账号订阅失败。")
        return
    print(f"账号 {config.ACCOUNT_ID} 订阅成功。")

    # 查询资产
    asset = xt_trader.query_stock_asset(acc)
    if asset:
        print(f"当前可用资金: {asset.cash}")
        print(f"总资产: {asset.total_asset}")
    
    # 示例下单 (注意：请在实盘前确认逻辑)
    # print("正在发送示例委托...")
    # order_id = xt_trader.order_stock(
    #     acc, 
    #     '600000.SH', 
    #     xtconstant.STOCK_BUY, 
    #     100, 
    #     xtconstant.FIX_PRICE, 
    #     10.5, 
    #     'demo_strategy', 
    #     'test_order'
    # )
    # print(f"下单完成，订单ID: {order_id}")

    # 保持程序运行以接收回调
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("程序停止。")

if __name__ == "__main__":
    main()
