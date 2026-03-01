# Market Sentiment Analysis Skill

## Trigger
Invoke this skill when the user asks about:
- Market sentiment analysis
- Fear and greed metrics
- Investor sentiment indicators
- Market psychology
- Contrarian investing
- Put/call ratio analysis
- VIX and volatility sentiment
- Social media sentiment
- News sentiment analysis
- "市场情绪"
- "恐慌贪婪指数"
- "投资者情绪"

## Overview

This skill provides comprehensive market sentiment analysis capabilities, combining quantitative indicators, social media monitoring, news sentiment analysis, and behavioral finance principles to gauge market psychology and identify potential turning points.

## Core Capabilities

### 1. Quantitative Sentiment Indicators
- **VIX & Volatility Metrics**
  - VIX index level and trends
  - VIX futures term structure
  - Volatility skew
  - Realized vs implied volatility

- **Options Flow**
  - Put/Call ratio
  - Max pain price
  - Options positioning
  - Implied move analysis

- **Market Breadth**
  - Advance/Decline ratio
  - New highs/new lows
  - Volume breadth
  - Arms Index (TRIN)

- **Margin Debt & Leverage**
  - Margin debt levels
  - Leverage cycles
  - Short interest data

### 2. Social Media Sentiment
- **Twitter/X Analysis**
  - Tweet volume analysis
  - Sentiment scoring (NLP)
  - Influencer tracking
  - Hashtag trends

- **Reddit & Forums**
  - WallStreetBets activity
  - StockTwits sentiment
  - Forum discussion volume
  - Meme stock detection

- **News & Media Sentiment**
  - News article sentiment
  - Headline analysis
  - Media tone indicators
  - News volume spikes

### 3. Survey-Based Indicators
- **AAII Sentiment Survey**
  - Bullish percentage
  - Bearish percentage
  - Neutral percentage

- **Investor Intelligence**
  - Newsletter advisors sentiment
  - Historical extremes

- **CNN Fear & Greed Index**
  - Multi-component composite
  - 0-100 scale

### 4. Flow Indicators
- **ETF Flows**
  - Inflow/outflow tracking
  - Category rotations
  - Smart money vs dumb money

- **Mutual Fund Flows**
  - Fund asset allocation
  - Cash levels
  - Sector rotation

### 5. Technical Sentiment
- **Overbought/Oversold Levels**
  - RSI extremes
  - Stochastics
  - Bollinger Band width

- **Trend Strength**
  - ADX readings
  - Moving average spreads
  - Momentum extremes

### 6. Behavioral Analysis
- **Contrarian Signals**
  - Extreme bullish = bearish
  - Extreme bearish = bullish

- **Herding Behavior**
  - Correlation clustering
  - Crowded trades detection

- **Market Regimes**
  - Risk-on vs risk-off
  - Bull vs bear market phases

## Implementation Guide

### Data Collection

