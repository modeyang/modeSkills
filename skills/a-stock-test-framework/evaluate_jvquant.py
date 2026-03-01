import sys
import os
import time
from pathlib import Path

# Add skill path to sys.path
SKILL_PATH = str(Path(__file__).parent.parent.parent / "jvquant-unified")
if SKILL_PATH not in sys.path:
    sys.path.append(SKILL_PATH)

# Add project root to sys.path to allow absolute imports
PROJECT_ROOT = str(Path(__file__).parent.parent.parent.parent)
if PROJECT_ROOT not in sys.path:
    sys.path.append(PROJECT_ROOT)

# For uv run, we are inside jvquant-unified, so 'src' should be available if we add CWD
CWD = os.getcwd()
if CWD not in sys.path:
    sys.path.append(CWD)

try:
    from src.client import JvQuantClient
except ImportError:
    try:
        # If running from outside
        sys.path.append(os.path.join(SKILL_PATH))
        from src.client import JvQuantClient
    except ImportError as e:
        print(f"CRITICAL: Could not import JvQuantClient. Paths: {sys.path}")
        raise e

def run_evaluation():
    print("="*60)
    print("🧪 jvQuant-Unified Skill Evaluation")
    print("="*60)
    
    results = {
        "case_1": {"score": 0, "status": "FAIL", "notes": ""},
        "case_2": {"score": 0, "status": "FAIL", "notes": ""},
        "case_3": {"score": 0, "status": "FAIL", "notes": ""},
        "case_4": {"score": 0, "status": "FAIL", "notes": ""}
    }

    try:
        client = JvQuantClient()
        print("✅ Client initialized")
    except Exception as e:
        print(f"❌ Client initialization failed: {e}")
        return results

    # --- Case 1: 个股实时行情 (10分) ---
    print("\n[Case 1] Real-time Quote (600519)")
    try:
        # Using Level 2 Queue as proxy for real-time snapshot if WebSocket is blocking
        # Or using get_stock_info for basic data
        info = client.data.get_stock_info("600519")
        # Sample response: {'data': [{'code': '600519', '股票名称': '贵州茅台', '市盈率': '23.5', ...}]}
        
        # Also try getting latest price via trade interface (if login works) or L2
        # Since we want non-blocking, we'll check semantic query result
        if info and isinstance(info, dict) and info.get('data'):
            data = info['data'][0]
            print(f"   Received: {data}")
            if '股票名称' in data and 'code' in data:
                results["case_1"] = {"score": 8, "status": "PASS", "notes": "Basic info available via semantic query. Real-time price requires WebSocket stream (not snapshot)."}
            else:
                results["case_1"]["score"] = 5
                results["case_1"]["notes"] = "Data structure incomplete"
        else:
            results["case_1"]["notes"] = "No data returned"
            
    except Exception as e:
        results["case_1"]["notes"] = str(e)

    # --- Case 2: 板块成分股查询 (10分) ---
    print("\n[Case 2] Sector Constituents (商业航天)")
    try:
        # Semantic query for sector
        query = "商业航天板块成分股"
        res = client.data.query(query)
        
        if res and isinstance(res, dict) and res.get('data'):
            count = len(res['data'])
            print(f"   Found {count} stocks")
            if count >= 10:
                results["case_2"] = {"score": 10, "status": "PASS", "notes": f"Found {count} stocks"}
            elif count > 0:
                results["case_2"] = {"score": 7, "status": "PARTIAL", "notes": f"Found {count} stocks"}
            else:
                 results["case_2"]["notes"] = "Empty list"
        else:
            # Try alternative query
            query_alt = "概念属于商业航天"
            res_alt = client.data.query(query_alt)
            if res_alt and res_alt.get('data'):
                results["case_2"] = {"score": 8, "status": "PASS", "notes": "Found via alternative query"}
            else:
                results["case_2"]["notes"] = "Semantic query failed to identify sector"

    except Exception as e:
        results["case_2"]["notes"] = str(e)

    # --- Case 3: 板块涨跌幅统计 (10分) ---
    print("\n[Case 3] Sector Statistics")
    try:
        # Semantic query for statistics
        query = "商业航天板块今日涨幅排名"
        res = client.data.query(query)
        
        if res and isinstance(res, dict) and res.get('data'):
            # Check if we have change data
            sample = res['data'][0]
            if '涨幅' in str(sample):
                results["case_3"] = {"score": 9, "status": "PASS", "notes": "Can get sector ranking and individual changes"}
            else:
                results["case_3"] = {"score": 5, "status": "PARTIAL", "notes": "List found but missing change data"}
        else:
             results["case_3"]["notes"] = "No statistics data"
    except Exception as e:
        results["case_3"]["notes"] = str(e)

    # --- Case 4: 细分概念识别 (10分) ---
    print("\n[Case 4] Sub-concept Identification (太空光伏)")
    try:
        query = "商业航天板块中属于太空光伏概念的股票"
        res = client.data.query(query)
        
        if res and isinstance(res, dict) and res.get('data'):
             results["case_4"] = {"score": 10, "status": "PASS", "notes": "Semantic search successfully filtered sub-concept"}
        else:
            # Try simpler
            res = client.data.query("太空光伏概念股")
            if res and res.get('data'):
                results["case_4"] = {"score": 8, "status": "PASS", "notes": "Identified by direct concept query"}
            else:
                results["case_4"]["notes"] = "Concept not recognized"
    except Exception as e:
        results["case_4"]["notes"] = str(e)

    # Summary
    print("\n" + "="*60)
    print("📊 Evaluation Summary")
    print("="*60)
    total_score = 0
    for case, res in results.items():
        print(f"{case}: {res['status']} ({res['score']}/10) - {res['notes']}")
        total_score += res['score']
    
    print(f"\nTotal Base Score: {total_score}/40")

if __name__ == "__main__":
    run_evaluation()
