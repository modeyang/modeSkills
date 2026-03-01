import sys
from pathlib import Path
import pandas as pd
import numpy as np

# Add src to path
sys.path.append(str(Path(__file__).parent))

from src.ta_lib import TechnicalAnalysis

def test_ta():
    print("="*50)
    print("📈 Testing Technical Analysis Skill")
    print("="*50)
    
    # Generate dummy data
    dates = pd.date_range(start='2023-01-01', periods=100)
    close = np.random.normal(100, 5, 100).cumsum()
    # Ensure positive prices
    close = np.abs(close) + 10
    
    data = {
        'open': close * 0.99,
        'high': close * 1.05,
        'low': close * 0.95,
        'close': close,
        'volume': np.random.randint(1000, 10000, 100)
    }
    df = pd.DataFrame(data, index=dates)
    
    print(f"✅ Generated Sample Data: {df.shape}")
    
    # Test Indicators
    try:
        df = TechnicalAnalysis.add_indicators(df)
        print("✅ Added Indicators")
        print(f"   Columns: {df.columns.tolist()[-5:]}") # Show last 5 cols
    except Exception as e:
        print(f"❌ Failed to add indicators: {e}")
        return

    # Test Signals
    try:
        signals = TechnicalAnalysis.analyze_signals(df)
        print(f"✅ Analysis Result: {signals}")
    except Exception as e:
        print(f"❌ Failed to analyze signals: {e}")

if __name__ == "__main__":
    test_ta()