```python
import pandas as pd
import numpy as np
import requests
from textblob import TextBlob
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
import tweepy

class SentimentDataCollector:
    """
    Collect sentiment data from multiple sources
    """

    def __init__(self):
        self.vix_base_url = "https://www.cboe.com/"
        self.alpha_vantage_key = "your_api_key"

    def get_vix_data(self):
        """
        Fetch VIX index data

        Returns:
            DataFrame with VIX levels and changes
        """
        # Use Alpha Vantage or other API
        url = f"https://www.alphavantage.co/query?function=VIX&apikey={self.alpha_vantage_key}"
        response = requests.get(url)
        data = response.json()

        # Parse and format
        vix_data = pd.DataFrame(data['data'])
        vix_data['timestamp'] = pd.to_datetime(vix_data['timestamp'])
        vix_data['vix_close'] = vix_data['close'].astype(float)
        vix_data['vix_ma20'] = vix_data['vix_close'].rolling(20).mean()

        return vix_data

    def get_put_call_ratio(self, symbol='SPY'):
        """
        Fetch put/call ratio data

        Args:
            symbol: Underlying symbol (default: SPY)

        Returns:
            DataFrame with PCR data
        """
        # From CBOE or other source
        # Simplified placeholder
        url = "https://www.cboe.com/options/put_call_ratio/"
        # ... scraping logic

        return pd.DataFrame()  # Placeholder

    def get_twitter_sentiment(self, query, count=100):
        """
        Collect and analyze Twitter sentiment

        Args:
            query: Search query (e.g., "$AAPL")
            count: Number of tweets to fetch

        Returns:
            DataFrame with sentiment scores
        """
        # Requires Twitter API credentials
        # auth = tweepy.OAuthHandler(consumer_key, consumer_secret)
        # api = tweepy.API(auth)

        # tweets = tweepy.Cursor(api.search_tweets, q=query, lang="en").items(count)

        tweet_data = []
        analyzer = SentimentIntensityAnalyzer()

        # for tweet in tweets:
        #     sentiment = analyzer.polarity_scores(tweet.text)
        #     tweet_data.append({
        #         'text': tweet.text,
        #         'created_at': tweet.created_at,
        #         'likes': tweet.favorite_count,
        #         'retweets': tweet.retweet_count,
        #         'sentiment_score': sentiment['compound'],
        #         'positive': sentiment['pos'],
        #         'negative': sentiment['neg'],
        #         'neutral': sentiment['neu']
        #     })

        return pd.DataFrame(tweet_data)

    def get_reddit_sentiment(self, subreddit='wallstreetbets', limit=100):
        """
        Analyze Reddit sentiment from specified subreddit

        Args:
            subreddit: Subreddit name
            limit: Number of posts to analyze

        Returns:
            DataFrame with sentiment data
        """
        # Using PRAW library
        # import praw
        # reddit = praw.Reddit(client_id='...', client_secret='...')

        posts_data = []

        # for submission in reddit.subreddit(subreddit).hot(limit=limit):
        #     sentiment = TextBlob(submission.title).sentiment
        #     posts_data.append({
        #         'title': submission.title,
        #         'score': submission.score,
        #         'num_comments': submission.num_comments,
        #         'polarity': sentiment.polarity,
        #         'subjectivity': sentiment.subjectivity
        #     })

        return pd.DataFrame(posts_data)
```

### Sentiment Scoring

```python
class SentimentScorer:
    """
    Calculate composite sentiment scores
    """

    def __init__(self):
        self.analyzer = SentimentIntensityAnalyzer()

    def calculate_text_sentiment(self, text):
        """
        Calculate sentiment score for text

        Args:
            text: Text string

        Returns:
            Dict with sentiment metrics
        """
        # VADER sentiment
        vader_scores = self.analyzer.polarity_scores(text)

        # TextBlob sentiment
        blob = TextBlob(text)
        textblob_polarity = blob.sentiment.polarity
        textblob_subjectivity = blob.sentiment.subjectivity

        return {
            'vader_compound': vader_scores['compound'],
            'vader_positive': vader_scores['pos'],
            'vader_negative': vader_scores['neg'],
            'vader_neutral': vader_scores['neu'],
            'textblob_polarity': textblob_polarity,
            'textblob_subjectivity': textblob_subjectivity
        }

    def aggregate_sentiment(self, sentiment_scores):
        """
        Aggregate multiple sentiment scores

        Args:
            sentiment_scores: List of sentiment dictionaries

        Returns:
            Aggregate sentiment metrics
        """
        df = pd.DataFrame(sentiment_scores)

        return {
            'avg_vader_compound': df['vader_compound'].mean(),
            'avg_textblob_polarity': df['textblob_polarity'].mean(),
            'bullish_ratio': (df['vader_compound'] > 0.05).mean(),
            'bearish_ratio': (df['vader_compound'] < -0.05).mean(),
            'neutral_ratio': ((df['vader_compound'] >= -0.05) & (df['vader_compound'] <= 0.05)).mean()
        }
```

### Fear & Greed Index Calculation

