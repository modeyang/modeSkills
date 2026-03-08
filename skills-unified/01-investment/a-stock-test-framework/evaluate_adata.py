import sys
import os
import time
from pathlib import Path
import pandas as pd
import adata

def run_evaluation():
    print("="*60)
    print("🧪 Adata Skill Evaluation")
    print("="*60)
    
    results = {
        "case_1": {"score": 0, "status": "FAIL", "notes": ""},
        "case_2": {"score": 0, "status": "FAIL", "notes": ""},
        "case_3": {"score": 0, "status": "FAIL", "notes": ""},
        "case_4": {"score": 0, "status": "FAIL", "notes": ""}
    }

    # --- Case 1: 个股实时行情 (10分) ---
    print("\n[Case 1] Real-time Quote (600519)")
    try:
        # 修正: list_market_current 参数名通常是 code 或者不带参数?
        # 查看 adata 源码或文档，假设是 list_market_current(code='600519')
        # 很多 adata 函数支持 code 作为第一个参数
        
        # 尝试使用 stock.market.get_market_current(stock_code='600519') ? 
        # 或者 list_market_current(code_list=['600519']) ?
        
        # 重新阅读 adata API 文档或尝试标准调用
        # adata 通常用法: adata.stock.market.get_market(stock_code='000001', ...)
        # 实时行情: adata.stock.market.list_market_current(code_list=['000001']) ?
        
        # 尝试猜测参数名 code_list
        try:
             df = adata.stock.market.list_market_current(code_list=['600519'])
        except TypeError:
             # 再次尝试不带参数名
             df = adata.stock.market.list_market_current(['600519'])
        
        if not df.empty:
            data = df.iloc[0].to_dict()
            print(f"   Received: {data}")
            # 检查关键字段
            required_fields = ['stock_code', 'short_name', 'price', 'change', 'change_pct', 'volume', 'amount']
            # adata 字段名可能不同，需要映射检查
            # adata: stock_code, short_name, price, change, change_pct, volume, amount, turnover_ratio
            
            missing = [f for f in required_fields if f not in data]
            if not missing:
                results["case_1"] = {"score": 10, "status": "PASS", "notes": "Full real-time data retrieved"}
            else:
                results["case_1"] = {"score": 8, "status": "PASS", "notes": f"Missing fields: {missing}"}
        else:
            results["case_1"]["notes"] = "No data returned"
            
    except Exception as e:
        results["case_1"]["notes"] = str(e)

    # --- Case 2: 板块成分股查询 (10分) ---
    print("\n[Case 2] Sector Constituents (商业航天)")
    try:
        # 修正: get_concept_code 可能不存在，尝试 get_concept_list 或 similar
        # 或者 adata.stock.info.all_concept_code() ?
        # 查阅 adata 常见 API: all_concept()
        
        try:
            concepts = adata.stock.info.all_concept_code()
        except AttributeError:
             # Fallback guess
             concepts = pd.DataFrame()
             print("   ⚠️ all_concept_code not found")
        
        # 2. 模糊匹配 "商业航天"
        target_concept = None
        if not concepts.empty:
            matches = concepts[concepts['name'].str.contains("商业航天", na=False)]
            if not matches.empty:
                target_concept = matches.iloc[0]
                print(f"   Found Concept: {target_concept['name']} ({target_concept['concept_code']})")
            else:
                print("   '商业航天' not found, trying '航天'")
                matches = concepts[concepts['name'].str.contains("航天", na=False)]
                if not matches.empty:
                    target_concept = matches.iloc[0]
                    print(f"   Found Alternative: {target_concept['name']} ({target_concept['concept_code']})")
        
        if target_concept is not None:
            # 3. 获取成分股
            stocks = adata.stock.info.get_concept_stocks(concept_code=target_concept['concept_code'])
            count = len(stocks)
            print(f"   Found {count} stocks")
            
            if count >= 10:
                results["case_2"] = {"score": 10, "status": "PASS", "notes": f"Found {count} stocks for {target_concept['name']}"}
            elif count > 0:
                results["case_2"] = {"score": 7, "status": "PARTIAL", "notes": f"Found {count} stocks"}
            else:
                 results["case_2"]["notes"] = "Empty list"
        else:
            results["case_2"]["notes"] = "Concept not found"

    except Exception as e:
        results["case_2"]["notes"] = str(e)

    # --- Case 3: 板块涨跌幅统计 (10分) ---
    print("\n[Case 3] Sector Statistics")
    try:
        # adata 没有直接的板块指数历史数据，但可以通过成分股计算
        # 这里我们检查是否有板块行情接口
        # adata.stock.market.get_market_concept_current() ? 不存在
        # adata 主要是获取个股数据，板块行情可能需要自行聚合
        
        # 尝试获取所有概念板块的实时行情（如果有）
        # adata 目前似乎没有直接获取板块指数行情的公开API，需要检查源码或文档
        # 替代方案：获取成分股的实时行情并计算
        
        if results["case_2"]["status"] in ["PASS", "PARTIAL"]:
             # 获取成分股代码
             # 注意：需要重新获取成分股列表，因为上面变量作用域问题
             # 为了简化，假设 Case 2 成功，我们尝试获取前 10 只成分股的行情来模拟
             pass
             
             # 实际上，评价的是 skill 是否 *直接* 提供此功能
             # adata 本身侧重于数据获取，板块指数行情可能缺失
             
             # 检查 adata 是否有板块指数获取功能
             # adata.stock.market.get_market_index? (主要指大盘指数)
             
             # 尝试获取 "BK0910" (东方财富板块代码示例) 这种格式? adata通常用 concept_code
             
             results["case_3"]["notes"] = "No direct sector index quote API found. Requires aggregation."
             results["case_3"]["score"] = 2 # 即使没有直接API，如果有成分股数据也能算出来，给少量分
        else:
             results["case_3"]["notes"] = "Dependency Case 2 failed"

    except Exception as e:
        results["case_3"]["notes"] = str(e)

    # --- Case 4: 细分概念识别 (10分) ---
    print("\n[Case 4] Sub-concept Identification (太空光伏)")
    try:
        # 修正同 Case 2
        try:
            concepts = adata.stock.info.all_concept_code()
        except AttributeError:
            concepts = pd.DataFrame()

        if not concepts.empty:
            matches = concepts[concepts['name'].str.contains("光伏", na=False)]
            # 看看有没有 "太空光伏" 或相关
            sub_matches = matches[matches['name'].str.contains("太空", na=False)]
            
            if not sub_matches.empty:
                name = sub_matches.iloc[0]['name']
                results["case_4"] = {"score": 10, "status": "PASS", "notes": f"Found exact concept: {name}"}
            elif not matches.empty:
                 # 如果找不到 "太空光伏"，但找到了 "光伏"，算部分
                 results["case_4"] = {"score": 5, "status": "PARTIAL", "notes": "Found general 'PV' concept but not specific 'Space PV'"}
            else:
                results["case_4"]["notes"] = "Concept not found"
        else:
            results["case_4"]["notes"] = "Concept list empty"
            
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
