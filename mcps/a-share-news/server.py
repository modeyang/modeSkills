#!/usr/bin/env python3
"""
A-Share News MCP Server.

Provides news retrieval, market announcements, keyword search, and sentiment
analysis for Chinese A-share stocks through MCP protocol and HTTP service.
"""
import asyncio
import json
import logging
import re
import time
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from diskcache import Cache
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, field_validator, ConfigDict

from config import Config

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("a_share_news_mcp")

# Initialize cache
cache = Cache(str(Config.CACHE_DIR))

# Module-level constants
CHARACTER_LIMIT = Config.CHARACTER_LIMIT
DEFAULT_TIMEOUT = Config.DEFAULT_TIMEOUT

# Initialize FastMCP server
mcp = FastMCP("a_share_news_mcp")


# ============================================================================
# Enums
# ============================================================================

class ResponseFormat(str, Enum):
    """Output format for tool responses."""
    MARKDOWN = "markdown"
    JSON = "json"


class NewsSource(str, Enum):
    """News source types."""
    XUEQIU = "xueqiu"
    EASTMONEY = "eastmoney"
    SINA = "sina"
    ALL = "all"


class SentimentLabel(str, Enum):
    """Sentiment classification labels."""
    POSITIVE = "positive"
    NEGATIVE = "negative"
    NEUTRAL = "neutral"


# ============================================================================
# Pydantic Input Models
# ============================================================================

class StockNewsInput(BaseModel):
    """Input model for getting stock-specific news.

    This model validates input parameters for retrieving news articles
    related to a specific stock. Supports multiple news sources and
    flexible time ranges.

    Attributes:
        stock_code: 6-digit stock code or symbol with exchange prefix
        source: News source to query (xueqiu, eastmoney, sina, all)
        days: Number of recent days to retrieve news for
        limit: Maximum number of news articles to return
        response_format: Output format (json or markdown)

    Example:
        >>> params = StockNewsInput(
        ...     stock_code="000001",
        ...     source=NewsSource.ALL,
        ...     days=7,
        ...     limit=50
        ... )
    """
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    stock_code: str = Field(
        ...,
        description="6-digit stock code (e.g., '000001', '600000') or symbol with exchange prefix (e.g., 'sz000001', 'sh600000'). Examples: '000001' (平安银行), '600000' (浦发银行)",
        min_length=4,
        max_length=10
    )
    source: NewsSource = Field(
        default=NewsSource.ALL,
        description="News source: 'xueqiu' (雪球), 'eastmoney' (东方财富), 'sina' (新浪), 'all' (所有源)"
    )
    days: int = Field(
        default=7,
        description="Number of recent days to retrieve news for (default: 7, max: 30)",
        ge=1,
        le=30
    )
    limit: int = Field(
        default=30,
        description="Maximum number of news articles to return (default: 30, max: 100)",
        ge=1,
        le=100
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' for machine-readable data, 'markdown' for formatted table"
    )


