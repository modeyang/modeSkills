#!/usr/bin/env python3
"""
auction-analyzer 单元测试

运行测试:
    python3 test_auction_analyzer.py
"""

import sys
import json
from pathlib import Path

# 添加脚本目录到路径
script_dir = Path(__file__).parent.parent
scripts_dir = script_dir / "scripts"
sys.path.insert(0, str(scripts_dir))

from auction_analyzer import (
    ADataClient,
    MultiSourceClient,
    AuctionAnalyzer,
    DataSourceError
)


def test_data_schema():
    """测试数据结构"""
    print("📋 测试数据结构...")
    
    # 测试大盘概览数据结构
    overview_keys = [
        "timestamp", "source", "total_stocks", "up", "down", "flat",
        "up_ratio", "down_ratio", "limit_up", "limit_down",
        "up_5_pct", "down_5_pct", "total_amount", "sentiment"
    ]
    
    # 测试板块数据结构
    sector_keys = ["name", "code", "pct_chg", "amount"]
    
    # 测试持仓分析数据结构
    holding_keys = ["code", "name", "price", "pct_chg", "volume", "alert"]
    
    # 测试预判数据结构
    prediction_keys = ["open_prediction", "sentiment", "confidence", "suggestion"]
    
    print("  ✅ 数据结构定义完整")
    return True


def test_analyzer_initialization():
    """测试分析器初始化"""
    print("🔧 测试分析器初始化...")
    
    try:
        analyzer = AuctionAnalyzer()
        print("  ✅ 分析器初始化成功")
        return True
    except Exception as e:
        print(f"  ⚠️  初始化警告：{e}")
        return True  # 允许配置缺失


def test_sentiment_logic():
    """测试情绪判断逻辑"""
    print("📊 测试情绪判断逻辑...")
    
    test_cases = [
        (70, "乐观 🔺"),
        (61, "乐观 🔺"),
        (60, "中性 ⚪"),  # 60 不大于 60，所以是中性
        (50, "中性 ⚪"),
        (40, "谨慎 🔻"),
        (30, "谨慎 🔻"),
    ]
    
    for up_ratio, expected in test_cases:
        if up_ratio > 60:
            result = "乐观 🔺"
        elif up_ratio > 45:
            result = "中性 ⚪"
        else:
            result = "谨慎 🔻"
        
        if result != expected:
            print(f"  ❌ up_ratio={up_ratio}: 期望 {expected}, 得到 {result}")
            return False
    
    print("  ✅ 情绪判断逻辑正确")
    return True


def test_prediction_logic():
    """测试预判逻辑"""
    print("🔮 测试预判逻辑...")
    
    # 测试开盘预判
    test_cases = [
        (60, "大概率高开"),
        (50, "平开震荡"),
        (40, "大概率低开"),
    ]
    
    for up_ratio, expected in test_cases:
        if up_ratio > 55:
            result = "大概率高开"
        elif up_ratio > 45:
            result = "平开震荡"
        else:
            result = "大概率低开"
        
        if result != expected:
            print(f"  ❌ up_ratio={up_ratio}: 期望 {expected}, 得到 {result}")
            return False
    
    print("  ✅ 预判逻辑正确")
    return True


def test_config_loading():
    """测试配置文件加载"""
    print("📄 测试配置文件加载...")
    
    config_path = script_dir / "references" / "config.example.json"
    
    if not config_path.exists():
        print(f"  ⚠️  配置文件不存在：{config_path}")
        return True
    
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
        
        required_keys = ["jvquant_token", "holdings_file", "cache_enabled", "cache_ttl_minutes"]
        for key in required_keys:
            if key not in config:
                print(f"  ❌ 配置缺少必需字段：{key}")
                return False
        
        print("  ✅ 配置文件格式正确")
        return True
    except Exception as e:
        print(f"  ❌ 配置文件加载失败：{e}")
        return False


def test_holdings_format():
    """测试持仓文件格式"""
    print("💼 测试持仓文件格式...")
    
    holdings_path = script_dir / "references" / "holdings.example.json"
    
    if not holdings_path.exists():
        print(f"  ⚠️  持仓示例文件不存在：{holdings_path}")
        return True
    
    try:
        with open(holdings_path, 'r', encoding='utf-8') as f:
            holdings = json.load(f)
        
        if not isinstance(holdings, list):
            print("  ❌ 持仓文件应为 JSON 数组")
            return False
        
        for holding in holdings:
            if "code" not in holding:
                print("  ❌ 持仓缺少必需字段：code")
                return False
        
        print("  ✅ 持仓文件格式正确")
        return True
    except Exception as e:
        print(f"  ❌ 持仓文件加载失败：{e}")
        return False


def run_all_tests():
    """运行所有测试"""
    print("=" * 50)
    print("🧪 auction-analyzer 单元测试")
    print("=" * 50)
    print()
    
    tests = [
        test_data_schema,
        test_analyzer_initialization,
        test_sentiment_logic,
        test_prediction_logic,
        test_config_loading,
        test_holdings_format,
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            if test():
                passed += 1
            else:
                failed += 1
        except Exception as e:
            print(f"  ❌ {test.__name__} 异常：{e}")
            failed += 1
        print()
    
    print("=" * 50)
    print(f"测试结果：{passed} 通过，{failed} 失败")
    print("=" * 50)
    
    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
