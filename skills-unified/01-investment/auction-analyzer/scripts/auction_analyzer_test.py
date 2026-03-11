#!/usr/bin/env python3
"""
A 股集合竞价分析器 - 测试版 (使用腾讯 API)

测试数据源：腾讯财经 API
"""

import sys
import json
import requests
from datetime import datetime
from typing import Dict, List, Any


def parse_tencent_quote(line: str) -> Dict[str, Any]:
    """解析腾讯行情数据"""
    if not line.startswith('v_'):
        return {}
    
    # 移除分号和引号
    content = line.strip().rstrip(';').split('="')[1].strip('"')
    parts = content.split('~')
    
    if len(parts) < 30:
        return {}
    
    return {
        'type': parts[0],
        'name': parts[1],
        'code': parts[2],
        'price': float(parts[3]) if parts[3] else 0,
        'close': float(parts[4]) if parts[4] else 0,
        'open': float(parts[5]) if parts[5] else 0,
        'volume': int(parts[6]) if parts[6] else 0,
        'pct_chg': float(parts[9]) if parts[9] else 0,
        'high': float(parts[33]) if len(parts) > 33 and parts[33] else 0,
        'low': float(parts[34]) if len(parts) > 34 and parts[34] else 0,
        'amount': float(parts[36]) if len(parts) > 36 and parts[36] else 0,
    }


def get_market_overview() -> Dict[str, Any]:
    """获取大盘概览 - 使用腾讯 API"""
    
    # 获取主要指数
    codes = [
        'sh000001',  # 上证指数
        'sz399001',  # 深证成指
        'sz399006',  # 创业板指
        'sh000016',  # 上证 50
        'sh000300',  # 沪深 300
    ]
    
    indices = []
    for code in codes:
        try:
            url = f'http://qt.gtimg.cn/q={code}'
            headers = {
                'User-Agent': 'Mozilla/5.0',
                'Referer': 'http://stockapp.finance.qq.com/'
            }
            resp = requests.get(url, headers=headers, timeout=5)
            for line in resp.text.strip().split('\n'):
                if line:
                    data = parse_tencent_quote(line)
                    if data:
                        indices.append(data)
        except Exception as e:
            print(f"⚠️  获取 {code} 失败：{e}", file=sys.stderr)
    
    # 获取部分个股用于涨跌统计 (测试用，仅获取部分)
    # 实际应该获取全市场数据
    sample_codes = [
        'sh600000', 'sh600004', 'sh600006', 'sh600007', 'sh600008',
        'sh600009', 'sh600010', 'sh600011', 'sh600015', 'sh600016',
        'sz000001', 'sz000002', 'sz000004', 'sz000005', 'sz000006',
        'sz000007', 'sz000008', 'sz000009', 'sz000010', 'sz000011',
        'sh600018', 'sh600019', 'sh600020', 'sh600021', 'sh600022',
        'sh600023', 'sh600025', 'sh600026', 'sh600027', 'sh600028',
    ]
    
    stocks = []
    headers = {
        'User-Agent': 'Mozilla/5.0',
        'Referer': 'http://stockapp.finance.qq.com/'
    }
    for code in sample_codes:
        try:
            url = f'http://qt.gtimg.cn/q={code}'
            resp = requests.get(url, headers=headers, timeout=5)
            for line in resp.text.strip().split('\n'):
                if line:
                    data = parse_tencent_quote(line)
                    if data and data.get('price', 0) > 0:
                        stocks.append(data)
        except Exception as e:
            print(f"⚠️  获取 {code} 失败", file=sys.stderr)
    
    # 计算涨跌分布
    total = len(stocks)
    up = len([s for s in stocks if s.get('pct_chg', 0) > 0])
    down = len([s for s in stocks if s.get('pct_chg', 0) < 0])
    flat = total - up - down
    
    limit_up = len([s for s in stocks if s.get('pct_chg', 0) >= 9.8])
    limit_down = len([s for s in stocks if s.get('pct_chg', 0) <= -9.8])
    up_5 = len([s for s in stocks if s.get('pct_chg', 0) >= 5])
    down_5 = len([s for s in stocks if s.get('pct_chg', 0) <= -5])
    
    return {
        'timestamp': datetime.now().isoformat(),
        'source': '腾讯财经',
        'indices': indices,
        'total_stocks': total,
        'up': up,
        'down': down,
        'flat': flat,
        'up_ratio': round(up / total * 100, 1) if total > 0 else 0,
        'down_ratio': round(down / total * 100, 1) if total > 0 else 0,
        'limit_up': limit_up,
        'limit_down': limit_down,
        'up_5_pct': up_5,
        'down_5_pct': down_5,
        'stocks': stocks
    }


def get_sector_data() -> Dict[str, Any]:
    """获取板块数据 - 模拟数据用于测试"""
    
    # 模拟板块数据 (实际应从 API 获取)
    sectors = [
        {'name': '半导体', 'pct_chg': 3.2, 'amount': 520000000},
        {'name': '人工智能', 'pct_chg': 2.8, 'amount': 380000000},
        {'name': '新能源', 'pct_chg': 2.1, 'amount': 210000000},
        {'name': '医药生物', 'pct_chg': 1.5, 'amount': 150000000},
        {'name': '消费电子', 'pct_chg': 1.2, 'amount': 80000000},
        {'name': '银行', 'pct_chg': -1.8, 'amount': 230000000},
        {'name': '房地产', 'pct_chg': -1.5, 'amount': 180000000},
        {'name': '煤炭', 'pct_chg': -1.2, 'amount': 120000000},
    ]
    
    sectors_sorted_up = sorted(sectors, key=lambda x: x['pct_chg'], reverse=True)
    sectors_sorted_down = sorted(sectors, key=lambda x: x['pct_chg'])
    
    return {
        'timestamp': datetime.now().isoformat(),
        'source': '模拟数据',
        'sectors': sectors_sorted_up,
        'sectors_down': sectors_sorted_down,
    }