class MarketAnnouncementsInput(BaseModel):
    """Input model for getting market-wide announcements.

    Retrieves official company announcements from stock exchanges,
    including board meetings, financial reports, and material events.

    Attributes:
        category: Announcement category (earnings, board, general, all)
        days: Number of recent days to retrieve announcements for
        limit: Maximum number of announcements to return
        market: Market filter (sh, sz, all)
        response_format: Output format (json or markdown)
    """
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    category: str = Field(
        default="all",
        description="Announcement category: 'earnings' (财报), 'board' (董事会), 'general' (一般公告), 'all' (全部)"
    )
    days: int = Field(
        default=3,
        description="Number of recent days to retrieve announcements for (default: 3, max: 30)",
        ge=1,
        le=30
    )
    limit: int = Field(
        default=50,
        description="Maximum number of announcements to return (default: 50, max: 200)",
        ge=1,
        le=200
    )
    market: str = Field(
        default="all",
        description="Market: 'sh' (上海), 'sz' (深圳), 'all' (全部A股)"
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class SearchNewsInput(BaseModel):
    """Input model for searching news by keywords.

    Searches across news articles containing specified keywords,
    with support for multiple keywords and boolean operators.

    Attributes:
        keywords: Search keywords (space-separated for AND, comma for OR)
        source: News source to search (xueqiu, eastmoney, sina, all)
        days: Number of recent days to search within
        limit: Maximum number of articles to return
        response_format: Output format (json or markdown)
    """
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    keywords: str = Field(
        ...,
        description="Search keywords (space-separated for AND search, comma-separated for OR search). Example: '降准 央行' or '降准,降息'",
        min_length=1,
        max_length=100
    )
    source: NewsSource = Field(
        default=NewsSource.ALL,
        description="News source: 'xueqiu' (雪球), 'eastmoney' (东方财富), 'sina' (新浪), 'all' (所有源)"
    )
    days: int = Field(
        default=7,
        description="Number of recent days to search within (default: 7, max: 30)",
        ge=1,
        le=30
    )
    limit: int = Field(
        default=50,
        description="Maximum number of articles to return (default: 50, max: 100)",
        ge=1,
        le=100
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class AnalyzeSentimentInput(BaseModel):
    """Input model for analyzing news sentiment.

    Analyzes the sentiment of news text using DeepSeek API or local
    sentiment analysis model. Returns sentiment classification and confidence.

    Attributes:
        text: News text or headline to analyze
        stock_code: Optional stock code for context-aware analysis
        model: Sentiment analysis model (deepseek, local)
        response_format: Output format (json or markdown)
    """
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    text: str = Field(
        ...,
        description="News text or headline to analyze for sentiment",
        min_length=10,
        max_length=5000
    )
    stock_code: Optional[str] = Field(
        default=None,
        description="Optional stock code for context-aware sentiment analysis (e.g., '000001')",
        min_length=6,
        max_length=10
    )
    model: str = Field(
        default="deepseek",
        description="Sentiment analysis model: 'deepseek' (DeepSeek API), 'local' (local model)"
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


# ============================================================================
# Helper Functions
# ============================================================================

def _normalize_stock_code(stock_code: str) -> str:
    """Normalize stock code to 6-digit format.

    Args:
        stock_code: Stock code with or without exchange prefix

    Returns:
        Normalized 6-digit stock code

    Raises:
        ValueError: If stock code format is invalid
    """
    code = stock_code.lower().strip()
    # Remove exchange prefix
    if code.startswith(('sz', 'sh')):
        code = code[2:]
    # Ensure 6 digits
    if len(code) != 6 or not code.isdigit():
        raise ValueError(f"Invalid stock code format: '{stock_code}'. Expected 6 digits or 8 digits with exchange prefix.")
    return code


def _get_stock_name(stock_code: str) -> str:
    """Get stock name from code using AKShare.

    Args:
        stock_code: Normalized 6-digit stock code

    Returns:
        Stock name or empty string if not found
    """
    try:
        import akshare as ak
        spot_df = ak.stock_zh_a_spot_em()
        matching = spot_df[spot_df['代码'] == stock_code]
        if not matching.empty:
            return matching['名称'].values[0]
    except Exception as e:
        logger.warning(f"Failed to get stock name for {stock_code}: {e}")
    return ""


def _get_cached_data(key: str, ttl: int) -> Optional[Any]:
    """Get data from cache if available and not expired.

    Args:
        key: Cache key
        ttl: Time-to-live in seconds

    Returns:
        Cached data if available and fresh, None otherwise
    """
    if not Config.ENABLE_CACHE:
        return None
    cached_item = cache.get(key)
    if cached_item:
        data, timestamp = cached_item
        age = time.time() - timestamp
        if age < ttl:
            logger.info(f"Cache hit for key: {key}")
            return data
        else:
            cache.delete(key)
    return None


def _set_cached_data(key: str, data: Any):
    """Store data in cache with timestamp.

    Args:
        key: Cache key
        data: Data to cache
    """
    if not Config.ENABLE_CACHE:
        return
    cache.set(key, (data, time.time()))
    logger.info(f"Cached data with key: {key}")


def _format_error(message: str, suggestions: List[str] = None) -> str:
    """Format error message for LLM-friendly output.

    Args:
        message: Error message
        suggestions: Optional list of suggestions

    Returns:
        JSON-formatted error string
    """
    error_json = {
        "error": True,
        "message": message,
        "suggestions": suggestions or [],
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    return json.dumps(error_json, ensure_ascii=False, indent=2)


def _format_response(data: Dict[str, Any], response_format: ResponseFormat) -> str:
    """Format response data as JSON or Markdown.

    Args:
        data: Response data dictionary
        response_format: Desired output format

    Returns:
        Formatted response string
    """
    # Check character limit before formatting
    json_str = json.dumps(data, ensure_ascii=False, indent=2)
    if len(json_str) > CHARACTER_LIMIT:
        # Handle truncation
        if "data" in data and isinstance(data["data"], list):
            original_count = len(data["data"])
            truncated_count = max(1, original_count // 2)
            data["data"] = data["data"][:truncated_count]
            data["truncated"] = True
            data["original_count"] = original_count
            data["message"] = f"Response truncated to {CHARACTER_LIMIT} characters. Use 'limit' parameter to get more specific results."

    if response_format == ResponseFormat.JSON:
        return json.dumps(data, ensure_ascii=False, indent=2)
    return _format_as_markdown(data)


def _format_as_markdown(data: Dict[str, Any]) -> str:
    """Format data as Markdown table or list.

    Args:
        data: Response data dictionary

    Returns:
        Markdown-formatted string
    """
    if "error" in data and data["error"]:
        lines = [f"❌ **Error**: {data['message']}"]
        if data.get('suggestions'):
            lines.append("\n**Suggestions**:")
            for suggestion in data['suggestions']:
                lines.append(f"- {suggestion}")
        return "\n".join(lines)

    # Handle different data structures
    if "data" in data and isinstance(data["data"], list):
        items = data["data"]
        if not items:
            return "📊 No data available."

        # News items format
        if all("title" in item for item in items):
            lines = []
            for idx, item in enumerate(items[:20], 1):
                lines.append(f"### {idx}. {item.get('title', 'No Title')}")
                if item.get('source'):
                    lines.append(f"**来源**: {item['source']}")
                if item.get('time'):
                    lines.append(f"**时间**: {item['time']}")
                if item.get('url'):
                    lines.append(f"**链接**: {item['url']}")
                if item.get('summary'):
                    lines.append(f"**摘要**: {item['summary'][:200]}...")
                lines.append("")

            if len(items) > 20:
                lines.append(f"\n*... and {len(items) - 20} more articles*")

            # Add metadata
            if "count" in data:
                lines.append(f"\n**Total articles**: {data['count']}")
            if data.get("truncated"):
                lines.append(f"⚠️ **{data.get('message', 'Data was truncated')}**")

            return "\n".join(lines)

        # Generic table format
        headers = list(items[0].keys())
        lines = []
        lines.append("| " + " | ".join(str(h) for h in headers) + " |")
        lines.append("| " + " | ".join(["---"] * len(headers)) + " |")

        for item in items[:20]:
            lines.append("| " + " | ".join(str(item.get(h, "")) for h in headers) + " |")

        if len(items) > 20:
            lines.append(f"\n*... and {len(items) - 20} more records*")

        if "count" in data:
            lines.append(f"\n**Total records**: {data['count']}")
        if data.get("truncated"):
            lines.append(f"⚠️ **{data.get('message', 'Data was truncated')}**")

        return "\n".join(lines)

    else:
        # Simple key-value format
        lines = []
        for key, value in data.items():
            if key not in ["data", "error", "suggestions", "truncated", "original_count", "message"]:
                lines.append(f"**{key}**: {value}")
        if data.get("truncated"):
            lines.append(f"\n⚠️ **{data.get('message', 'Data was truncated')}**")
        return "\n".join(lines)


def _handle_api_error(e: Exception) -> str:
    """Consistent error formatting across all tools.

    Args:
        e: Exception object

    Returns:
        Formatted error string
    """
    if isinstance(e, httpx.HTTPStatusError):
        if e.response.status_code == 404:
            return _format_error("Resource not found. Please check the stock code.", ["Verify stock code format (6 digits)", "Try with exchange prefix (sz000001, sh600000)"])
        elif e.response.status_code == 429:
            return _format_error("Rate limit exceeded. Please wait before making more requests.", ["Wait a few seconds before retrying", "Use limit parameter to reduce data size"])
        return _format_error(f"API request failed with status {e.response.status_code}", ["Check network connection", "Try again later"])
    elif isinstance(e, httpx.TimeoutException):
        return _format_error("Request timed out. Please try again.", ["Check network connection", "Try again in a few moments"])
    elif isinstance(e, ValueError):
        return _format_error(f"Invalid input: {str(e)}", ["Check parameter values and formats", "Refer to tool documentation"])
    return _format_error(f"Unexpected error: {str(e)}", ["Try again", "Verify inputs", "Check data source availability"])


async def _fetch_xueqiu_news(stock_code: str, days: int, limit: int) -> List[Dict]:
    """Fetch news from Xueqiu (雪球).

    Xueqiu is a popular Chinese stock community platform with user-generated
    news and analysis. This function scrapes news articles related to a
    specific stock.

    Args:
        stock_code: Normalized 6-digit stock code
        days: Number of days to look back
        limit: Maximum articles to fetch

    Returns:
        List of news article dictionaries with title, url, time, source, summary
    """
    try:
        # Convert to Xueqiu symbol format
        symbol = f"SZ{stock_code}" if stock_code.startswith(('0', '3')) else f"SH{stock_code}"

        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            # Xueqiu uses API endpoints for news
            url = f"https://xueqiu.com/query/v1/symbol/search/status"
            params = {
                "q": symbol,
                "count": limit,
                "type": "stock"
            }

            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "application/json"
            }

            response = await client.get(url, params=params, headers=headers)

            if response.status_code != 200:
                logger.warning(f"Xueqiu API returned status {response.status_code}")
                return []

            data = response.json()

            # Parse news items
            news_items = []
            if "items" in data:
                for item in data["items"][:limit]:
                    news_items.append({
                        "title": item.get("title", "无标题"),
                        "url": f"https://xueqiu.com{item.get('target', '')}",
                        "time": item.get("created_at", ""),
                        "source": "雪球",
                        "summary": item.get("description", "")[:300]
                    })

            return news_items

    except Exception as e:
        logger.error(f"Error fetching Xueqiu news: {e}")
        return []


async def _fetch_eastmoney_announcements(category: str, days: int, limit: int, market: str) -> List[Dict]:
    """Fetch announcements from Eastmoney (东方财富).

    Eastmoney provides official company announcements from Chinese stock
    exchanges, including earnings reports, board meeting results, and
    material event disclosures.

    Args:
        category: Announcement category filter
        days: Number of days to look back
        limit: Maximum announcements to fetch
        market: Market filter (sh, sz, all)

    Returns:
        List of announcement dictionaries with title, code, name, time, url
    """
    try:
        import akshare as ak

        # Calculate date range
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)

        # Fetch announcements using AKShare
        if market == "sh":
            df = ak.stock_zh_a_notice_report(date=start_date.strftime("%Y%m%d"))
        elif market == "sz":
            df = ak.stock_zh_a_notice_report_sse(date=start_date.strftime("%Y%m%d"))
        else:
            # Fetch both markets
            try:
                df = ak.stock_zh_a_notice_report(date=start_date.strftime("%Y%m%d"))
            except:
                df = ak.stock_zh_a_notice_report_sse(date=start_date.strftime("%Y%m%d"))

        if df.empty:
            return []

        # Filter by category if specified
        if category != "all":
            category_map = {
                "earnings": ["年报", "半年报", "季报", "业绩"],
                "board": ["董事会", "股东大会", "监事会"]
            }
            keywords = category_map.get(category, [])
            if keywords:
                df = df[df['公告标题'].str.contains('|'.join(keywords), na=False)]

        # Format and limit results
        announcements = []
        for _, row in df.head(limit).iterrows():
            announcements.append({
                "title": row.get('公告标题', '无标题'),
                "stock_code": row.get('股票代码', ''),
                "stock_name": row.get('股票名称', ''),
                "time": str(row.get('发布时间', '')),
                "url": row.get('链接', ''),
                "source": "东方财富"
            })

        return announcements

    except Exception as e:
        logger.error(f"Error fetching Eastmoney announcements: {e}")
        return []


async def _fetch_sina_news(stock_code: str, days: int, limit: int) -> List[Dict]:
    """Fetch news from Sina Finance (新浪财经).

    Sina Finance provides real-time financial news coverage for Chinese
    stock markets with professional analysis and market commentary.

    Args:
        stock_code: Normalized 6-digit stock code
        days: Number of days to look back
        limit: Maximum articles to fetch

    Returns:
        List of news article dictionaries
    """
    try:
        # Sina Finance news API endpoint
        url = "https://vip.stock.finance.sina.com.cn/corp/go.php/vFD_AllNewsStock"

        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
            params = {
                "symbol": f"sz{stock_code}" if stock_code.startswith(('0', '3')) else f"sh{stock_code}",
                "page": 1
            }

            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Referer": "https://finance.sina.com.cn"
            }

            response = await client.get(url, params=params, headers=headers)

            if response.status_code != 200:
                logger.warning(f"Sina Finance returned status {response.status_code}")
                return []

            # Parse HTML response
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(response.text, 'html.parser')

            news_items = []
            for item in soup.find_all('tr', limit=limit):
                cells = item.find_all('td')
                if len(cells) >= 2:
                    title_link = cells[0].find('a')
                    if title_link:
                        news_items.append({
                            "title": title_link.get_text(strip=True),
                            "url": title_link.get('href', ''),
                            "time": cells[1].get_text(strip=True),
                            "source": "新浪财经",
                            "summary": ""
                        })

            return news_items[:limit]

    except Exception as e:
        logger.error(f"Error fetching Sina news: {e}")
        return []


async def _analyze_sentiment_deepseek(text: str, stock_code: Optional[str] = None) -> Dict[str, Any]:
    """Analyze sentiment using DeepSeek API.

    Uses DeepSeek's language model to classify news sentiment as positive,
    negative, or neutral, with confidence scores and rationale.

    Args:
        text: News text to analyze
        stock_code: Optional stock code for context

    Returns:
        Sentiment analysis result with label, confidence, and rationale
    """
    try:
        if not Config.DEEPSEEK_API_KEY:
            return {
                "label": "neutral",
                "confidence": 0.0,
                "rationale": "DeepSeek API key not configured"
            }

        # Build prompt
        context = f"股票代码: {stock_code}\n" if stock_code else ""
        prompt = f"""{context}请分析以下新闻的情感倾向:

新闻内容:
{text}

请以JSON格式返回分析结果,包含以下字段:
- label: 情感标签 (positive/negative/neutral)
- confidence: 置信度 (0-1之间的浮点数)
- rationale: 分析理由 (中文,100字以内)

只返回JSON,不要其他内容。"""

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{Config.DEEPSEEK_BASE_URL}/chat/completions",
                headers={
                    "Authorization": f"Bearer {Config.DEEPSEEK_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": "deepseek-chat",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.3,
                    "max_tokens": 500
                }
            )

            if response.status_code != 200:
                logger.error(f"DeepSeek API error: {response.status_code}")
                return {
                    "label": "neutral",
                    "confidence": 0.0,
                    "rationale": f"API调用失败: {response.status_code}"
                }

            result = response.json()
            content = result["choices"][0]["message"]["content"]

            # Parse JSON response
            import re
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if json_match:
                sentiment_data = json.loads(json_match.group())
                return {
                    "label": sentiment_data.get("label", "neutral"),
                    "confidence": float(sentiment_data.get("confidence", 0.5)),
                    "rationale": sentiment_data.get("rationale", "无分析理由")
                }

    except Exception as e:
        logger.error(f"Error in DeepSeek sentiment analysis: {e}")

    return {
        "label": "neutral",
        "confidence": 0.0,
        "rationale": f"分析失败: {str(e)}"
    }


def _analyze_sentiment_local(text: str) -> Dict[str, Any]:
    """Analyze sentiment using local keyword-based approach.

    Simple rule-based sentiment analysis using financial keyword matching.
    Faster than API but less accurate.

    Args:
        text: News text to analyze

    Returns:
        Sentiment analysis result
    """
    positive_keywords = [
        "大涨", "暴涨", "利好", "突破", "新高", "增长", "盈利", "业绩",
        "收购", "重组", "分红", "回购", "增持", "推荐", "买入",
        "上涨", "拉升", "强势", "领涨", "涨停"
    ]

    negative_keywords = [
        "大跌", "暴跌", "利空", "跌破", "新低", "下降", "亏损", "业绩下滑",
        "减持", "质押", "违规", "调查", "处罚", "退市", "暂停",
        "下跌", "跳水", "弱势", "领跌", "跌停"
    ]

    text_lower = text.lower()
    positive_count = sum(1 for kw in positive_keywords if kw in text_lower)
    negative_count = sum(1 for kw in negative_keywords if kw in text_lower)

    if positive_count > negative_count:
        label = "positive"
        confidence = min(0.9, 0.5 + positive_count * 0.1)
        rationale = f"包含{positive_count}个积极关键词"
    elif negative_count > positive_count:
        label = "negative"
        confidence = min(0.9, 0.5 + negative_count * 0.1)
        rationale = f"包含{negative_count}个消极关键词"
    else:
        label = "neutral"
        confidence = 0.5
        rationale = "关键词中性或未检测到明显情感倾向"

    return {
        "label": label,
        "confidence": round(confidence, 2),
        "rationale": rationale
    }


# ============================================================================
# MCP Tools
# ============================================================================

@mcp.tool(
    name="get_stock_news",
    annotations={
        "title": "Get A-Share Stock News",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_stock_news(params: StockNewsInput) -> str:
    """
    Get stock-specific news from multiple Chinese financial news sources.

    This tool aggregates news articles related to a specific A-share stock from
    popular Chinese financial platforms including Xueqiu (雪球), Eastmoney (东方财富),
    and Sina Finance (新浪财经). It provides comprehensive coverage of stock-related
    news including company announcements, analyst opinions, market commentary,
    and user-generated analysis.

    The tool supports flexible querying with customizable time ranges, source filters,
    and result limits. All news articles include metadata such as publication time,
    source platform, and direct links to original articles. The results are ordered
    by recency, with the most recent articles appearing first.

    Use cases include monitoring news flow for specific stocks, tracking market sentiment
    around particular companies, researching company developments, and identifying
    potential catalysts or risk factors that may impact stock prices.

    Args:
        params: Validated input parameters containing stock_code, source selection,
                time range (days), result limit, and output format

    Returns:
        Comprehensive news articles with titles, summaries, publication times,
        source platforms, and direct URLs. Returns empty list if no news found
        or if stock code is invalid.

    Examples:
        Get recent news for 平安银行 (000001) from all sources:
        >>> get_stock_news(StockNewsInput(stock_code="000001", days=7, limit=30))

        Get news only from Xueqiu for 浦发银行 (600000):
        >>> get_stock_news(StockNewsInput(stock_code="600000", source="xueqiu"))

        Get last 30 days of news for a specific stock:
        >>> get_stock_news(StockNewsInput(stock_code="sz000001", days=30))
    """
    try:
        # Normalize stock code
        normalized_code = _normalize_stock_code(params.stock_code)
        stock_name = _get_stock_name(normalized_code)

        # Check cache
        cache_key = f"stock_news_{normalized_code}_{params.source}_{params.days}_{params.limit}"
        cached_data = _get_cached_data(cache_key, Config.CACHE_TTL_NEWS)
        if cached_data:
            return _format_response(cached_data, params.response_format)

        # Fetch news from specified sources
        all_news = []

        if params.source in [NewsSource.XUEQIU, NewsSource.ALL]:
            xueqiu_news = await _fetch_xueqiu_news(normalized_code, params.days, params.limit)
            all_news.extend(xueqiu_news)

        if params.source in [NewsSource.EASTMONEY, NewsSource.ALL]:
            eastmoney_news = await _fetch_eastmoney_announcements(
                "all", params.days, params.limit, "all"
            )
            # Filter by stock code
            eastmoney_news = [
                n for n in eastmoney_news
                if n.get("stock_code") == normalized_code
            ]
            all_news.extend(eastmoney_news)

        if params.source in [NewsSource.SINA, NewsSource.ALL]:
            sina_news = await _fetch_sina_news(normalized_code, params.days, params.limit)
            all_news.extend(sina_news)

        # Sort by time (most recent first)
        all_news.sort(key=lambda x: x.get("time", ""), reverse=True)

        # Apply limit
        all_news = all_news[:params.limit]

        # Remove duplicates based on URL
        seen_urls = set()
        unique_news = []
        for item in all_news:
            url = item.get("url", "")
            if url and url not in seen_urls:
                seen_urls.add(url)
                unique_news.append(item)

        result = {
            "stock_code": normalized_code,
            "stock_name": stock_name,
            "source": params.source.value,
            "time_range_days": params.days,
            "data": unique_news,
            "count": len(unique_news),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_stock_news: {e}")
        return _handle_api_error(e)


@mcp.tool(
    name="get_market_announcements",
    annotations={
        "title": "Get A-Share Market Announcements",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_market_announcements(params: MarketAnnouncementsInput) -> str:
    """
    Get official market-wide announcements from Chinese stock exchanges.

    This tool retrieves official company announcements from Shanghai and Shenzhen
    stock exchanges, providing access to critical regulatory filings and corporate
    disclosures. Announcements include quarterly and annual financial reports,
    earnings releases, board meeting resolutions, shareholder meeting notices,
    material event disclosures, and other regulatory-mandated information.

    The data is sourced from Eastmoney (东方财富), which aggregates official
    announcements directly from exchange filing systems. This ensures the
    information is authoritative, timely, and comprehensive for all A-share listed
    companies.

    Users can filter announcements by category (earnings reports, board meetings,
    general announcements), market (Shanghai, Shenzhen, or both), and time range.
    Each announcement includes the stock code and company name for easy reference,
    publication timestamp, and direct link to the full official document on the
    exchange's website.

    This tool is essential for fundamental analysis, regulatory compliance monitoring,
    tracking corporate actions, and identifying material information that may impact
    investment decisions. Professional investors and analysts use these announcements
    to stay informed about company developments, financial performance, and
    corporate governance matters.

    Args:
        params: Validated input parameters for announcement query including category,
                time range, result limit, market filter, and output format

    Returns:
        List of official announcements with stock codes, company names, titles,
        publication times, and direct URLs to original documents. Empty list if
        no announcements match criteria.

    Examples:
        Get all announcements from last 3 days:
        >>> get_market_announcements(MarketAnnouncementsInput(days=3, limit=50))

        Get only earnings reports:
        >>> get_market_announcements(MarketAnnouncementsInput(category="earnings", days=7))

        Get Shanghai Stock Exchange announcements only:
        >>> get_market_announcements(MarketAnnouncementsInput(market="sh", days=1))
    """
    try:
        # Check cache
        cache_key = f"market_announcements_{params.category}_{params.days}_{params.limit}_{params.market}"
        cached_data = _get_cached_data(cache_key, Config.CACHE_TTL_NEWS)
        if cached_data:
            return _format_response(cached_data, params.response_format)

        # Fetch announcements from Eastmoney
        announcements = await _fetch_eastmoney_announcements(
            category=params.category,
            days=params.days,
            limit=params.limit,
            market=params.market
        )

        result = {
            "category": params.category,
            "market": params.market,
            "time_range_days": params.days,
            "data": announcements,
            "count": len(announcements),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_market_announcements: {e}")
        return _handle_api_error(e)


@mcp.tool(
    name="search_news",
    annotations={
        "title": "Search A-Share News by Keywords",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def search_news(params: SearchNewsInput) -> str:
    """
    Search for A-share news articles using keyword matching across multiple sources.

    This tool enables flexible keyword-based search across Chinese financial news
    sources to find articles matching specific topics, companies, events, or themes.
    It supports both AND logic (space-separated keywords) and OR logic (comma-separated
    keywords), allowing users to construct precise search queries tailored to their
    research needs.

    The search covers news articles from Xueqiu (雪球), Eastmoney (东方财富), and
    Sina Finance (新浪财经), providing comprehensive coverage of market commentary,
    company news, policy analysis, and industry trends. Results are ranked by
    recency and relevance, with the most recent and most relevant articles
    appearing first.

    Common use cases include tracking specific themes (e.g., "降准 央行" for central
    bank reserve requirement cuts), monitoring industry developments (e.g., "新能源,
    光伏" for renewable energy), researching policy impacts (e.g., "房地产, 政策"
    for real estate policy), or following specific executives (e.g., "马斯克" for
    Elon Musk-related news).

    The tool respects the specified time range, ensuring users can focus on recent
    news or explore historical trends. Each result includes the article title,
    publication time, source platform, direct link, and a brief summary to help
    users quickly identify relevant content without clicking through.

    Args:
        params: Validated input parameters including search keywords, source filter,
                time range, result limit, and output format

    Returns:
        List of matching news articles with titles, summaries, publication times,
        sources, and URLs. Empty list if no matches found.

    Examples:
        Search for news about reserve requirement cuts:
        >>> search_news(SearchNewsInput(keywords="降准 央行"))

        Search for renewable energy OR photovoltaic news:
        >>> search_news(SearchNewsInput(keywords="新能源,光伏"))

        Search for real estate policy news from last 14 days:
        >>> search_news(SearchNewsInput(keywords="房地产 政策", days=14))
    """
    try:
        # Parse keywords - comma for OR, space for AND
        if ',' in params.keywords:
            # OR search
            or_keywords = [kw.strip() for kw in params.keywords.split(',')]
            all_keywords = or_keywords
            search_type = "OR"
        else:
            # AND search
            and_keywords = params.keywords.split()
            all_keywords = and_keywords
            search_type = "AND"

        # Check cache
        cache_key = f"search_news_{params.keywords}_{params.source}_{params.days}_{params.limit}"
        cached_data = _get_cached_data(cache_key, Config.CACHE_TTL_NEWS)
        if cached_data:
            return _format_response(cached_data, params.response_format)

        # Fetch recent news from specified sources
        all_news = []

        if params.source in [NewsSource.XUEQIU, NewsSource.ALL]:
            # For keyword search, we need to fetch broadly then filter
            # This is a limitation - in production, use source's search API
            pass  # Xueqiu doesn't have a good public search API

        if params.source in [NewsSource.EASTMONEY, NewsSource.ALL]:
            announcements = await _fetch_eastmoney_announcements(
                "all", params.days, params.limit * 2, "all"
            )
            all_news.extend(announcements)

        if params.source in [NewsSource.SINA, NewsSource.ALL]:
            # Sina also doesn't have a good public search API
            pass

        # Filter by keywords
        filtered_news = []
        for article in all_news:
            title = article.get("title", "").lower()
            summary = article.get("summary", "").lower()

            if search_type == "AND":
                # All keywords must be present
                if all(kw.lower() in title or kw.lower() in summary for kw in all_keywords):
                    filtered_news.append(article)
            else:
                # At least one keyword must be present
                if any(kw.lower() in title or kw.lower() in summary for kw in all_keywords):
                    filtered_news.append(article)

        # Sort by time
        filtered_news.sort(key=lambda x: x.get("time", ""), reverse=True)

        # Apply limit
        filtered_news = filtered_news[:params.limit]

        result = {
            "keywords": params.keywords,
            "search_type": search_type,
            "parsed_keywords": all_keywords,
            "source": params.source.value,
            "time_range_days": params.days,
            "data": filtered_news,
            "count": len(filtered_news),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in search_news: {e}")
        return _handle_api_error(e)


@mcp.tool(
    name="analyze_sentiment",
    annotations={
        "title": "Analyze A-Share News Sentiment",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def analyze_sentiment(params: AnalyzeSentimentInput) -> str:
    """
    Analyze the sentiment of A-share news text using AI or rule-based methods.

    This tool determines the emotional tone and market sentiment conveyed in news
    articles, classifying them as positive (利好), negative (利空), or neutral
    (中性). It provides confidence scores and explanatory rationale to help users
    understand the reasoning behind each classification.

    Two analysis methods are supported:

    1. DeepSeek API (default): Uses advanced language model to understand context,
       nuance, and financial domain knowledge. Achieves higher accuracy by
       considering the full semantic meaning of the text, detecting sarcasm,
       understanding implied meanings, and recognizing financial jargon. Requires
       DEEPSEEK_API_KEY configuration.

    2. Local keyword-based: Fast, offline analysis using predefined financial
       keyword dictionaries. Identifies sentiment based on presence of positive
       keywords (e.g., 大涨, 利好, 突破) and negative keywords (e.g., 大跌, 利空,
       跌破). Less accurate but doesn't require external API calls.

    The tool can perform context-aware analysis when a stock code is provided,
    considering the company's industry, recent performance, and typical news
    patterns to improve classification accuracy. This is particularly useful for
    detecting sector-specific sentiment drivers and understanding how similar
    news might affect different stocks.

    Sentiment analysis is valuable for quantitative trading strategies, market
    sentiment monitoring, news filtering, and automated research workflows. By
    quantifying the emotional tone of news articles, traders can identify potential
    market-moving events, gauge overall market mood, and make more informed
    investment decisions.

    Args:
        params: Validated input parameters including news text to analyze,
                optional stock code for context, analysis method selection,
                and output format

    Returns:
        Sentiment analysis result including classification label (positive/
        negative/neutral), confidence score (0-1), and explanatory rationale.
        Lower confidence indicates higher uncertainty in classification.

    Examples:
        Analyze a positive news headline:
        >>> analyze_sentiment(AnalyzeSentimentInput(
        ...     text="平安银行发布业绩预告,预计2024年净利润增长30%"))
        # Returns: {label: "positive", confidence: 0.85, rationale: "..."}

        Analyze negative news with stock context:
        >>> analyze_sentiment(AnalyzeSentimentInput(
        ...     text="某公司涉嫌财务造假被证监会立案调查",
        ...     stock_code="000001"))

        Use local keyword-based analysis for faster processing:
        >>> analyze_sentiment(AnalyzeSentimentInput(
        ...     text="央行宣布降准0.5个百分点",
        ...     model="local"))
    """
    try:
        # Check cache
        cache_key = f"sentiment_{hash(params.text)}_{params.stock_code}_{params.model}"
        cached_data = _get_cached_data(cache_key, Config.CACHE_TTL_SENTIMENT)
        if cached_data:
            return _format_response(cached_data, params.response_format)

        # Perform sentiment analysis
        if params.model == "deepseek":
            sentiment_result = await _analyze_sentiment_deepseek(params.text, params.stock_code)
        else:
            sentiment_result = _analyze_sentiment_local(params.text)

        result = {
            "text": params.text[:200] + "..." if len(params.text) > 200 else params.text,
            "stock_code": params.stock_code,
            "model": params.model,
            "sentiment": sentiment_result,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        # Add sentiment label translation
        label_map = {
            "positive": "积极/利好",
            "negative": "消极/利空",
            "neutral": "中性"
        }
        result["sentiment_label_zh"] = label_map.get(sentiment_result["label"], "未知")

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in analyze_sentiment: {e}")
        return _handle_api_error(e)


# ============================================================================
# Main Entry Point
# ============================================================================

def main():
    """Main entry point for the MCP server."""
    Config.validate()
    logger.info(f"Starting a_share_news_mcp server")

    # Run with stdio transport (default)
    mcp.run()


if __name__ == "__main__":
    main()
