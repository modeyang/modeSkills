import sys
import os
import time
from pathlib import Path
from unittest.mock import MagicMock

# Add src to path (from examples/ to root)
sys.path.append(str(Path(__file__).parent.parent))

# Mock jvQuant if missing
if 'jvQuant' not in sys.modules:
    mock_jvquant = MagicMock()
    sys.modules['jvQuant'] = mock_jvquant
    # Setup specific mocks
    mock_jvquant.websocket_client = MagicMock()
    mock_jvquant.sql_client = MagicMock()
    print("⚠️ Mocked 'jvQuant' module for testing.")

# Set Mock Env BEFORE importing config
os.environ["JVQUANT_TOKEN"] = "test_token_123"
os.environ["JVQUANT_ACCOUNT"] = "test_account"
os.environ["JVQUANT_PASSWORD"] = "test_pass"

from src.client import JvQuantClient
from src.config import Config

def test_workflow():
    print("Testing jvquant-unified skill...")
    
    # 1. Config Test
    print(f"Token present: {'Yes' if Config.TOKEN else 'No'}")
    assert Config.TOKEN == "test_token_123"
    
    client = JvQuantClient()
        
    # 2. Data Client Test
    print("Initializing Data Client...")
    if client.data.client:
        print("✅ Data Client initialized")
    else:
        # It might be None if import failed (but we mocked it) or if Construct failed
        # Our mock Construct returns a Mock, so it should be truthy
        print(f"⚠️ Data Client status: {client.data.client}")

    # 3. Trade Client Test
    print("Initializing Trade Client...")
    client.trade.server_url = "http://mock-server"
    print(f"Trade Server: {client.trade.server_url}")
    
    # 4. Market Client Test
    print("Initializing Market Client...")
    market = client.market("ab")
    print(f"Market Client for: {market.market}")
    
    print("\n✅ Skill structure verification complete.")

if __name__ == "__main__":
    test_workflow()
