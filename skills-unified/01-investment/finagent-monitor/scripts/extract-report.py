#!/usr/bin/env python3
"""Extract formatted summary from FinAgent report for push notification."""
import sys
import re

def extract_report(filepath, max_signals=3):
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    lines = content.split('\n')
    signals = []
    sectors = []
    current_signal = None
    in_sector = False
    in_portfolio = False
    portfolio = []

    for line in lines:
        # Parse signal blocks
        m = re.match(r'^## (\d+)\. alpha_candidate \| 客观分 ([\d.]+) \| (\w+)', line)
        if m:
            if current_signal:
                signals.append(current_signal)
            if len(signals) >= max_signals:
                current_signal = None
                continue
            sentiment_map = {'bullish': '🟢 看多', 'bearish': '🔴 看空', 'neutral': '⚪ 中性'}
            current_signal = {
                'num': m.group(1),
                'score': m.group(2),
                'sentiment': sentiment_map.get(m.group(3), m.group(3)),
                'author': '',
                'sector': '',
                'stock': '',
                'theme': '',
                'point': '',
                'action': '',
                'link': ''
            }
            continue

        if current_signal:
            if line.startswith('- 作者:'):
                current_signal['author'] = line.replace('- 作者:', '').strip()
            elif line.startswith('- 板块:'):
                v = line.replace('- 板块:', '').strip()
                if v != 'n/a':
                    current_signal['sector'] = v
            elif line.startswith('- 个股:'):
                v = line.replace('- 个股:', '').strip()
                if v != 'n/a':
                    current_signal['stock'] = v
            elif line.startswith('- 主题:'):
                v = line.replace('- 主题:', '').strip()
                if v != 'n/a':
                    current_signal['theme'] = v
            elif line.startswith('- 要点:'):
                current_signal['point'] = line.replace('- 要点:', '').strip()[:250]
            elif line.startswith('- 动作建议:'):
                current_signal['action'] = line.replace('- 动作建议:', '').strip()
            elif line.startswith('- 原文:'):
                current_signal['link'] = line.replace('- 原文:', '').strip()
            elif re.match(r'^## \d+\.', line):
                # Next signal block started
                if len(signals) < max_signals:
                    signals.append(current_signal)
                current_signal = None

        # Parse sector section
        if line == '## 板块影响':
            in_sector = True
            continue
        if in_sector:
            if line.startswith('## '):
                in_sector = False
            elif line.startswith('- ['):
                sectors.append(line)

        # Parse portfolio section
        if line == '## 我的组合映射':
            in_portfolio = True
            continue
        if in_portfolio:
            if line.startswith('## '):
                in_portfolio = False
            elif line.startswith('- [') and len(portfolio) < 5:
                portfolio.append(line)

    # Don't forget last signal
    if current_signal and len(signals) < max_signals:
        signals.append(current_signal)

    # Build output
    parts = []

    # Signals section
    if signals:
        parts.append("--- 高影响信号 ---")
        for s in signals:
            block = f"\n### {s['num']}. {s['sentiment']} | 客观分 {s['score']}"
            block += f"\n👤 {s['author']}"
            if s['sector']:
                block += f"\n📈 板块：{s['sector']}"
            if s['stock']:
                block += f"\n🎯 个股：{s['stock']}"
            if s['theme']:
                block += f"\n🏷 主题：{s['theme']}"
            if s['point']:
                block += f"\n💡 {s['point']}"
            if s['action']:
                block += f"\n📋 {s['action']}"
            if s['link']:
                block += f"\n🔗 {s['link']}"
            parts.append(block)

    # Sectors section
    if sectors:
        parts.append("\n--- 板块热度 ---")
        parts.append('\n'.join(sectors))

    # Portfolio section
    if portfolio:
        parts.append("\n--- 组合映射 Top5 ---")
        parts.append('\n'.join(portfolio))

    return '\n'.join(parts)

if __name__ == '__main__':
    filepath = sys.argv[1]
    max_signals = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    print(extract_report(filepath, max_signals))