```python
def calculate_fear_greed_index(market_data):
    """
    Calculate Fear & Greed Index from multiple components

    Args:
        market_data: Dict with various market metrics

    Returns:
        Fear & Greed Index (0-100 scale)
    """
    components = {}

    # 1. Market Momentum (S&P 500 vs 125-day MA)
    sp500_vs_ma = market_data['sp500_close'] / market_data['sp500_ma125']
    if sp500_vs_ma > 1.02:
        momentum_score = 100
    elif sp500_vs_ma < 0.98:
        momentum_score = 0
    else:
        momentum_score = (sp500_vs_ma - 0.98) / (1.02 - 0.98) * 100
    components['momentum'] = momentum_score

    # 2. Stock Price Strength (Advance/Decline ratio)
    adv_decl_ratio = market_data['advancing_issues'] / market_data['declining_issues']
    strength_score = min(100, max(0, (adv_decl_ratio - 0.5) / (2.0 - 0.5) * 100))
    components['strength'] = strength_score

    # 3. Stock Price Breadth (New highs vs new lows)
    high_low_ratio = market_data['new_highs'] / (market_data['new_highs'] + market_data['new_lows'] + 1)
    breadth_score = high_low_ratio * 100
    components['breadth'] = breadth_score

    # 4. Put/Call Ratio
    pc_ratio = market_data['put_call_ratio']
    if pc_ratio < 0.7:
        pc_score = 100  # Very bullish (extreme greed)
    elif pc_ratio > 1.3:
        pc_score = 0    # Very bearish (extreme fear)
    else:
        pc_score = (1.3 - pc_ratio) / (1.3 - 0.7) * 100
    components['put_call'] = pc_score

    # 5. Volatility (VIX)
    vix = market_data['vix']
    if vix < 12:
        vix_score = 100  # Extreme complacency
    elif vix > 40:
        vix_score = 0    # Extreme fear
    else:
        vix_score = (40 - vix) / (40 - 12) * 100
    components['vix'] = vix_score

    # 6. Safe Haven Demand (Stocks vs Bonds)
    stock_bond_spread = market_data['stock_returns'] - market_data['bond_returns']
    safe_haven_score = min(100, max(0, (stock_bond_spread + 0.05) / 0.10 * 100))
    components['safe_haven'] = safe_haven_score

    # 7. Junk Bond Demand (Spread between junk and treasuries)
    junk_spread = market_data['junk_bond_spread']
    if junk_spread < 2.0:
        junk_score = 100
    elif junk_spread > 6.0:
        junk_score = 0
    else:
        junk_score = (6.0 - junk_spread) / (6.0 - 2.0) * 100
    components['junk_bonds'] = junk_score

    # Calculate equal-weighted average
    fear_greed_index = sum(components.values()) / len(components)

    return {
        'index': fear_greed_index,
        'components': components,
        'sentiment': categorize_sentiment(fear_greed_index)
    }

def categorize_sentiment(index_value):
    """
    Categorize sentiment from index value

    Args:
        index_value: Fear & Greed Index (0-100)

    Returns:
        Sentiment category
    """
    if index_value < 20:
        return "Extreme Fear"
    elif index_value < 40:
        return "Fear"
    elif index_value < 60:
        return "Neutral"
    elif index_value < 80:
        return "Greed"
    else:
        return "Extreme Greed"
```

### Contrarian Signal Generation