def analyze_sentiment(up_ratio: float) -> str:
    """判断市场情绪"""
    if up_ratio > 60:
        return "乐观 🔺"
    elif up_ratio > 45:
        return "中性 ⚪"
    else:
        return "谨慎 🔻"


def generate_prediction(overview: Dict) -> Dict[str, Any]:
    """生成走势预判"""
    up_ratio = overview.get('up_ratio', 0)
    
    if up_ratio > 55:
        open_prediction = "大概率高开"
    elif up_ratio > 45:
        open_prediction = "平开震荡"
    else:
        open_prediction = "大概率低开"
    
    sentiment = analyze_sentiment(up_ratio)
    
    if up_ratio > 60:
        suggestion = "✅ 持仓待涨，主线板块可适度加仓"
    elif up_ratio > 50:
        suggestion = "⚪ 观望为主，等待方向明确"
    else:
        suggestion = "🔻 控制仓位，避免盲目抄底"
    
    confidence = "高" if up_ratio > 65 or up_ratio < 35 else "中" if up_ratio > 50 or up_ratio < 50 else "低"
    
    return {
        'open_prediction': open_prediction,
        'sentiment': sentiment,
        'confidence': confidence,
        'suggestion': suggestion
    }


def format_report(overview: Dict, sectors: Dict, prediction: Dict) -> str:
    """格式化输出报告"""
    lines = []
    
    lines.append("=" * 50)
    lines.append("📊 A 股集合竞价分析报告 (测试版)")
    lines.append(f"时间：{overview.get('timestamp', 'N/A')[:16]}")
    lines.append(f"数据源：{overview.get('source', 'N/A')}")
    lines.append("=" * 50)
    lines.append("")
    
    # 主要指数
    lines.append("【主要指数】")
    lines.append("-" * 40)
    for idx in overview.get('indices', []):
        lines.append(f"  {idx.get('name', 'N/A')}: {idx.get('price', 0):.2f} ({idx.get('pct_chg', 0):+.2f}%)")
    lines.append("")
    
    # 大盘概览
    lines.append("【大盘竞价概览】")
    lines.append("-" * 40)
    lines.append(f"涨跌分布 (样本 {overview.get('total_stocks', 0)} 只):")
    lines.append(f"  🔴 上涨：{overview.get('up', 0)}家 ({overview.get('up_ratio', 0)}%)")
    lines.append(f"  🟢 下跌：{overview.get('down', 0)}家 ({overview.get('down_ratio', 0)}%)")
    lines.append(f"  ⚪ 平盘：{overview.get('flat', 0)}家")
    lines.append("")
    lines.append(f"涨跌幅分布:")
    lines.append(f"  涨停：{overview.get('limit_up', 0)}家  |  跌停：{overview.get('limit_down', 0)}家")
    lines.append(f"  +5% 以上：{overview.get('up_5_pct', 0)}家  |  -5% 以下：{overview.get('down_5_pct', 0)}家")
    lines.append("")
    lines.append(f"市场情绪：{analyze_sentiment(overview.get('up_ratio', 0))}")
    lines.append("")
    
    # 板块排行
    lines.append("【行业板块竞价排行】")
    lines.append("-" * 40)
    top_sectors = sectors.get('sectors', [])
    if top_sectors:
        lines.append("🔺 领涨 TOP5:")
        for i, sec in enumerate(top_sectors[:5], 1):
            lines.append(f"  {i}. {sec.get('name', 'N/A')} ({sec.get('pct_chg', 0):+.2f}%)")
        lines.append("")
        lines.append("🔻 领跌 TOP5:")
        bottom_sectors = sectors.get('sectors_down', [])
        for i, sec in enumerate(bottom_sectors[:5], 1):
            lines.append(f"  {i}. {sec.get('name', 'N/A')} ({sec.get('pct_chg', 0):+.2f}%)")
    lines.append("")
    
    # 走势预判
    lines.append("【当天走势预判】")
    lines.append("-" * 40)
    lines.append(f"开盘预判：{prediction.get('open_prediction', 'N/A')}")
    lines.append(f"市场情绪：{prediction.get('sentiment', 'N/A')}")
    lines.append(f"置信度：{prediction.get('confidence', 'N/A')}")
    lines.append("")
    lines.append(f"操作建议：{prediction.get('suggestion', 'N/A')}")
    lines.append("")
    lines.append("=" * 50)
    lines.append("⚠️  测试版本，数据仅供参考")
    lines.append("=" * 50)
    
    return "\n".join(lines)


def main():
    print("🚀 开始获取集合竞价数据...\n")
    
    try:
        overview = get_market_overview()
        sectors = get_sector_data()
        prediction = generate_prediction(overview)
        
        report = format_report(overview, sectors, prediction)
        print(report)
        
    except Exception as e:
        print(f"❌ 分析失败：{e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
