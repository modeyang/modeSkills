#!/usr/bin/env python3
"""
Configuration management for a-share-trading MCP server.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

class Config:
    """Configuration for a-share-trading MCP server."""

    # Base paths
    BASE_DIR = Path(__file__).parent
    CACHE_DIR = BASE_DIR / "cache"
    CACHE_DIR.mkdir(exist_ok=True)

    # Mock trading configuration
    MOCK_INITIAL_CAPITAL = float(os.getenv("MOCK_INITIAL_CAPITAL", "1000000.00"))  # 100万初始资金

    # Trading configuration
    COMMISSION_RATE = float(os.getenv("COMMISSION_RATE", "0.0003"))  # 万分之三佣金
    MIN_COMMISSION = float(os.getenv("MIN_COMMISSION", "5.00"))  # 最低5元佣金
    STAMP_DUTY_RATE = float(os.getenv("STAMP_DUTY_RATE", "0.001"))  # 千分之一印花税(仅卖出)

    # Risk management
    MAX_SINGLE_ORDER_RATIO = float(os.getenv("MAX_SINGLE_ORDER_RATIO", "0.25"))  # 单笔最大25%仓位
    MAX_POSITION_RATIO = float(os.getenv("MAX_POSITION_RATIO", "0.30"))  # 单只股票最大30%仓位

    # HTTP server configuration
    MCP_TRANSPORT = os.getenv("MCP_TRANSPORT", "stdio")
    HTTP_PORT = int(os.getenv("MCP_HTTP_PORT", "8001"))
    HTTP_HOST = os.getenv("MCP_HTTP_HOST", "0.0.0.0")
    ENABLE_CORS = os.getenv("ENABLE_CORS", "true").lower() == "true"
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")

    # Character limits
    CHARACTER_LIMIT = int(os.getenv("CHARACTER_LIMIT", "25000"))

    @classmethod
    def validate(cls):
        """Validate configuration."""
        if cls.MOCK_INITIAL_CAPITAL <= 0:
            raise ValueError("MOCK_INITIAL_CAPITAL must be positive")
        if cls.COMMISSION_RATE < 0 or cls.COMMISSION_RATE > 0.01:
            raise ValueError("COMMISSION_RATE must be between 0 and 0.01 (1%)")
        return True
