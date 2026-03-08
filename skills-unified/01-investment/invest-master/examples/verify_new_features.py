import sys
import os
from pathlib import Path

# Add src to path (from examples/ to root)
sys.path.append(str(Path(__file__).parent.parent))

from src.client import JvQuantClient

def verify_new_features():
    print("="*50)
    print("🔍 Verifying New Data Features")
    print("="*50)
    
    try:
        client = JvQuantClient()
        print("✅ Client initialized")
        
        # 1. Test Stock Info
        print("\n[Testing Stock Info]")
        info = client.data.get_stock_info("600519")
        print(f"✅ Stock Info: {info}")

        # 2. Test Level Queue (Thousand-level)
        print("\n[Testing Level Queue]")
        try:
            l2_queue = client.data.get_level_queue("600519")
            print(f"✅ Level Queue: {l2_queue}")
        except Exception as e:
            print(f"⚠️ Level Queue query failed (Might require L2 permission): {e}")

        # 3. Test Order Book
        print("\n[Testing Order Book]")
        try:
            ob = client.data.get_order_book("000001", 0)
            print(f"✅ Order Book: {ob}")
        except Exception as e:
            print(f"⚠️ Order Book query failed (Might require L2 permission): {e}")

    except Exception as e:
        print(f"❌ Verification failed: {e}")

    print("\n" + "="*50)

if __name__ == "__main__":
    verify_new_features()
