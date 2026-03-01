#!/usr/bin/env python3
"""
Configuration management for a-share-portfolio MCP server.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

class Config:
    """Configuration for a-share-portfolio MCP server."""

    # Base paths
    BASE_DIR = Path(__file__).parent
    CACHE_DIR = BASE_DIR / "cache"
    CACHE_DIR.mkdir(exist_ok=True)

    # Risk parameters
    VAR_CONFIDENCE_LEVEL = float(os.getenv("VAR_CONFIDENCE_LEVEL", "0.95"))  # VaR置信度
    MAX_DRAWDOWN_WINDOW = int(os.getenv("MAX_DRAWDOWN_WINDOW", "252"))  # 最大回撤计算窗口（交易日）
    RISK_FREE_RATE = float(os.getenv("RISK_FREE_RATE", "0.03"))  # 无风险利率（3%）

    # Concentration thresholds
    MAX_SINGLE_STOCK_PCT = float(os.getenv("MAX_SINGLE_STOCK_PCT", "0.20"))  # 单票最大占比
    MAX_SINGLE_INDUSTRY_PCT = float(os.getenv("MAX_SINGLE_INDUSTRY_PCT", "0.30"))  # 单行业最大占比

    # Performance metrics
    MIN_TRADES_FOR_STATS = int(os.getenv("MIN_TRADES_FOR_STATS", "10"))  # 统计分析最少交易次数

    # Character limits
    CHARACTER_LIMIT = int(os.getenv("CHARACTER_LIMIT", "25000"))

    @classmethod
    def validate(cls):
        """Validate configuration."""
        if not (0 < cls.VAR_CONFIDENCE_LEVEL < 1):
            raise ValueError("VAR_CONFIDENCE_LEVEL must be between 0 and 1")
        if cls.MAX_SINGLE_STOCK_PCT <= 0 or cls.MAX_SINGLE_STOCK_PCT > 1:
            raise ValueError("MAX_SINGLE_STOCK_PCT must be between 0 and 1")
        return True
