#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Adata 综合示例脚本
展示 adata 的核心功能，包括股票信息、行情、概念分析、资金流向等
"""

import adata
import pandas as pd
from datetime import datetime, timedelta

print("=" * 80)
print("Adata 综合示例脚本")
print("=" * 80)
print()

# ============================================================================
# 1. 股票基本信息
# ============================================================================
print("1. 股票基本信息")
print("-" * 80)

# 1.1 获取股票列表
print("\n1.1 获取股票列表（前 10 条）")
df_stocks = adata.stock.info.all_code()
print(df_stocks.head(10))

# 1.2 获取股票所属概念
print("\n1.2 获取英维克（002837）所属概念")
df_concepts = adata.stock.info.get_concept_east(stock_code="002837")
print(df_concepts)

# ============================================================================
# 2. 概念板块分析
# ============================================================================
print("\n\n2. 概念板块分析")
print("-" * 80)

# 2.1 获取所有概念列表
print("\n2.1 获取所有概念列表（前 20 条）")
df_all_concepts = adata.stock.info.all_concept_code_east()
print(df_all_concepts.head(20))

# 2.2 获取商业航天概念成分股
print("\n2.2 获取商业航天概念成分股（前 20 条）")
df_constituents = adata.stock.info.concept_constituent_east(concept_code="BK0488")
print(df_constituents.head(20))

# 2.3 获取概念 K 线数据
print("\n2.3 获取商业航天概念最近 10 个交易日 K 线数据")
df_concept_kline = adata.stock.market.get_market_concept_east(
    index_code="BK0488",
    k_type=1
)
print(df_concept_kline.tail(10))

# 2.4 获取概念实时行情
print("\n2.4 获取商业航天概念实时行情")
df_concept_current = adata.stock.market.get_market_concept_current_east(
    index_code="BK0488"
)
print(df_concept_current)

# ============================================================================
# 3. 个股行情分析
# ============================================================================
print("\n\n3. 个股行情分析")
print("-" * 80)

# 3.1 获取个股实时行情
print("\n3.1 获取英维克、寒武纪、中芯国际实时行情")
df_realtime = adata.stock.market.list_market_current(
    stock_codes=['002837.SZ', '688256.SH', '688981.SH']
)
print(df_realtime)

# 3.2 获取个股 K 线数据
print("\n3.2 获取英维克最近 30 个交易日 K 线数据（前复权）")
end_date = datetime.now().strftime("%Y-%m-%d")
start_date = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")

df_kline = adata.stock.market.get_market(
    stock_code='002837',
    start_date=start_date,
    end_date=end_date,
    k_type=1,
    adjust_type=1
)
print(df_kline.tail(30))

# 3.3 获取个股资金流向
print("\n3.3 获取英维克最近 10 个交易日资金流向")
df_capital = adata.stock.market.get_capital_flow(stock_code='002837')
print(df_capital.tail(10))

# ============================================================================
# 4. 概念资金流向分析
# ============================================================================
print("\n\n4. 概念资金流向分析")
print("-" * 80)

# 4.1 获取所有概念近 10 日资金流向
print("\n4.1 获取所有概念近 10 日资金流向（按主力净流入排序，前 20）")
df_concept_flow = adata.stock.market.all_capital_flow_east(days_type=10)
df_concept_flow_sorted = df_concept_flow.sort_values('main_net_inflow', ascending=False)
print(df_concept_flow_sorted.head(20))

# ============================================================================
# 5. 财务数据分析
# ============================================================================
print("\n\n5. 财务数据分析")
print("-" * 80)

# 5.1 获取核心财务数据
print("\n5.1 获取帝科股份（300842）核心财务数据")
df_finance = adata.stock.finance.get_core_index(stock_code='300842')
print(df_finance.head(10))

# ============================================================================
# 6. 舆情数据分析
# ============================================================================
print("\n\n6. 舆情数据分析")
print("-" * 80)

# 6.1 获取热度榜单
print("\n6.1 获取东方财富人气 100 榜（前 20）")
df_hot = adata.stock.market.all_capital_flow_east(days_type=1)
df_hot_sorted = df_hot.sort_values('main_net_inflow', ascending=False)
print(df_hot_sorted.head(20))

# 6.2 获取北向资金流向
print("\n6.2 获取北向资金当前流入行情")
df_north = adata.stock.info.get_concept_east(stock_code="600519")
print(df_north)

# ============================================================================
# 7. 指数数据分析
# ============================================================================
print("\n\n7. 指数数据分析")
print("-" * 80)

# 7.1 获取指数列表
print("\n7.1 获取所有指数列表（前 20 条）")
df_indexes = adata.stock.info.all_index_code()
print(df_indexes.head(20))

# 7.2 获取上证指数 K 线数据
print("\n7.2 获取上证指数最近 30 个交易日 K 线数据")
df_index_kline = adata.stock.market.get_market_index(
    index_code='000001',
    start_date=start_date,
    k_type=1
)
print(df_index_kline.tail(30))

print("\n" + "=" * 80)
print("示例脚本执行完成！")
print("=" * 80)
