#!/usr/bin/env python3
"""
Configuration management for a-share-fundamental MCP server.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

class Config:
    """Configuration for a-share-fundamental MCP server."""

    # Base paths
    BASE_DIR = Path(__file__).parent
    CACHE_DIR = BASE_DIR / "cache"
    CACHE_DIR.mkdir(exist_ok=True)

    # Data source configuration
    PRIMARY_SOURCE = os.getenv("PRIMARY_DATA_SOURCE", "akshare")  # akshare, tushare
    TUSHARE_TOKEN = os.getenv("TUSHARE_TOKEN", "")

    # API configuration
    DEFAULT_TIMEOUT = int(os.getenv("API_TIMEOUT", "30"))
    MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

    # Caching configuration
    ENABLE_CACHE = os.getenv("ENABLE_CACHE", "true").lower() == "true"
    CACHE_TTL_FINANCIALS = int(os.getenv("CACHE_TTL_FINANCIALS", "86400"))  # 1 day
    CACHE_TTL_VALUATION = int(os.getenv("CACHE_TTL_VALUATION", "3600"))  # 1 hour
    CACHE_TTL_INDUSTRY = int(os.getenv("CACHE_TTL_INDUSTRY", "604800"))  # 1 week

    # Character limits
    CHARACTER_LIMIT = int(os.getenv("CHARACTER_LIMIT", "25000"))

    # MCP transport configuration
    MCP_TRANSPORT = os.getenv("MCP_TRANSPORT", "stdio")

    @classmethod
    def validate(cls):
        """Validate configuration."""
        if cls.PRIMARY_SOURCE == "tushare" and not cls.TUSHARE_TOKEN:
            raise ValueError("TUSHARE_TOKEN required when PRIMARY_SOURCE is 'tushare'")
        return True