```python
def generate_contrarian_signals(sentiment_data):
    """
    Generate contrarian trading signals from sentiment extremes

    Args:
        sentiment_data: Dict with various sentiment metrics

    Returns:
        Dict with contrarian signals
    """
    signals = {
        'overall_sentiment': 'neutral',
        'signals': [],
        'confidence': 0
    }

    bearish_signals = 0
    bullish_signals = 0

    # Fear & Greed Index
    fg_index = sentiment_data.get('fear_greed_index', 50)
    if fg_index < 25:  # Extreme fear
        bullish_signals += 2  # Strong bullish contrarian signal
        signals.append("Extreme Fear - Bullish contrarian signal")
    elif fg_index > 75:  # Extreme greed
        bearish_signals += 2
        signals.append("Extreme Greed - Bearish contrarian signal")

    # Put/Call Ratio
    pc_ratio = sentiment_data.get('put_call_ratio', 1.0)
    if pc_ratio > 1.5:  # Extreme bearish positioning
        bullish_signals += 1
        signals.append(f"High PCR ({pc_ratio:.2f}) - Bullish")
    elif pc_ratio < 0.5:  # Extreme bullish positioning
        bearish_signals += 1
        signals.append(f"Low PCR ({pc_ratio:.2f}) - Bearish")

    # VIX
    vix = sentiment_data.get('vix', 20)
    if vix > 35:  # High fear
        bullish_signals += 1
        signals.append(f"High VIX ({vix:.1f}) - Bullish")
    elif vix < 12:  # Complacency
        bearish_signals += 1
        signals.append(f"Low VIX ({vix:.1f}) - Bearish")

    # Social Media Sentiment
    twitter_sentiment = sentiment_data.get('twitter_sentiment', 0)
    if twitter_sentiment < -0.3:  # Very bearish social media
        bullish_signals += 1
        signals.append("Extreme bearish social sentiment - Bullish")
    elif twitter_sentiment > 0.3:  # Very bullish social media
        bearish_signals += 1
        signals.append("Extreme bullish social sentiment - Bearish")

    # AAII Survey
    aaii_bullish = sentiment_data.get('aaii_bullish_pct', 50)
    if aaii_bullish < 20:  # Very low bullish sentiment
        bullish_signals += 1
        signals.append(f"Low AAII bullish ({aaii_bullish}%) - Bullish")
    elif aaii_bullish > 60:  # Very high bullish sentiment
        bearish_signals += 1
        signals.append(f"High AAII bullish ({aaii_bullish}%) - Bearish")

    # Determine overall signal
    net_signal = bullish_signals - bearish_signals

    if net_signal >= 3:
        signals['overall_sentiment'] = 'strongly_bullish'
        signals['confidence'] = min(100, net_signal * 20)
    elif net_signal >= 1:
        signals['overall_sentiment'] = 'bullish'
        signals['confidence'] = min(100, net_signal * 20)
    elif net_signal <= -3:
        signals['overall_sentiment'] = 'strongly_bearish'
        signals['confidence'] = min(100, abs(net_signal) * 20)
    elif net_signal <= -1:
        signals['overall_sentiment'] = 'bearish'
        signals['confidence'] = min(100, abs(net_signal) * 20)
    else:
        signals['overall_sentiment'] = 'neutral'
        signals['confidence'] = 0

    return signals
```

### Social Media Trend Analysis

```python
def analyze_social_media_trends(symbols, days_back=7):
    """
    Analyze social media trends for multiple symbols

    Args:
        symbols: List of symbols to analyze
        days_back: Number of days to look back

    Returns:
        Dict with trend analysis per symbol
    """
    trends = {}

    for symbol in symbols:
        # Collect tweets
        # tweets = collect_tweets(f"${symbol}", days=days_back)

        # Analyze volume trend
        # tweet_volume = [len(tweets_on_day) for tweets_on_day in tweets_by_day]
        # volume_trend = np.polyfit(range(len(tweet_volume)), tweet_volume, 1)[0]

        # Analyze sentiment trend
        # daily_sentiment = [calculate_sentiment(day_tweets) for day_tweets in tweets_by_day]
        # sentiment_trend = np.polyfit(range(len(daily_sentiment)), daily_sentiment, 1)[0]

        trends[symbol] = {
            'volume_trend': 'increasing',  # or 'decreasing', 'stable'
            'sentiment_trend': 'improving',  # or 'deteriorating', 'stable'
            'current_sentiment': 0.1,  # actual score
            'buzz_score': 85  # percentile ranking
        }

    return trends
```

### News Sentiment Analysis

```python
def analyze_news_sentiment(symbol, days_back=7):
    """
    Analyze news sentiment for a symbol

    Args:
        symbol: Stock symbol
        days_back: Number of days to look back

    Returns:
        Dict with news sentiment metrics
    """
    # Collect news articles
    # articles = collect_news_articles(symbol, days_back)

    # Calculate sentiment per article
    # sentiment_scores = [calculate_sentiment(article['text']) for article in articles]

    # Aggregate
    sentiment_summary = {
        'total_articles': 0,  # len(articles)
        'avg_sentiment': 0.05,  # np.mean(sentiment_scores)
        'sentiment_distribution': {
            'positive': 0.6,  # proportion positive
            'negative': 0.2,  # proportion negative
            'neutral': 0.2
        },
        'sentiment_trend': 'improving',  # trend over period
        'news_volume': 150,  # article count vs baseline
        'sentiment_velocity': 0.02  # rate of change
    }

    return sentiment_summary
```

### Multi-Timeframe Sentiment Analysis

