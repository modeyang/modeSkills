import sys
import os
from pathlib import Path

# Add src to path
sys.path.append(str(Path(__file__).parent.parent))

from src.client import JvQuantClient

def test_advanced_queries():
    print("="*50)
    print("🔍 Testing Advanced Semantic Queries")
    print("="*50)
    
    client = JvQuantClient()
    
    queries = [
        # 1. 板块/行业资金流向
        "今日行业主力净流入排名",
        "概念板块涨幅排名",
        
        # 2. 个股异动
        "今日涨速排名",
        "量比大于3的股票",
        "主力大单买入",
        
        # 3. 技术形态
        "MACD金叉的股票",
        "RSI低于20的股票",
        "均线多头排列"
    ]
    
    for q in queries:
        print(f"\n[Query]: {q}")
        try:
            # page 1, sort 0, format 'QRR'
            res = client.data.query(q)
            if res and isinstance(res, dict) and res.get('data'):
                print(f"✅ Result found ({len(res['data'])} items)")
                # Print first item to see fields
                if len(res['data']) > 0:
                    print(f"   Sample: {res['data'][0]}")
            else:
                print(f"⚠️ No structured data returned: {res}")
        except Exception as e:
            print(f"❌ Query failed: {e}")

if __name__ == "__main__":
    test_advanced_queries()
