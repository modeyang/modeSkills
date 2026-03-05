import logging
from typing import List, Callable, Optional
from .config import Config, logger

# Try to import jvQuant, handle missing dependency
try:
    import jvQuant
except ImportError:
    jvQuant = None
    logger.warning("Module 'jvQuant' not found. Please install it via pip or uv.")

class MarketClient:
    """
    jvQuant Market Data Client (WebSocket)
    Supports Level 1, Level 2, and Level 10 market data.
    """

    def __init__(self, market: str = "ab", token: Optional[str] = None):
        """
        Initialize Market Client.
        
        Args:
            market: Market code ('ab' for A-share, 'hk' for HK, 'us' for US)
            token: API Token (optional, defaults to Config)
        """
        self.market = market
        self.token = token or Config.TOKEN
        self.client = None
        
        if not self.token:
            logger.error("Token is missing for MarketClient")

    def _default_log_handle(self, log: str):
        logger.debug(f"[SDK] {log}")

    def _default_data_handle(self, data: str):
        pass # Too verbose for default

    def start(self, 
              on_lv1: Optional[Callable] = None,
              on_lv2: Optional[Callable] = None,
              on_lv10: Optional[Callable] = None,
              on_data: Optional[Callable] = None,
              on_log: Optional[Callable] = None):
        """
        Start the WebSocket connection.
        
        Args:
            on_lv1: Callback for Level 1 data
            on_lv2: Callback for Level 2 data
            on_lv10: Callback for Level 10 data
            on_data: Callback for raw data
            on_log: Callback for SDK logs
        """
        if not self.token:
            raise ValueError("Token is required")

        if jvQuant is None:
            raise ImportError("jvQuant module is missing")

        # Use defaults if not provided
        _on_log = on_log or self._default_log_handle
        _on_data = on_data or self._default_data_handle
        
        # Helper to wrap callbacks safely
        def wrap_cb(cb):
            return cb if cb else lambda x: None

        try:
            ws = jvQuant.websocket_client
            # Note: The Construct method signature based on jvquant2 usage
            self.client = ws.Construct(
                market=self.market,
                token=self.token,
                log_level=logging.INFO, # Pass int level
                log_handle=_on_log,
                data_handle=_on_data,
                ab_lv1_handle=wrap_cb(on_lv1),
                ab_lv2_handle=wrap_cb(on_lv2),
                ab_lv10_handle=wrap_cb(on_lv10)
            )
            logger.info(f"Market Client started for {self.market}")
        except Exception as e:
            logger.error(f"Failed to start Market Client: {e}")
            raise

    def subscribe(self, codes: List[str], levels: List[str] = ["lv1"]):
        """
        Subscribe to market data.
        
        Args:
            codes: List of stock codes (e.g. ["600519", "000001"])
            levels: List of levels to subscribe ["lv1", "lv2", "lv10"]
        """
        if not self.client:
            logger.warning("Client not started. Call start() first.")
            return

        for level in levels:
            if level == "lv1":
                self.client.add_lv1(codes)
            elif level == "lv2":
                self.client.add_lv2(codes)
            elif level == "lv10":
                self.client.add_lv10(codes)
            else:
                logger.warning(f"Unknown level: {level}")
        
        logger.info(f"Subscribed to {codes} for {levels}")

    def join(self):
        """Block until client stops"""
        if self.client:
            self.client.thread_join()