```python
def analyze_multi_timeframe_sentiment(symbol):
    """
    Analyze sentiment across multiple timeframes

    Args:
        symbol: Stock symbol

    Returns:
        Dict with sentiment by timeframe
    """
    timeframes = {
        '1d': 1,
        '1w': 7,
        '1m': 30,
        '3m': 90
    }

    sentiment_by_timeframe = {}

    for tf_name, tf_days in timeframes.items():
        # Collect sentiment data for timeframe
        # sentiment_data = collect_sentiment_data(symbol, days_back=tf_days)

        # Calculate metrics
        sentiment_by_timeframe[tf_name] = {
            'avg_sentiment': 0.1,
            'sentiment_trend': 'up',
            'volatility': 0.05,
            'extremes': {
                'max': 0.3,
                'min': -0.1
            }
        }

    # Identify divergences
    divergences = []
    # Example: Short-term bearish but long-term bullish
    # if sentiment_by_timeframe['1d']['avg_sentiment'] < -0.1 and sentiment_by_timeframe['3m']['avg_sentiment'] > 0.1:
    #     divergences.append("Short-term pullback in long-term uptrend")

    return {
        'timeframes': sentiment_by_timeframe,
        'divergences': divergences,
        'overall_trend': 'bullish'  # based on weighted average
    }
```

## Workflow Examples

### Example 1: Daily Sentiment Report

```python
def generate_daily_sentiment_report(symbols=None):
    """
    Generate comprehensive daily sentiment report

    Args:
        symbols: List of symbols to analyze (optional)

    Returns:
        Dict with complete sentiment analysis
    """
    if symbols is None:
        symbols = ['SPY', 'QQQ', 'IWM']  # Major indices

    report = {
        'timestamp': pd.Timestamp.now(),
        'market_sentiment': {},
        'symbol_sentiment': {}
    }

    # Overall market sentiment
    market_data = collect_market_data()
    fear_greed = calculate_fear_greed_index(market_data)
    contrarian_signals = generate_contrarian_signals(market_data)

    report['market_sentiment'] = {
        'fear_greed_index': fear_greed,
        'contrarian_signals': contrarian_signals,
        'vix': market_data['vix'],
        'put_call_ratio': market_data['put_call_ratio']
    }

    # Per-symbol sentiment
    for symbol in symbols:
        symbol_sentiment = {
            'news': analyze_news_sentiment(symbol),
            'social_media': analyze_social_media_trends([symbol])[symbol],
            'multi_timeframe': analyze_multi_timeframe_sentiment(symbol)
        }
        report['symbol_sentiment'][symbol] = symbol_sentiment

    return report
```

### Example 2: Sentiment-Based Trading Signals

```python
def generate_sentiment_trading_signals(symbol):
    """
    Generate trading signals from sentiment analysis

    Args:
        symbol: Stock symbol

    Returns:
        Dict with trading signals
    """
    # Collect all sentiment data
    news_sentiment = analyze_news_sentiment(symbol)
    social_sentiment = analyze_social_media_trends([symbol])[symbol]
    multi_tf = analyze_multi_timeframe_sentiment(symbol)

    # Generate signals
    signals = {
        'symbol': symbol,
        'signal': 'hold',
        'confidence': 0,
        'reasoning': []
    }

    bullish_score = 0
    bearish_score = 0

    # News sentiment
    if news_sentiment['avg_sentiment'] > 0.2:
        bullish_score += 1
        signals['reasoning'].append("Strongly positive news sentiment")
    elif news_sentiment['avg_sentiment'] < -0.2:
        bearish_score += 1
        signals['reasoning'].append("Strongly negative news sentiment")

    # Social media buzz
    if social_sentiment['buzz_score'] > 80 and social_sentiment['sentiment_trend'] == 'improving':
        bullish_score += 1
        signals['reasoning'].append("High and improving social media sentiment")
    elif social_sentiment['buzz_score'] > 80 and social_sentiment['sentiment_trend'] == 'deteriorating':
        bearish_score += 1
        signals['reasoning'].append("High social buzz but deteriorating sentiment")

    # Multi-timeframe alignment
    if (multi_tf['timeframes']['1d']['avg_sentiment'] > 0 and
        multi_tf['timeframes']['1m']['avg_sentiment'] > 0):
        bullish_score += 2  # Stronger weight for alignment
        signals['reasoning'].append("Positive sentiment across timeframes")

    # Determine final signal
    net_score = bullish_score - bearish_score

    if net_score >= 3:
        signals['signal'] = 'buy'
        signals['confidence'] = min(100, net_score * 20)
    elif net_score >= 1:
        signals['signal'] = 'buy'
        signals['confidence'] = 60
    elif net_score <= -3:
        signals['signal'] = 'sell'
        signals['confidence'] = min(100, abs(net_score) * 20)
    elif net_score <= -1:
        signals['signal'] = 'sell'
        signals['confidence'] = 60
    else:
        signals['signal'] = 'hold'
        signals['confidence'] = 50

    return signals
```

