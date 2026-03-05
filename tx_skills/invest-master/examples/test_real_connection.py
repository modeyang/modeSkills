import sys
import os
import time
from pathlib import Path

# Add src to path (from examples/ to root)
sys.path.append(str(Path(__file__).parent.parent))

from src.client import JvQuantClient

def test_real_connection():
    print("="*50)
    print("🚀 Testing Real Connection with jvQuant")
    print("="*50)
    
    # 1. Initialize Client (reads from .env)
    try:
        client = JvQuantClient()
        print("✅ Client initialized")
    except Exception as e:
        print(f"❌ Client initialization failed: {e}")
        return

    # 2. Test Data Query
    print("\n[Testing Data Query]")
    try:
        # Simple query for basic info
        info = client.data.get_basic_info()
        if info:
            print(f"✅ Basic Info retrieved: {list(info.keys())}")
        else:
            print("⚠️ Basic Info returned None")
            
        # Try a K-line query (Moutai)
        kline = client.data.get_kline("600519", count=5)
        print(f"✅ K-Line Data (First 5 rows):\n{kline}")
        
    except Exception as e:
        print(f"❌ Data Query failed: {e}")

    # 3. Test Trading Login
    print("\n[Testing Trading Login]")
    try:
        # Attempt login
        login_res = client.trade.login()
        if login_res.get('code') == '0':
            print(f"✅ Login Successful! Ticket: {login_res.get('ticket')}")
            
            # Check Holdings
            holdings = client.trade.get_holdings()
            print(f"✅ Holdings: {holdings}")
        else:
            print(f"❌ Login Failed: {login_res}")
            
    except Exception as e:
        print(f"❌ Trading Login failed: {e}")

    print("\n" + "="*50)
    print("Test Complete")
    print("="*50)

if __name__ == "__main__":
    test_real_connection()
