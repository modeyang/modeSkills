import logging
from typing import Optional, Any
from .config import Config, logger

# Try to import jvQuant
try:
    import jvQuant
except ImportError:
    jvQuant = None
    logger.warning("Module 'jvQuant' not found. Please install it via pip or uv.")

class DataClient:
    """
    jvQuant Data Query Client
    Supports historical data, K-line, and semantic search.
    """
    
    def __init__(self, token: Optional[str] = None):
        self.token = token or Config.TOKEN
        self.client = None
        
        if not self.token:
            logger.error("Token is missing for DataClient")
            
        if jvQuant is None:
            logger.error("jvQuant module is missing")
            return

        try:
            # Construct SQL client
            # Log level passed as int
            self.client = jvQuant.sql_client.Construct(self.token, logging.INFO)
        except Exception as e:
            logger.error(f"Failed to initialize DataClient: {e}")

    def query(self, query_str: str, page: int = 1, sort_type: int = 0, fmt: str = "QRR") -> Any:
        """
        Semantic Search / Smart Query
        
        Args:
            query_str: Natural language query (e.g., "市值大于100亿")
            page: Page number
            sort_type: Sort type (0: default)
            fmt: Format code
        """
        if not self.client: return None
        return self.client.query(query_str, page, sort_type, fmt)

    def get_kline(self, code: str, type_: str = "stock", adjust: str = "不复权", period: str = "day", count: int = 100) -> Any:
        """
        Get K-Line Data
        """
        if not self.client: return None
        return self.client.kline(code, type_, adjust, period, count)

    def get_minute(self, code: str, date: str, type_: int = 2) -> Any:
        """
        Get Minute Data
        """
        if not self.client: return None
        return self.client.minute(code, date, type_)

    def get_basic_info(self) -> Any:
        """Get Bond/Industry info"""
        if not self.client: return None
        return {
            "bond": self.client.bond(),
            "industry": self.client.industry()
        }

    def get_level_queue(self, code: str) -> Any:
        """
        Get Level 2 Order Queue (Thousand-level Quote)
        """
        if not self.client: return None
        return self.client.level_queue(code)

    def get_order_book(self, code: str, offset: int = 0) -> Any:
        """
        Get Level 2 Tick-by-tick Order Queue
        
        Args:
            code: Stock code
            offset: Queue offset (0 for latest)
        """
        if not self.client: return None
        return self.client.order_book(code, offset)
    
    def get_stock_info(self, code: str) -> Any:
        """
        Get Basic Stock Info (via Semantic Query)
        """
        if not self.client: return None
        # Construct a specific query for basic info
        query = f"{code},股票名称,行业,市盈率,市值,上市日期"
        return self.client.query(query, 1, 0, "QRR")