### Example 3: Sentiment Dashboard Data

```python
def prepare_dashboard_data():
    """
    Prepare data for sentiment dashboard visualization

    Returns:
        Dict with dashboard data
    """
    dashboard_data = {
        'fear_greed_history': [],  # Time series of FG index
        'vix_history': [],
        'put_call_history': [],
        'sentiment_heatmap': {},  # Sector sentiment grid
        'trending_symbols': [],   # Top social media movers
        'news_sentiment_cloud': {} # Word cloud from news
    }

    # Fear & Greed history
    # for date in last_30_days:
    #     fg_index = calculate_historical_fear_greed(date)
    #     dashboard_data['fear_greed_history'].append(fg_index)

    # Trending symbols
    # trending = analyze_social_media_trends(popular_symbols)
    # dashboard_data['trending_symbols'] = sorted(
    #     trending.items(),
    #     key=lambda x: x[1]['buzz_score'],
    #     reverse=True
    # )[:10]

    return dashboard_data
```

## Best Practices

### 1. Multiple Confirmation
- **Don't rely on single indicator**: Use multiple sentiment measures
- **Look for confluence**: Strongest signals when multiple indicators align
- **Check extremes**: Most reliable at extremes (fear/greed <20 or >80)

### 2. Context Matters
- **Market regime**: Sentiment works differently in bull vs bear markets
- **Timeframe alignment**: Short-term vs long-term sentiment may conflict
- **Fundamental overlay**: Don't ignore fundamentals for sentiment alone

### 3. Signal Validation
- **Historical success rate**: Track how well sentiment signals work
- **False signals**: Recognize when sentiment extremes persist
- **Reversal timing**: Sentiment indicates turns, not exact timing

### 4. Data Quality
- **Real-time vs delayed**: Some sentiment data has delays
- **Sampling bias**: Social media may not represent all investors
- **Fake accounts**: Filter bots from social sentiment

### 5. Integration with Price
- **Sentiment divergences**: Price up but sentiment down = warning
- **Momentum confirmation**: Best when sentiment and price align
- **Reversal signals**: Extreme sentiment + key technical levels

## Common Pitfalls

### 1. Acting Too Early
- **Problem**: Sentiment can stay extreme longer than you can remain solvent
- **Solution**: Wait for price confirmation before acting

### 2. Ignoring Fundamentals
- **Problem**: Buying terrible companies just because sentiment is bearish
- **Solution**: Use sentiment as timing tool, not sole reason

### 3. Overreacting to Noise
- **Problem**: Trading off every sentiment blip
- **Solution**: Focus on sustained sentiment shifts and extremes

### 4. Data Delays
- **Problem**: Some sentiment indicators lag
- **Solution**: Know the freshness of each data source

### 5. Social Media Bias
- **Problem**: Retail sentiment on Twitter/Reddit may not reflect "smart money"
- **Solution**: Distinguish between retail and institutional sentiment

## Related Skills
- `TechnicalAnalysisSkill` - Combine sentiment with technical signals
- `RiskManagementSkill` - Position sizing based on signal strength
- `TradePatternAnalysisSkill` - Sentiment can validate/invalidate patterns

## Resources
- `guides/sentiment_indicators.md` - Detailed guide to sentiment indicators
- `guides/social_media_analysis.md` - Social media sentiment techniques
- `examples/sentiment_dashboard.py` - Complete dashboard implementation
- `resources/sentiment_data_sources.json` - API endpoints and data sources
