#!/usr/bin/env python3
"""
Configuration management for a-share-market-data MCP server.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

class Config:
    """Configuration for a-share-market-data MCP server."""

    # Base paths
    BASE_DIR = Path(__file__).parent
    CACHE_DIR = BASE_DIR / "cache"
    CACHE_DIR.mkdir(exist_ok=True)

    # Data source configuration
    PRIMARY_SOURCE = os.getenv("PRIMARY_DATA_SOURCE", "akshare")
    TUSHARE_TOKEN = os.getenv("TUSHARE_TOKEN", "")

    # API configuration
    DEFAULT_TIMEOUT = int(os.getenv("API_TIMEOUT", "30"))
    MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))
    RETRY_DELAY = float(os.getenv("RETRY_DELAY", "1.0"))

    # Caching configuration
    ENABLE_CACHE = os.getenv("ENABLE_CACHE", "true").lower() == "true"
    CACHE_TTL_REALTIME = int(os.getenv("CACHE_TTL_REALTIME", "60"))  # seconds
    CACHE_TTL_HISTORICAL = int(os.getenv("CACHE_TTL_HISTORICAL", "3600"))  # 1 hour

    # HTTP server configuration
    MCP_TRANSPORT = os.getenv("MCP_TRANSPORT", "stdio")
    HTTP_PORT = int(os.getenv("MCP_HTTP_PORT", "8000"))
    HTTP_HOST = os.getenv("MCP_HTTP_HOST", "0.0.0.0")
    ENABLE_CORS = os.getenv("ENABLE_CORS", "true").lower() == "true"
    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")

    # Rate limiting
    RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").lower() == "true"
    RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "100"))
    RATE_LIMIT_WINDOW = int(os.getenv("RATE_LIMIT_WINDOW", "60"))  # seconds

    # Character limits
    CHARACTER_LIMIT = int(os.getenv("CHARACTER_LIMIT", "25000"))

    @classmethod
    def validate(cls):
        """Validate configuration."""
        if cls.PRIMARY_SOURCE == "tushare" and not cls.TUSHARE_TOKEN:
            raise ValueError("TUSHARE_TOKEN required when PRIMARY_SOURCE is 'tushare'")
        return True
