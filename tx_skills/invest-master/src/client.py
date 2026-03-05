from typing import Optional
from .config import Config
from .trade import TradeClient
from .market import MarketClient
from .data import DataClient

class JvQuantClient:
    """
    Unified jvQuant Client
    Access point for Trading, Market Data, and Historical Data.
    """
    
    def __init__(self, token: Optional[str] = None):
        self.token = token or Config.TOKEN
        
        # Initialize sub-clients
        # Lazy initialization could be better, but eager is fine for now
        self.trade = TradeClient(token=self.token)
        self.data = DataClient(token=self.token)
        
    def market(self, market_code: str = "ab") -> MarketClient:
        """Create a market client for specific market"""
        return MarketClient(market=market_code, token=self.token)

# Export individual clients as well
__all__ = ['JvQuantClient', 'TradeClient', 'MarketClient', 'DataClient', 'Config']
