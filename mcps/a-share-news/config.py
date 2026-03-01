#!/usr/bin/env python3
"""
Configuration management for a-share-news MCP server.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

class Config:
    """Configuration for a-share-news MCP server."""

    # Base paths
    BASE_DIR = Path(__file__).parent
    CACHE_DIR = BASE_DIR / "cache"
    CACHE_DIR.mkdir(exist_ok=True)

    # Data source configuration
    NEWS_SOURCES = os.getenv("NEWS_SOURCES", "xueqiu,eastmoney,sina").split(",")

    # Sentiment analysis API - default to local to avoid API key requirement
    SENTIMENT_API = os.getenv("SENTIMENT_API", "local")  # deepseek, openai, local
    DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
    DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")

    # API configuration
    DEFAULT_TIMEOUT = int(os.getenv("API_TIMEOUT", "30"))
    MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

    # Caching configuration
    ENABLE_CACHE = os.getenv("ENABLE_CACHE", "true").lower() == "true"
    CACHE_TTL_NEWS = int(os.getenv("CACHE_TTL_NEWS", "1800"))  # 30 minutes
    CACHE_TTL_SENTIMENT = int(os.getenv("CACHE_TTL_SENTIMENT", "3600"))  # 1 hour

    # Rate limiting
    RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").lower() == "true"
    RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "50"))
    RATE_LIMIT_WINDOW = int(os.getenv("RATE_LIMIT_WINDOW", "60"))  # seconds

    # Character limits
    CHARACTER_LIMIT = int(os.getenv("CHARACTER_LIMIT", "25000"))

    @classmethod
    def validate(cls):
        """Validate configuration."""
        if cls.SENTIMENT_API == "deepseek" and not cls.DEEPSEEK_API_KEY:
            raise ValueError("DEEPSEEK_API_KEY required when SENTIMENT_API is 'deepseek'")
        return True
